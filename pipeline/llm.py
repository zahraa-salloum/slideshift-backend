"""One function, call_llm, for every provider.

Only the settings that are switched on in the UI are sent. Everything that
was actually sent is returned in LLMResult.sent so a run can be reproduced.
"""
from __future__ import annotations

import base64
import json
import math
import re
import time
from dataclasses import dataclass, field

import httpx

from . import mock
from .errors import status_type

TIMEOUT_SECONDS = 180
MAX_ATTEMPTS = 3
RETRY_STATUS = {408, 429, 500, 502, 503, 504}
MAX_MODEL_PAGES = 10
# Gemini's free tier allows 15 requests a minute and says how long to wait in the reply body
# ("retryDelay": "37s"), not in a header. Waiting only 2 and 4 seconds lost 11 figure readings
# of 119 to HTTP 429 (run c857eb6220db).
MAX_WAIT_SECONDS = 65
NO_RETRY = "no-retry"
STREAM_REFUSED = {400, 404, 405, 415, 422, 501}     # answers that mean "ask without streaming"


class LLMError(Exception):
    """A model call failed in a way the user should read. `error_type` is a key of errors.LABELS."""

    def __init__(self, message: str, error_type: str = "provider_error"):
        super().__init__(message)
        self.error_type = error_type


@dataclass
class LLMResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency: float = 0.0
    truncated: bool = False
    retries: int = 0
    sent: dict = field(default_factory=dict)
    # Seconds from sending the request to the first piece of text, and from there to the end.
    # None when the reply did not arrive as a stream.
    first_token: float | None = None
    generation: float | None = None
    usage_estimated: bool = False     # the provider sent no token counts, so they were estimated
    # Lifecycle (VIDEO_QUALITY_PLAN phase 1): which model answered, which prompt version asked, and an id that
    # ties the saved attempt to this request. prompt_version is a hash of the system prompt.
    model: str = ""
    prompt_version: str = ""
    request_id: str = ""
    # With tools (call_with_tools): the assistant message as sent, the tool calls in it, and after
    # the loop, one record per tool call (tools.Toolbox.run) and the number of model requests.
    message: dict | None = None
    tool_calls: list[dict] = field(default_factory=list)
    tool_log: list[dict] = field(default_factory=list)
    rounds: int = 1
    finish_reason: str | None = None


def _extra(knobs: dict) -> dict:
    try:
        extra = json.loads(knobs.get("extra_params") or "{}")
    except json.JSONDecodeError:
        extra = {}
    return extra if isinstance(extra, dict) else {}


def call_llm(provider: dict, model: str, system: str, user_text: str, images: list[bytes],
             knobs: dict, context: dict | None = None) -> LLMResult:
    """Send one prompt. `context` is only used by the offline mock model."""
    started = time.perf_counter()
    kind = provider["type"]
    if kind == "mock":
        text = mock.generate(context or {}, knobs, system, user_text)
        result = LLMResult(
            text=text,
            input_tokens=(len(system) + len(user_text)) // 4 + 800 * len(images),
            output_tokens=len(text) // 4,
            sent={key: knobs[key] for key in ("temperature", "seed") if knobs.get(key) is not None},
        )
    elif kind in ("anthropic", "openai"):
        try:
            result = (_call_anthropic if kind == "anthropic" else _call_openai)(
                provider, model, system, user_text, images, knobs)
        except LLMError:
            raise
        except Exception as error:  # noqa: BLE001 - an odd reply must fail this call, not the whole run
            raise LLMError(f"The reply from {provider['id']} could not be read "
                           f"({type(error).__name__}: {error})") from error
    else:
        raise LLMError(f"Provider type '{kind}' is not supported. Use openai, anthropic or mock.")
    result.latency = round(time.perf_counter() - started, 3)
    if result.first_token is not None:
        result.first_token = round(result.first_token, 3)
        result.generation = round(result.generation or 0.0, 3)
    stamp(result, model, system)
    return result


def stamp(result: LLMResult, model: str, system: str) -> LLMResult:
    """Record the model, the prompt version and a request id on a result (phase 1 lifecycle)."""
    import hashlib
    import uuid
    result.model = result.model or model
    result.prompt_version = result.prompt_version or hashlib.sha1(system.encode("utf-8")).hexdigest()[:10]
    result.request_id = result.request_id or uuid.uuid4().hex[:12]
    return result


def lifecycle(result) -> dict:
    """The lifecycle fields of a result, for a saved attempt. Results without them give empty values."""
    return {"model": getattr(result, "model", ""), "prompt_version": getattr(result, "prompt_version", ""),
            "request_id": getattr(result, "request_id", ""), "retries": getattr(result, "retries", 0),
            "truncated": getattr(result, "truncated", False)}


# ------------------------------------------------------------- with tools
def call_with_tools(provider: dict, model: str, system: str, user_text: str, images: list[bytes],
                    knobs: dict, context: dict | None, toolbox) -> LLMResult:
    """Like call_llm, but the model may call the tools of `toolbox` (tools.Toolbox) first.

    The loop: ask, run the tools the reply asks for, send their results back, and ask again,
    until a reply has no tool call. After toolbox.max_calls tool calls the model is told to
    answer and may call no more. Tokens and time add up over every request of the loop.
    Only OpenAI compatible providers (Gemini among them) and the mock take tools.
    """
    kind = provider["type"]
    if kind not in ("openai", "mock"):
        raise LLMError(f"Tools work with OpenAI compatible providers and the mock model, not '{kind}'. "
                       "Switch Use tools off for this provider.")
    started = time.perf_counter()
    system = system + "\n\n" + _tool_note(toolbox)
    messages = [{"role": "system", "content": system}, {"role": "user", "content": _openai_content(user_text, images)}]
    total = LLMResult(text="", rounds=0)
    used = 0
    for _ in range(toolbox.max_calls + 2):
        allow = used < toolbox.max_calls
        if kind == "mock":
            reply = _mock_round(context or {}, knobs, system, user_text, toolbox, allow, total.rounds)
        else:
            reply = _openai_round(provider, model, messages, knobs, toolbox.schemas(), allow)
        total.rounds += 1
        total.input_tokens += reply.input_tokens
        total.output_tokens += reply.output_tokens
        total.retries += reply.retries
        total.truncated = reply.truncated
        total.usage_estimated = total.usage_estimated or reply.usage_estimated
        total.sent = reply.sent
        total.text = reply.text
        if not reply.tool_calls:
            break
        messages.append(reply.message or {"role": "assistant", "content": None, "tool_calls": reply.tool_calls})
        for call in reply.tool_calls:
            function = call.get("function") or {}
            name = str(function.get("name") or "")
            if used >= toolbox.max_calls:
                result = json.dumps({"error": LIMIT_REACHED})
                toolbox.log.append({"name": name, "input_chars": len(function.get("arguments") or ""),
                                    "result_chars": len(result), "seconds": 0.0, "error": "limit reached"})
            else:
                used += 1
                arguments = function.get("arguments")
                result = toolbox.run(name, arguments if isinstance(arguments, str) else json.dumps(arguments or {}))
            messages.append({"role": "tool", "tool_call_id": call.get("id") or name, "name": name, "content": result})
    total.tool_log = list(toolbox.log)
    total.latency = round(time.perf_counter() - started, 3)
    return total


LIMIT_REACHED = "The tool call limit for this answer is reached. Reply now with your final answer."


def _tool_note(toolbox) -> str:
    from .tools import note
    return note(toolbox.names)


def _openai_round(provider: dict, model: str, messages: list[dict], knobs: dict, schemas: list[dict],
                  allow: bool) -> LLMResult:
    """One request of the tool loop. Not streamed: the whole reply is needed to read its tool calls."""
    _check_setup(provider)
    params = _openai_params(provider, knobs)
    params.pop("response_format", None)          # a forced JSON reply leaves no room for a tool call
    body = {"model": model, "messages": messages, "tools": schemas, "tool_choice": "auto" if allow else "none",
            **params}
    prompt_chars = sum(len(json.dumps(message.get("content") or "")) for message in messages)
    return _send_openai(provider, body, ["plain"], prompt_chars, params)


def _mock_round(context: dict, knobs: dict, system: str, user_text: str, toolbox, allow: bool,
                round_number: int) -> LLMResult:
    """The mock model calls each offered tool once in its first reply, then answers."""
    calls = mock.tool_calls(context, knobs, system, user_text, toolbox.names) if allow and round_number == 0 else []
    text = "" if calls else mock.generate(context, knobs, system, user_text)
    return LLMResult(text=text, input_tokens=(len(system) + len(user_text)) // 4,
                     output_tokens=len(text or json.dumps(calls)) // 4, tool_calls=calls,
                     message={"role": "assistant", "content": None, "tool_calls": calls} if calls else None,
                     sent={key: knobs[key] for key in ("temperature", "seed") if knobs.get(key) is not None})


# --------------------------------------------------- OpenAI compatible APIs
def _check_setup(provider: dict) -> None:
    if provider.get("missing"):
        raise LLMError(f"Provider '{provider['id']}' is not set up. Add {', '.join(provider['missing'])} "
                       "to the .env file, then press Reload providers.", "auth")


def _openai_content(user_text: str, images: list[bytes]) -> object:
    if not images:
        return user_text
    return [{"type": "text", "text": user_text}] + [
        {"type": "image_url",
         "image_url": {"url": "data:image/png;base64," + base64.b64encode(image).decode("ascii")}}
        for image in images
    ]


def _openai_params(provider: dict, knobs: dict) -> dict:
    # A provider can refuse a field it does not know (Gemini answers HTTP 400 to "seed").
    # providers.json lists those under unsupported_params, and they are never sent.
    unsupported = set(provider.get("unsupported_params") or [])
    params: dict = {provider.get("max_tokens_param") or "max_tokens": knobs["max_tokens"]}
    for key in ("temperature", "top_p", "top_k", "seed", "frequency_penalty", "presence_penalty"):
        if knobs.get(key) is not None and key not in unsupported:
            params[key] = knobs[key]
    if knobs.get("effort"):
        params["reasoning_effort"] = knobs["effort"]
    if knobs.get("json_mode") and knobs.get("output_mode") == "template" and knobs.get("slides_per_call") == 1:
        params["response_format"] = {"type": "json_object"}
    params.update({k: v for k, v in _extra(knobs).items() if k not in unsupported})
    if schema := knobs.get("video_response_schema"):
        params["response_format"] = {"type": "json_schema", "json_schema": {
            "name": knobs["video_schema_name"], "schema": schema}}
    return params


def _call_openai(provider: dict, model: str, system: str, user_text: str, images: list[bytes],
                 knobs: dict) -> LLMResult:
    _check_setup(provider)
    params = _openai_params(provider, knobs)
    body = {"model": model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": _openai_content(user_text, images)}],
            **params}
    url = provider["base_url"] + "/chat/completions"
    # A streamed reply lets us time the first piece of text. A provider that refuses
    # streaming, or the usage option, is asked again in the next simpler way.
    modes = ["plain"] if url in _NO_STREAM else ["stream_usage", "stream", "plain"]
    return _send_openai(provider, body, modes, len(system) + len(user_text), params)


# Keys whose credit or quota ran out in this process: not tried again until the app restarts.
_SPENT_TEXT_KEYS: set[str] = set()


def _out_of_credit(error: "LLMError") -> bool:
    """No credit left on the key (HTTP 402) or its quota used up: another key can still answer."""
    text = str(error).lower()
    return text.startswith("http 402") or any(word in text for word in ("quota", "billing", "credits", "depleted"))


def _send_openai(provider: dict, body: dict, modes: list[str], prompt_chars: int, params: dict) -> LLMResult:
    """Send `body` with the provider's key, then, when that key has no credit or quota left or is rate limited,
    with each free key in providers.json free_key_envs (Gemini_API_1, Gemini_API_2). Razan, 4 December 2026: the
    paid Gemini key ran out of credit and every text call failed, while the two free keys still worked."""
    keys = [k for k in [provider.get("api_key") or "", *(provider.get("free_keys") or [])]
            if k not in _SPENT_TEXT_KEYS]
    keys = list(dict.fromkeys(keys)) or [provider.get("api_key") or ""]
    for n, key in enumerate(keys):
        try:
            return _send_openai_key(provider, key, body, list(modes), prompt_chars, params)
        except LLMError as error:
            last = n == len(keys) - 1
            if last or not (_out_of_credit(error) or error.error_type == "rate_limit"):
                raise
            if _out_of_credit(error):
                _SPENT_TEXT_KEYS.add(key)
    raise LLMError("No key could answer", "provider_error")      # not reached: the last key raises


def _send_openai_key(provider: dict, key: str, body: dict, modes: list[str], prompt_chars: int,
                     params: dict) -> LLMResult:
    """Send `body` with one key, trying `modes` in order, with retries. Raises LLMError when nothing worked."""
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    url = provider["base_url"] + "/chat/completions"
    last_error, last_type = "", "provider_error"
    attempt = 0
    while attempt < MAX_ATTEMPTS:
        try:
            result, status, detail, wait = _openai_request(url, body, headers, modes[0], prompt_chars)
        except _StreamNotText:
            # This provider turns streamed pieces into numbers and lists, which can not be put
            # back together exactly. Ask for the whole reply at once, now and for later calls.
            _NO_STREAM.add(url)
            modes = ["plain"]
            continue
        except httpx.TimeoutException:
            last_error, last_type = f"No answer after {TIMEOUT_SECONDS} seconds", "timeout"
        except httpx.TransportError as error:
            last_error, last_type = f"Could not reach {provider['base_url']} ({type(error).__name__})", "connection"
        else:
            if result is not None:
                result.retries = attempt
                result.sent = params
                return result
            last_error, last_type = f"HTTP {status}: {detail}", status_type(status)
            if len(modes) > 1 and status in STREAM_REFUSED:
                modes.pop(0)
                continue                      # a different way of asking, not a retry
            if status not in RETRY_STATUS:
                break
            if wait == NO_RETRY:
                break
            if wait.isdigit() and int(wait) <= MAX_WAIT_SECONDS:
                time.sleep(int(wait))
                attempt += 1
                continue
        attempt += 1
        if attempt < MAX_ATTEMPTS:
            time.sleep(2 * attempt)
    raise LLMError(last_error, last_type)


_RETRY_DELAY = re.compile(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"|retry in (\d+(?:\.\d+)?)\s*s', re.IGNORECASE)


def retry_wait(headers, text: str) -> str:
    """Seconds to wait before asking again, as text: the retry-after header, or the delay the reply
    body names. NO_RETRY for a quota for the whole day, since waiting a minute does not help."""
    if re.search(r"per\s*day", text, re.IGNORECASE):
        return NO_RETRY
    header = (headers.get("retry-after", "") or "").strip()
    if header.isdigit():
        return header
    match = _RETRY_DELAY.search(text)
    if match:
        return str(math.ceil(float(match.group(1) or match.group(2))))
    return header


class _StreamNotText(Exception):
    """A streamed piece arrived as a number, list or object instead of text."""


_NO_STREAM: set[str] = set()      # endpoints found to stream values instead of text


def _is_parts(content: object) -> bool:
    """True for the standard list of parts form: [{"type": "text", "text": "..."}]."""
    return (isinstance(content, list) and bool(content)
            and all(isinstance(part, dict) and isinstance(part.get("text"), str) for part in content))


def _as_text(content: object) -> str:
    """The content of a whole (not streamed) reply as text.

    Most providers send a string. Some send a list of parts. Cloudflare Workers AI sends
    an object when the whole reply is JSON, and that is written back out as JSON text.
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if _is_parts(content):
        return "".join(part["text"] for part in content)
    return json.dumps(content, ensure_ascii=False)


def _piece_text(content: object) -> str:
    """One streamed piece as text. Raises _StreamNotText when it is not text.

    Cloudflare Workers AI parses each piece that looks like JSON: "137" arrives as the number
    137, " 1" loses its space and "[]" arrives as an empty list. Joining such pieces gives a
    reply with characters missing, so the stream is abandoned instead of guessed at.
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if _is_parts(content):
        return "".join(part["text"] for part in content)
    raise _StreamNotText


def _openai_request(url: str, body: dict, headers: dict, mode: str,
                    prompt_chars: int) -> tuple[LLMResult | None, int, str, str]:
    """One request. Returns (result, 200, "", "") or (None, status, error text, retry-after)."""
    if mode == "plain":
        response = httpx.post(url, json=body, headers=headers, timeout=TIMEOUT_SECONDS)
        if response.status_code >= 300:
            return None, response.status_code, response.text[:500], retry_wait(response.headers, response.text)
        return _parse_openai(response), 200, "", ""

    payload = {**body, "stream": True}
    if mode == "stream_usage":
        payload["stream_options"] = {"include_usage": True}
    started = time.perf_counter()
    first: float | None = None
    parts: list[str] = []
    usage: dict = {}
    finish = None
    with httpx.stream("POST", url, json=payload, headers=headers, timeout=TIMEOUT_SECONDS) as response:
        if response.status_code >= 300:
            response.read()
            return None, response.status_code, response.text[:500], retry_wait(response.headers, response.text)
        for line in response.iter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if not isinstance(chunk, dict):
                continue
            if chunk.get("error"):
                return None, 400, str(chunk["error"])[:500], ""
            if isinstance(chunk.get("usage"), dict):
                usage = chunk["usage"]
            for choice in chunk.get("choices") or []:
                piece = _piece_text((choice.get("delta") or {}).get("content"))
                if piece:
                    if first is None:
                        first = time.perf_counter() - started
                    parts.append(piece)
                if choice.get("finish_reason"):
                    finish = choice["finish_reason"]
    ended = time.perf_counter()
    text = "".join(parts)
    if not text and finish is None:
        return None, 422, "The provider did not send a streamed reply", ""
    result = LLMResult(
        text=text,
        input_tokens=int(usage.get("prompt_tokens") or 0),
        output_tokens=int(usage.get("completion_tokens") or 0),
        truncated=finish == "length",
        finish_reason=finish if isinstance(finish, str) else None,
        first_token=first,
        generation=(ended - started - first) if first is not None else None,
    )
    if not usage:
        result.input_tokens, result.output_tokens = prompt_chars // 4, len(text) // 4
        result.usage_estimated = True
    return result, 200, "", ""


def _parse_openai(response: httpx.Response) -> LLMResult:
    try:
        data = response.json()
        choice = data["choices"][0]
        text = _as_text(choice["message"].get("content"))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        raise LLMError(f"The provider returned an unexpected reply: {response.text[:300]}") from error
    usage = data.get("usage") or {}
    calls = choice["message"].get("tool_calls") or []
    return LLMResult(
        text=text,
        input_tokens=int(usage.get("prompt_tokens") or 0),
        output_tokens=int(usage.get("completion_tokens") or 0),
        truncated=choice.get("finish_reason") == "length",
        finish_reason=choice["finish_reason"] if isinstance(choice.get("finish_reason"), str) else None,
        # Kept as sent, so the next request of a tool loop returns it unchanged (Gemini adds a
        # thought signature to its tool calls and wants it back).
        message=choice["message"] if calls else None,
        tool_calls=calls if isinstance(calls, list) else [],
    )


# ------------------------------------------------------------------ Claude
def _call_anthropic(provider: dict, model: str, system: str, user_text: str, images: list[bytes],
                    knobs: dict) -> LLMResult:
    import anthropic

    # With no key in .env the SDK still looks for other credentials on this machine.
    client = anthropic.Anthropic(api_key=provider["api_key"]) if provider.get("api_key") else anthropic.Anthropic()
    content: list[dict] = [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                     "data": base64.b64encode(image).decode("ascii")}}
        for image in images
    ]
    content.append({"type": "text", "text": user_text})

    params: dict = {"max_tokens": knobs["max_tokens"]}
    for key in ("temperature", "top_p", "top_k"):
        if knobs.get(key) is not None:
            params[key] = knobs[key]
    if knobs.get("effort"):
        params["output_config"] = {"effort": knobs["effort"]}
    extra = _extra(knobs)

    request_started = time.perf_counter()
    first: float | None = None
    try:
        with client.messages.stream(
            model=model, system=system, messages=[{"role": "user", "content": content}],
            extra_body=extra or None, timeout=TIMEOUT_SECONDS, **params,
        ) as stream:
            for _ in stream.text_stream:
                if first is None:
                    first = time.perf_counter() - request_started
            message = stream.get_final_message()
        ended = time.perf_counter()
    except anthropic.AuthenticationError as error:
        raise LLMError("Claude rejected the credentials. Check ANTHROPIC_API_KEY in the .env file.", "auth") from error
    except anthropic.BadRequestError as error:
        hint = ""
        if any(knobs.get(key) is not None for key in ("temperature", "top_p", "top_k")):
            hint = (" Newer Claude models do not accept temperature, top p or top k. "
                    "Switch those off and use Reasoning effort instead.")
        raise LLMError(f"Claude refused the request: {error.message}.{hint}") from error
    except anthropic.RateLimitError as error:
        raise LLMError("Claude rate limit reached. Wait a little and run again.", "rate_limit") from error
    except anthropic.APIStatusError as error:
        raise LLMError(f"Claude returned an error ({error.status_code}): {error.message}",
                       status_type(error.status_code)) from error
    except anthropic.APITimeoutError as error:
        raise LLMError(f"No answer from Claude after {TIMEOUT_SECONDS} seconds", "timeout") from error
    except anthropic.APIConnectionError as error:
        raise LLMError("Could not reach the Anthropic API. Check the internet connection.", "connection") from error

    if message.stop_reason == "refusal":
        raise LLMError("Claude declined to answer this request (stop reason: refusal).", "refused")
    text = "".join(block.text for block in message.content if block.type == "text")
    return LLMResult(
        text=text,
        input_tokens=message.usage.input_tokens,
        output_tokens=message.usage.output_tokens,
        truncated=message.stop_reason == "max_tokens",
        finish_reason=message.stop_reason,
        sent={**params, **extra},
        first_token=first,
        generation=(ended - request_started - first) if first is not None else None,
    )


# ------------------------------------------------------------- model lists
def list_reference_models(provider: dict) -> dict[str, list[str]]:
    """Models of other kinds (reference_tasks in providers.json, such as Cloudflare's image models),
    grouped by task. Shown for reference only: the lab can not run them, so they never join the
    list a run is picked from. Raises LLMError on failure."""
    return {task: list_models(provider, task) for task in provider.get("reference_tasks", [])}


def list_models(provider: dict, task: str | None = None) -> list[str]:
    """Ask the provider which models exist. Raises LLMError on failure.

    task replaces models_task, for list_reference_models."""
    kind = provider["type"]
    if kind == "mock":
        return [entry["id"] for entry in provider["models"]]
    if kind == "anthropic":
        import anthropic
        try:
            client = (anthropic.Anthropic(api_key=provider["api_key"])
                      if provider.get("api_key") else anthropic.Anthropic())
            return [entry.id for entry in client.models.list(limit=100)]
        except anthropic.APIError as error:
            raise LLMError(f"Could not list Claude models: {error}") from error
    if provider.get("missing"):
        raise LLMError(f"Add {', '.join(provider['missing'])} to the .env file first.")
    headers = {"Authorization": f"Bearer {provider['api_key']}"} if provider.get("api_key") else {}
    # providers.json may name another address for the list (models_url), the field that holds
    # the model id (models_id_field) and a task to keep (models_task), for providers such as
    # Cloudflare whose list is not at <base_url>/models.
    url = provider.get("models_url") or provider["base_url"] + "/models"
    id_field = provider.get("models_id_field")
    wanted_task = task or provider.get("models_task")
    names: set[str] = set()
    page = 1
    while page <= MAX_MODEL_PAGES:
        try:
            response = httpx.get(url, headers=headers, timeout=30,
                                 params={"page": page, "per_page": 100} if provider.get("models_url") else None)
        except httpx.HTTPError as error:
            raise LLMError(f"Could not reach {provider['id']} ({type(error).__name__})") from error
        if response.status_code in (404, 405):
            raise LLMError(f"{provider['id']} does not offer a model list at this address. "
                           "Type the model id in the box instead.")
        if response.status_code >= 300:
            raise LLMError(f"HTTP {response.status_code}: {response.text[:300]}")
        try:
            data = response.json()
            entries = data.get("data") or data.get("result") or data.get("models") or []
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                task = entry.get("task")
                if wanted_task and isinstance(task, dict) and task.get("name") != wanted_task:
                    continue
                name = entry.get(id_field) if id_field else (entry.get("id") or entry.get("name"))
                if name:
                    names.add(str(name))
            info = data.get("result_info") if isinstance(data.get("result_info"), dict) else {}
        except (ValueError, AttributeError) as error:
            raise LLMError("The provider returned a model list the lab could not read.") from error
        if not entries or page >= int(info.get("total_pages") or 1):
            break
        page += 1
    return sorted(names)
