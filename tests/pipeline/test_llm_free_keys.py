"""Text calls fall back to the free Gemini keys (providers.json free_key_envs) when the paid key has no credit,
as pictures already did. Razan, 4 December 2026: every text call failed with HTTP 402 while Gemini_API_1 and
Gemini_API_2 still worked. No network: the sender is replaced."""
from __future__ import annotations

import pytest

from pipeline import llm


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(llm, "_SPENT_TEXT_KEYS", set())


def sender(answers: dict, used: list):
    def send(provider, key, body, modes, prompt_chars, params):
        used.append(key)
        outcome = answers[key]
        if isinstance(outcome, llm.LLMError):
            raise outcome
        return outcome
    return send


PROVIDER = {"id": "gemini", "api_key": "paid", "free_keys": ["free1", "free2"]}
NO_CREDIT = llm.LLMError('HTTP 402: {"message": "Your prepayment credits are depleted."}')


def test_a_key_without_credit_hands_over_to_the_free_keys_and_is_not_asked_again(monkeypatch):
    used = []
    monkeypatch.setattr(llm, "_send_openai_key", sender({"paid": NO_CREDIT, "free1": "answer"}, used))
    assert llm._send_openai(PROVIDER, {}, ["plain"], 0, {}) == "answer"
    assert llm._send_openai(PROVIDER, {}, ["plain"], 0, {}) == "answer"
    assert used == ["paid", "free1", "free1"]                  # the spent key is skipped the second time


def test_a_rate_limited_key_hands_over_but_is_tried_again_later(monkeypatch):
    used = []
    limited = llm.LLMError("HTTP 429: slow down", "rate_limit")
    monkeypatch.setattr(llm, "_send_openai_key", sender({"paid": limited, "free1": "answer"}, used))
    llm._send_openai(PROVIDER, {}, ["plain"], 0, {})
    llm._send_openai(PROVIDER, {}, ["plain"], 0, {})
    assert used == ["paid", "free1", "paid", "free1"]


def test_any_other_error_is_not_hidden_behind_another_key(monkeypatch):
    used = []
    bad = llm.LLMError("HTTP 400: the request is not valid")
    monkeypatch.setattr(llm, "_send_openai_key", sender({"paid": bad, "free1": "answer"}, used))
    with pytest.raises(llm.LLMError, match="400"):
        llm._send_openai(PROVIDER, {}, ["plain"], 0, {})
    assert used == ["paid"]


def test_when_every_key_is_spent_the_last_error_is_shown(monkeypatch):
    used = []
    monkeypatch.setattr(llm, "_send_openai_key", sender({"paid": NO_CREDIT, "free1": NO_CREDIT, "free2": NO_CREDIT}, used))
    with pytest.raises(llm.LLMError, match="402"):
        llm._send_openai(PROVIDER, {}, ["plain"], 0, {})
    assert used == ["paid", "free1", "free2"]


def test_a_provider_without_free_keys_works_as_before(monkeypatch):
    used = []
    monkeypatch.setattr(llm, "_send_openai_key", sender({"k": "answer"}, used))
    assert llm._send_openai({"id": "groq", "api_key": "k"}, {}, ["plain"], 0, {}) == "answer" and used == ["k"]
