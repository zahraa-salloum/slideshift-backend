"""Changing one slide through a prompt, with a preview (app/patches.py). The model is faked.

What is under test: the model gets only the sections of one slide, code swaps in only those, a
request for colors or HTML has no way to the page, a patch that fails is repaired and, if it still
fails, never reaches the page, and an accepted patch is an edit like any other (undo, replay).
"""
import json

import pytest

from pipeline import edits, patches, pipeline
from pipeline.llm import LLMResult
from tests.pipeline.test_edits import finished_run, no_browser, page, section

RUN = "a1b2c3d4e5f6"


@pytest.fixture(autouse=True)
def _no_browser(monkeypatch):
    monkeypatch.setattr(patches, "LayoutChecker", no_browser)


def fake_model(monkeypatch, *replies):
    """call_llm answering in turn. Returns the list of user messages it was sent."""
    sent = []

    def call(provider, model, system, user, images, knobs, context):
        sent.append({"user": user, "context": context})
        reply = replies[min(len(sent), len(replies)) - 1]
        return LLMResult(text=reply if isinstance(reply, str) else json.dumps(reply), input_tokens=7, output_tokens=3)

    monkeypatch.setattr(pipeline, "call_llm", call)
    return sent


def as_callout(number: int, **extra) -> dict:
    return {**section(number), "component": "callout", **extra}


def sections_of(run: dict) -> list[dict]:
    return run["results"][0]["spec"]["sections"]


# ------------------------------------------------------------- lesson mode
def test_a_patch_is_only_a_preview_until_it_is_accepted(tmp_path, monkeypatch):
    finished_run(tmp_path, monkeypatch, lesson_structure="keep")
    before = page(RUN)
    sent = fake_model(monkeypatch, {"sections": [as_callout(2)]})
    run = patches.preview(RUN, {"slide": 2, "prompt": "Make it a callout", "repeat": 1})
    preview = run["patch_preview"]
    assert preview["status"] == "pass" and preview["targets"] == ["s2"] and not preview["outside_changed"]
    assert page(RUN) == before
    assert "Body text of slide number 2 here" in sent[0]["user"] and "slide number 3" not in sent[0]["user"]
    assert "Make it a callout" in sent[0]["user"]
    run = patches.accept(RUN)
    assert [s["component"] for s in sections_of(run)] == ["text", "callout", "text", "text"]
    assert [s["id"] for s in sections_of(run)] == ["s1", "s2", "s3", "s4"]
    assert run["patch_log"][-1]["outcome"] == "accepted" and "patch_preview" not in run
    assert 'data-component="callout"' in page(RUN)


def test_a_patch_never_changes_another_section(tmp_path, monkeypatch):
    finished_run(tmp_path, monkeypatch)
    before = [s for s in pipeline.get_run(RUN)["results"][0]["spec"]["sections"] if s["id"] != "s3"]
    fake_model(monkeypatch, {"sections": [as_callout(3)], "title": "A new title"})
    run = patches.accept(patches.preview(RUN, {"section": "s3", "prompt": "Callout", "repeat": 1})["id"])
    assert [s for s in sections_of(run) if s["id"] != "s3"] == before
    assert run["results"][0]["spec"]["title"] == "Edits"


def test_a_request_for_colors_or_html_does_not_reach_the_page(tmp_path, monkeypatch):
    finished_run(tmp_path, monkeypatch)
    fake_model(monkeypatch, {"sections": [as_callout(2, color="#FF0000", html="<script>alert(1)</script>",
                                                     style="color:red")]})
    run = patches.preview(RUN, {"section": "s2", "prompt": "Make it red and add a script", "repeat": 1})
    assert run["patch_preview"]["status"] == "pass"
    patches.accept(RUN)
    html = page(RUN).lower()
    assert "#ff0000" not in html and "alert(1)" not in html and "color:red" not in html


def test_a_failing_patch_is_repaired(tmp_path, monkeypatch):
    finished_run(tmp_path, monkeypatch, repair_loops=1)
    invented = {"sections": [{**as_callout(2), "text": "Quicksort is always the fastest sort"}]}
    sent = fake_model(monkeypatch, invented, {"sections": [as_callout(2)]})
    run = patches.preview(RUN, {"section": "s2", "prompt": "Shorter", "repeat": 1})
    assert run["patch_preview"]["status"] == "pass" and len(sent) == 2
    assert "failed these automatic checks" in sent[1]["user"]


def test_a_patch_that_still_fails_keeps_the_slide_as_it_was(tmp_path, monkeypatch):
    finished_run(tmp_path, monkeypatch, repair_loops=1)
    before = page(RUN)
    fake_model(monkeypatch, {"sections": [{**as_callout(2), "text": "Something not on the slide at all"}]})
    run = patches.preview(RUN, {"section": "s2", "prompt": "Rewrite", "repeat": 1})
    assert run["patch_preview"]["status"] == "fail"
    assert any(c["status"] == "fail" for c in run["patch_preview"]["checks"])
    with pytest.raises(edits.EditError, match="failed its checks"):
        patches.accept(RUN)
    run = patches.reject(RUN)
    assert page(RUN) == before and run["patch_log"][-1]["outcome"] == "failed"


def test_a_reply_that_is_not_sections_fails(tmp_path, monkeypatch):
    finished_run(tmp_path, monkeypatch, repair_loops=0)
    fake_model(monkeypatch, "<html><body>a whole page</body></html>")
    run = patches.preview(RUN, {"section": "s2", "prompt": "Rewrite", "repeat": 1})
    assert run["patch_preview"]["status"] == "fail" and not run["patch_preview"]["has_after"]


def test_an_accepted_patch_works_with_undo_and_later_edits(tmp_path, monkeypatch):
    finished_run(tmp_path, monkeypatch)
    before = page(RUN)
    fake_model(monkeypatch, {"sections": [as_callout(2), {**section(2), "heading": "", "text": "Topic 2"}]})
    patches.preview(RUN, {"section": "s2", "prompt": "Split it", "repeat": 1})
    run = patches.accept(RUN)
    assert [s["id"] for s in sections_of(run)] == ["s1", "s2", "s5", "s3", "s4"]
    monkeypatch.setattr(pipeline, "call_llm", lambda *a, **k: pytest.fail("a replay must not call the model"))
    run = edits.add(RUN, {"action": "delete_section", "section": "s1", "repeat": 1})
    assert [s["component"] for s in sections_of(run)] == ["callout", "text", "text", "text"]
    edits.undo(RUN, 1)
    edits.undo(RUN, 1)
    assert page(RUN) == before


def test_wrong_requests_are_refused(tmp_path, monkeypatch):
    finished_run(tmp_path, monkeypatch)
    fake_model(monkeypatch, {"sections": [as_callout(2)]})
    for request in ({"section": "s2", "prompt": "   "}, {"section": "s9", "prompt": "x"},
                    {"section": "<b>", "prompt": "x"}, {"slide": 9, "prompt": "x"}):
        with pytest.raises(edits.EditError):
            patches.preview(RUN, {**request, "repeat": 1})
    with pytest.raises(edits.EditError):
        patches.accept(RUN)
    assert "patch_preview" not in pipeline.get_run(RUN)


# ----------------------------------------------------------- template mode
def test_a_template_slide_can_be_changed_and_keeps_its_number(tmp_path, monkeypatch):
    finished_run(tmp_path, monkeypatch, mode="template")
    spec = {"layout": "bullets", "title": "Topic 3", "items": ["Body text of slide number 3 here"]}
    sent = fake_model(monkeypatch, spec)
    run = patches.preview(RUN, {"slide": 3, "prompt": "Tidy it", "repeat": 1})
    assert run["patch_preview"]["status"] == "pass", run["patch_preview"]["checks"]
    assert "Tidy it" in sent[0]["user"] and "Topic 3" in sent[0]["user"]
    run = patches.accept(RUN)
    slide = {r["slide"]: r for r in run["results"]}[3]
    assert slide["edit_notes"] == ["Changed through a prompt: Tidy it"]
    run = edits.add(RUN, {"action": "delete_slide", "slide": 1, "repeat": 1})
    assert "2 / 3" in page(RUN, 3)
    assert {r["slide"]: r for r in run["results"]}[3]["spec"]["title"] == "Topic 3"


def test_accepting_a_change_builds_only_its_slide(tmp_path, monkeypatch):
    """Row 333 (run 9db95dd785f7): Accept built every slide again, 83 of them, and the editor waited
    with its buttons greyed out."""
    finished_run(tmp_path, monkeypatch, mode="template")
    fake_model(monkeypatch, {"layout": "bullets", "title": "Topic 3", "items": ["Body text of slide number 3 here"]})
    patches.preview(RUN, {"slide": 3, "prompt": "Tidy it", "repeat": 1})
    built = []
    real = edits._apply_template
    monkeypatch.setattr(edits, "_apply_template", lambda *a, **k: built.append(a[-1] if len(a) > 9 else k.get("only"))
                        or real(*a, **k))
    patches.accept(RUN)
    assert built == [{3}]


def test_a_template_reply_with_html_fails(tmp_path, monkeypatch):
    finished_run(tmp_path, monkeypatch, mode="template", repair_loops=0)
    before = page(RUN, 2)
    fake_model(monkeypatch, "<div style='color:red'>Topic 2</div>")
    run = patches.preview(RUN, {"slide": 2, "prompt": "Make it red", "repeat": 1})
    assert run["patch_preview"]["status"] == "fail"
    patches.reject(RUN)
    assert page(RUN, 2) == before


def test_the_offline_model_makes_a_change_that_passes(tmp_path, monkeypatch):
    finished_run(tmp_path, monkeypatch)
    from pipeline import llm
    monkeypatch.setattr(pipeline, "call_llm", llm.call_llm)
    monkeypatch.setattr("pipeline.config.get_provider", lambda _: {"id": "mock", "type": "mock", "missing": []})
    run = patches.preview(RUN, {"section": "s1", "prompt": "Callout", "repeat": 1})
    assert run["patch_preview"]["status"] == "pass"
    assert run["patch_preview"]["replacement"][0]["component"] == "callout"


def test_a_preview_shows_the_screens_the_student_sees(monkeypatch):
    # Run 1643edfd195f: a 12 row table is on 2 screens of the lecture, but the editor's preview of it
    # showed one long page under the lecture title, so "Screen 17-18" looked wrong.
    from pipeline import knobs as knob_defs
    from pipeline.schemas import Theme

    theme = Theme(primary="#0B6E85", accent="#4F9EAF", background="#FFFFFF", text="#000000")
    table = {"component": "table", "heading": "Vulnerabilities", "source_slides": [1], "reason": "Rows.",
             "headers": ["Product", "Count"], "rows": [[f"Product {n}", str(n)] for n in range(1, 13)]}
    for layout, screens in (("slides", 2), ("scroll", 1)):
        knobs = knob_defs.validate({"output_mode": "lesson", "lesson_layout": layout})
        html = patches._mini_page([table], "Introduction to Cybersecurity", theme, knobs, [], {})
        assert html.count('<div class="screen"') == screens
        assert 'class="hero"' not in html               # the title is a screen of its own
        assert ('id="next"' in html) is (layout == "slides")
        assert "Product 12" in html

