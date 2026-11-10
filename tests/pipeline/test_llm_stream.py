"""Tests for the OpenAI compatible client against a small fake provider.

The fake runs on this computer and behaves in the four ways real providers do:
it streams with token counts, streams without them, refuses the usage option,
or refuses streaming altogether. No real model is called.
"""
import asyncio
import json
import socket
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from pipeline import knobs as knob_defs
from pipeline import llm
from pipeline.llm import LLMError, call_llm

fake = FastAPI()
CALLS = {"numbers_stream": 0, "numbers_plain": 0}
QUOTA_CALLS = {"per_minute": 0, "per_day": 0}
# The end of a real Gemini 429 body, past the 500 characters kept for the error message.
GEMINI_429 = [{"error": {"code": 429, "message": "You exceeded your current quota. " + "x" * 600,
                         "details": [{"violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]},
                                     {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "1s"}]}}]
PIECES = ["Hello", " from", " the", " fake", " model"]


def _stream(with_usage: bool):
    def body():
        time.sleep(0.15)                       # the wait before the first words
        for piece in PIECES:
            yield "data: " + json.dumps({"choices": [{"delta": {"content": piece}}]}) + "\n\n"
            time.sleep(0.02)
        yield "data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": "stop"}]}) + "\n\n"
        if with_usage:
            yield "data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 5}}) + "\n\n"
        yield "data: [DONE]\n\n"
    return StreamingResponse(body(), media_type="text/event-stream")


def _plain():
    return {"choices": [{"message": {"content": "".join(PIECES)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 5}}


@fake.post("/{kind}/chat/completions")
async def completions(kind: str, request: Request):
    body = await request.json()
    if kind == "full":
        return _stream(with_usage="stream_options" in body) if body.get("stream") else _plain()
    if kind == "no_usage_option":              # rejects stream_options, streams without counts
        if "stream_options" in body:
            return JSONResponse({"error": "unknown field stream_options"}, status_code=400)
        return _stream(with_usage=False) if body.get("stream") else _plain()
    if kind == "no_stream":
        if body.get("stream"):
            return JSONResponse({"error": "streaming is not supported"}, status_code=400)
        return _plain()
    if kind == "numbers":                      # like Cloudflare: a piece that looks like JSON arrives as a value
        pieces = ['{"n": ', 137, ', "sub": ', [], ', "title": "Chapter', 1, '"}']

        CALLS["numbers_stream" if body.get("stream") else "numbers_plain"] += 1
        if not body.get("stream"):
            return {"choices": [{"message": {"content": '{"n": 137, "sub": [], "title": "Chapter 1"}'},
                                 "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 11, "completion_tokens": 9}}

        def numbers():
            for piece in pieces:
                yield "data: " + json.dumps({"choices": [{"delta": {"content": piece}}]}) + "\n\n"
            yield "data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": "stop"}]}) + "\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(numbers(), media_type="text/event-stream")
    if kind == "object":                       # plain reply whose content is an object, not a string
        if body.get("stream"):
            return JSONResponse({"error": "no stream"}, status_code=400)
        return {"choices": [{"message": {"content": {"layout": "title"}}, "finish_reason": "stop"}]}
    if kind == "rate_limited":                 # like Cloudflare when the daily allowance is used up
        return JSONResponse({"error": "daily free allocation used up"}, status_code=429,
                            headers={"retry-after": "0"})
    if kind == "per_minute":                   # like Gemini's free tier: 15 a minute, the wait in the body
        QUOTA_CALLS["per_minute"] += 1
        if QUOTA_CALLS["per_minute"] == 1:
            return JSONResponse(GEMINI_429, status_code=429)
        return _stream(with_usage=True) if body.get("stream") else _plain()
    if kind == "per_day":
        QUOTA_CALLS["per_day"] += 1
        body_429 = json.loads(json.dumps(GEMINI_429).replace("PerMinute", "PerDay"))
        return JSONResponse(body_429, status_code=429)
    if kind == "server_down":
        return JSONResponse({"error": "internal error"}, status_code=500, headers={"retry-after": "0"})
    if kind == "bad_key":
        return JSONResponse({"error": "invalid api key"}, status_code=401)
    if kind == "slow":
        await asyncio.sleep(2)
        return _plain()
    return JSONResponse({"error": "temperature is not supported by this model"}, status_code=400)


@pytest.fixture(scope="module")
def base_url():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(fake, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


def ask(base_url: str, kind: str):
    provider = {"id": "fake", "type": "openai", "base_url": f"{base_url}/{kind}", "api_key": "", "missing": []}
    return call_llm(provider, "fake-model", "system", "user", [], knob_defs.defaults())


def test_stream_gives_first_token_time_and_real_usage(base_url):
    result = ask(base_url, "full")
    assert result.text == "Hello from the fake model"
    assert (result.input_tokens, result.output_tokens) == (11, 5)
    assert not result.usage_estimated
    assert result.first_token >= 0.14                       # the fake waits 0.15s before its first words
    assert result.generation > 0
    assert result.first_token + result.generation <= result.latency + 0.01


def test_provider_without_usage_option_still_streams(base_url):
    result = ask(base_url, "no_usage_option")
    assert result.text == "Hello from the fake model"
    assert result.first_token is not None
    assert result.usage_estimated                           # counts are estimated and flagged as such
    assert result.retries == 0                              # falling back is not counted as a retry


def test_provider_without_streaming_falls_back_to_plain(base_url):
    result = ask(base_url, "no_stream")
    assert result.text == "Hello from the fake model"
    assert result.first_token is None and result.generation is None
    assert (result.input_tokens, result.output_tokens) == (11, 5)


def test_stream_of_values_is_abandoned_for_a_plain_request(base_url):
    # Two real failures from Cloudflare: the piece 137 arrived as a number, and the piece []
    # arrived as an empty list, which left "sub":} in the reply. Such a stream can not be put
    # back together (the space in "Chapter 1" is gone too), so the whole reply is asked for instead.
    result = ask(base_url, "numbers")
    assert json.loads(result.text) == {"n": 137, "sub": [], "title": "Chapter 1"}
    assert result.first_token is None                       # no stream, so no first words time
    assert (result.input_tokens, result.output_tokens) == (11, 9)
    assert CALLS == {"numbers_stream": 1, "numbers_plain": 1}
    ask(base_url, "numbers")                                # the endpoint is remembered
    assert CALLS == {"numbers_stream": 1, "numbers_plain": 2}


def test_plain_reply_with_an_object_as_content(base_url):
    assert json.loads(ask(base_url, "object").text) == {"layout": "title"}


def test_real_error_is_still_reported(base_url):
    with pytest.raises(LLMError) as error:
        ask(base_url, "always_fails")
    assert "temperature is not supported" in str(error.value)


# ------------------------------------------- every failed call has an error type
@pytest.mark.parametrize("kind, error_type", [
    ("rate_limited", "rate_limit"), ("server_down", "provider_error"), ("bad_key", "auth"),
    ("always_fails", "provider_error"),
])
def test_failed_call_has_its_error_type(base_url, kind, error_type):
    with pytest.raises(LLMError) as error:
        ask(base_url, kind)
    assert error.value.error_type == error_type


def test_timeout_has_its_error_type(base_url, monkeypatch):
    monkeypatch.setattr(llm, "TIMEOUT_SECONDS", 0.3)
    monkeypatch.setattr(llm.time, "sleep", lambda seconds: None)     # no waiting between retries
    with pytest.raises(LLMError) as error:
        ask(base_url, "slow")
    assert error.value.error_type == "timeout"


def test_unreachable_provider_has_its_error_type(monkeypatch):
    with socket.socket() as probe:                                   # a port nobody listens on
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setattr(llm.time, "sleep", lambda seconds: None)
    with pytest.raises(LLMError) as error:
        ask(f"http://127.0.0.1:{port}", "full")
    assert error.value.error_type == "connection"


def test_missing_key_has_its_error_type():
    provider = {"id": "fake", "type": "openai", "base_url": "http://127.0.0.1:1", "api_key": "",
                "missing": ["FAKE_API_KEY"]}
    with pytest.raises(LLMError) as error:
        call_llm(provider, "fake-model", "system", "user", [], knob_defs.defaults())
    assert error.value.error_type == "auth"


def test_per_minute_quota_waits_the_delay_in_the_body(base_url):
    """Gemini's 429 names the wait in its body, not in a header. Run c857eb6220db lost 11 figure
    readings because the client waited 2 and 4 seconds and gave up."""
    result = ask(base_url, "per_minute")
    assert result.text == "".join(PIECES)
    assert result.retries == 1
    assert QUOTA_CALLS["per_minute"] == 2


def test_per_day_quota_is_not_retried(base_url):
    with pytest.raises(LLMError) as error:
        ask(base_url, "per_day")
    assert error.value.error_type == "rate_limit"
    assert QUOTA_CALLS["per_day"] == 1


@pytest.mark.parametrize("headers, text, wait", [
    ({"retry-after": "7"}, "", "7"),
    ({}, '{"retryDelay": "37.2s"}', "38"),
    ({}, "Please retry in 12.5s.", "13"),
    ({}, '"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"', llm.NO_RETRY),
    ({}, "busy", ""),
])
def test_retry_wait(headers, text, wait):
    assert llm.retry_wait(headers, text) == wait
