"""The Azure backup of the Edge voice (deployment, 2 December 2026): Edge is free and has no guarantee."""
from __future__ import annotations

import httpx
import pytest

from pipeline import config, tts


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(tts.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(tts, "_edge_down_until", 0.0)
    monkeypatch.delenv("AZURE_SPEECH_KEY", raising=False)
    monkeypatch.delenv("AZURE_SPEECH_REGION", raising=False)


def edge_down(monkeypatch) -> list[str]:
    tried = []

    def fail(text, voice):
        tried.append(text)
        raise tts.VoiceError("The Edge voice could not be reached (ConnectError).")
    monkeypatch.setattr(tts, "_edge", fail)
    return tried


def azure_up(monkeypatch) -> list[dict]:
    sent = []
    monkeypatch.setenv("AZURE_SPEECH_KEY", "secret-key")
    monkeypatch.setenv("AZURE_SPEECH_REGION", "westeurope")

    def post(url, content, timeout, headers):
        sent.append({"url": url, "ssml": content.decode(), "headers": headers})
        return httpx.Response(200, content=tts.silent_wav(1.5, 24000))
    monkeypatch.setattr(httpx, "post", post)
    return sent


def test_without_azure_an_edge_failure_is_raised_as_before(monkeypatch):
    tried = edge_down(monkeypatch)
    with pytest.raises(tts.VoiceError, match="Edge"):
        tts.speak("The interictal window is far from any seizure.", "edge_ava")
    assert len(tried) == len(tts.RETRY_WAITS)


def test_azure_speaks_the_beat_with_the_same_voice_when_edge_is_down(monkeypatch):
    edge_down(monkeypatch)
    sent = azure_up(monkeypatch)
    speech = tts.speak("SPH & SOP <matter>.", "edge_emma")
    assert speech.extension == "wav" and speech.duration == 1.5 and speech.estimated_timing
    assert [word for word, _, _ in speech.words] == ["SPH", "&", "SOP", "<matter>."]
    assert sent[0]["url"] == "https://westeurope.tts.speech.microsoft.com/cognitiveservices/v1"
    assert "en-US-EmmaMultilingualNeural" in sent[0]["ssml"]
    assert "SPH &amp; SOP &lt;matter&gt;." in sent[0]["ssml"]          # the text can not break the SSML
    assert sent[0]["headers"]["Ocp-Apim-Subscription-Key"] == "secret-key"


def test_after_edge_failed_the_next_beats_go_straight_to_azure(monkeypatch):
    tried = edge_down(monkeypatch)
    azure_up(monkeypatch)
    tts.speak("First beat.", "edge_ava")
    before = len(tried)
    assert before < len(tts.RETRY_WAITS)                  # with a backup, Edge is not waited on for long
    tts.speak("Second beat.", "edge_ava")
    tts.speak("Third beat.", "edge_ava")
    assert len(tried) == before                           # Edge skipped while it is down


def test_an_azure_refusal_is_a_voice_error_so_the_chapter_falls_back(monkeypatch):
    edge_down(monkeypatch)
    azure_up(monkeypatch)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(401, content=b""))
    with pytest.raises(tts.VoiceError, match="HTTP 401"):
        tts.speak("A beat.", "edge_ava")


def test_edge_is_used_when_it_works_even_with_azure_set_up(monkeypatch):
    sent = azure_up(monkeypatch)
    monkeypatch.setattr(tts, "_edge", lambda text, voice: tts.Speech(b"mp3", "mp3", 1.0, [("Hi.", 0.0, 1.0)]))
    assert tts.speak("Hi.", "edge_ava").extension == "mp3"
    assert sent == []
