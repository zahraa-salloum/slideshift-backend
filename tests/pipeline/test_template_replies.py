"""Row 190: Generate with AI failed with "The model's reply was not the JSON asked for." The model writes
CSS inside a JSON string, and CSS has its own backslashes (content:"\\2014" for a dash, "\\25CF" for a
dot) and sometimes real line breaks, which strict JSON refuses. The reader now accepts both, and a
reply it still can not read is asked for once more."""
import json

import pytest

from pipeline import pipeline, template_ai
from pipeline.llm import LLMError, LLMResult


def scripted(monkeypatch, replies: list[str]) -> list[str]:
    """The model answers these texts in turn. Returns the list of systems it was sent."""
    seen: list[str] = []

    def fake(provider, model, system, user, images, knobs, context):
        seen.append(context.get("mode", ""))
        return LLMResult(text=replies[len(seen) - 1], input_tokens=10, output_tokens=10)

    monkeypatch.setattr(pipeline, "call_llm", fake)
    monkeypatch.setattr(template_ai.config, "get_provider", lambda provider_id: {"id": "mock", "type": "mock"})
    return seen


CSS_ESCAPES = '{"description": "Dashes", "css": "ul li::before{content:\\"\\2014\\"}\\n.x::after{content:\'\\25CF\'}"}'
RAW_LINES = '```json\n{"description": "Lines", "css": ".content>h1{color:var(--primary)}\n.rule{height:4px}"}\n```'


@pytest.mark.parametrize(("reply", "css"), [
    (CSS_ESCAPES, 'ul li::before{content:"\\2014"}\n.x::after{content:\'\\25CF\'}'),
    (RAW_LINES, ".content>h1{color:var(--primary)}\n.rule{height:4px}"),
])
def test_css_with_its_own_backslashes_or_line_breaks_is_read(monkeypatch, reply, css):
    scripted(monkeypatch, [reply])
    written = template_ai.write_css("slides", "Dash", "An idea", "mock", "m", {"calls": 0, "input_tokens": 0,
                                                                               "output_tokens": 0, "cost": None})
    assert written["css"] == css


def test_an_unreadable_reply_is_asked_for_once_more(monkeypatch):
    good = json.dumps({"description": "Fine", "css": ".content>h1{color:var(--primary)}"})
    seen = scripted(monkeypatch, ["Sure! Here is a template: description, css...", good])
    total = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost": None}
    written = template_ai.write_css("slides", "Again", "An idea", "mock", "m", total)
    assert written["css"] == ".content>h1{color:var(--primary)}"
    assert len(seen) == 2 and total["calls"] == 2          # both calls are counted and paid for


def test_two_unreadable_replies_fail_with_the_reason(monkeypatch):
    scripted(monkeypatch, ["no json here", "still none"])
    with pytest.raises(LLMError, match="not the JSON asked for"):
        template_ai.write_css("slides", "No", "An idea", "mock", "m",
                              {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost": None})
