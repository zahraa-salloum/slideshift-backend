"""Video mode (pipeline/video.py, chapters.py, checks/narration.py, tts.py). The model is faked or the
offline mock, the voice is silent and the browser is a fake, so no test needs a network or a model.

What is under test: a book is split into chapters by code, each chapter gets a checked lesson page
and a script, a script that says something not in the book never becomes a video, an explanation
in the model's own words is labelled and waits for approval, a mark that can not be shown is
removed by code, a blank frame fails the chapter, and model text can not break out of the player.
"""
import json
import re

import pytest

from pipeline import chapters, config, knobs as knob_defs, lesson, pipeline, tts, video, video_code, video_render
from pipeline.checks.animation import check_frames, lint
from pipeline.checks.narration import check_script, spoken
from pipeline.llm import LLMResult
from pipeline.schemas import Deck, SlideElement, SlideIR, Theme

THEME = Theme(primary="#840132", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")
ALL = list(lesson.COMPONENTS)


def slide(number: int) -> SlideIR:
    return SlideIR(number=number, title=f"Topic {number}", elements=[
        SlideElement(id=f"t{number}", kind="title", text=f"Topic {number}"),
        SlideElement(id=f"b{number}", kind="text", text=f"Body text of slide number {number} here")])


SLIDES = [slide(number) for number in range(1, 7)]
DECK = Deck(id="0f0e0d0c0b0a", name="Book", kind="pdf", slides=SLIDES)
CHAPTERS = [{"title": "First part", "first": 1, "last": 3}, {"title": "Second part", "first": 4, "last": 6}]


def plan_for(numbers: list[int]) -> dict:
    return {"title": "Book", "subtitle": "", "sections": [
        {"component": "text", "heading": f"Topic {n}", "source_slides": [n], "reason": "Prose.",
         "text": f"Body text of slide number {n} here"} for n in numbers]}


def script_for(numbers: list[int], **extra) -> dict:
    beats = [{"section": 0, "say": "Let us look at Book.", "marks": {}}]
    beats += [{"section": index, "say": f"Next, [[h]]Topic {n}. Body text of slide number {n} here.",
               "marks": {"h": {"highlight": f"Topic {n}"}}, **extra} for index, n in enumerate(numbers, start=1)]
    return {"beats": beats}


class FakeBrowser:
    """Answers the stage probe without a browser: every beat shows one clean text in a theme color and
    every beat's code loaded. `blank` shows nothing; `color` paints in a color that is not the theme's."""
    available = True
    reason = ""

    def __init__(self, blank: bool = False, color: str = "rgb(132, 1, 50)"):
        self.blank = blank
        self.color = color
        self.pages = []

    def probe_page(self, html, script, argument):
        self.pages.append(html)
        count = argument[0]
        defined = sorted(set(re.findall(r"SS_BEAT\['([mf]\d+)'\]", html)))
        objects = [] if self.blank else [{"kind": "text", "textual": True, "text": "",
                                          "box": [100, 70, 1400, 130], "colors": [self.color]}]
        frames = [{"beat": beat, "t": t, "end": t == 4.0, "failed": "", "objects": objects}
                  for beat in range(count) for t in (2.0, 4.0)]
        return {"frames": frames, "errors": [], "defined": defined, "ends": [4.05] * count}

    def film(self, html, frames, on_frame):
        """A plain picture for each frame, as the browser's would be (the scene critic looks at them)."""
        import pymupdf
        picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 160, 90), False)
        picture.clear_with(230)
        for _ in frames:
            on_frame(picture.tobytes("jpeg"))


def good_code(context: dict) -> dict:
    """The model's animation: the code written by code, with a camera move, for every beat asked."""
    asked = context.get("failing") or list(context["fallbacks"])
    return {"beats": {str(n): context["fallbacks"][n] + "\npulse(t, D * 0.8, 1.03);" for n in asked}}


def video_run(tmp_path, monkeypatch, script=None, browser=None, code=None, before=None, subject=None,
              **overrides) -> dict:
    """A video run of the 6 slide deck in two chapters, with a fake model: the lesson plan of the
    chapter's slides, then `script(numbers)` (default: a good script), then `code(context)` for the
    animation (default: good code)."""
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path / "decks")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(video, "ffmpeg_path", lambda: None)
    (tmp_path / "decks" / DECK.id).mkdir(parents=True)
    (tmp_path / "decks" / DECK.id / "deck.json").write_text(DECK.model_dump_json(), encoding="utf-8")
    sent = []

    def fake_call(provider, model, system, user, images, knob_values, context):
        sent.append({"user": user, "context": context})
        if context.get("mode") == "video_script":
            numbers = [s["source_slides"][0] for s in context["spec"]["sections"]]
            reply = (script or script_for)(numbers)
            return LLMResult(text=reply if isinstance(reply, str) else json.dumps(reply), input_tokens=5, output_tokens=5)
        if context.get("mode") == "video_code":
            reply = (code or good_code)(context)
            return LLMResult(text=reply if isinstance(reply, str) else json.dumps(reply), input_tokens=7, output_tokens=7)
        if context.get("mode") == "video_director":
            from pipeline.video_director import mock_reply as director_reply
            return LLMResult(text=director_reply(context), input_tokens=4, output_tokens=4)
        if context.get("mode") == "video_critic":
            from pipeline.video_critic import mock_reply as critic_reply
            return LLMResult(text=critic_reply(context), input_tokens=4, output_tokens=4)
        if context.get("mode") == "video_storyboard":
            from pipeline.storyboard import mock_reply as storyboard_reply
            return LLMResult(text=storyboard_reply(context), input_tokens=4, output_tokens=4)
        if context.get("mode") in ("video_svg_author", "video_svg_review"):
            from pipeline.svg_scene import mock_reply as svg_reply
            return LLMResult(text=svg_reply(context), input_tokens=4, output_tokens=4)
        numbers = [s["number"] for s in context["slides"]]
        return LLMResult(text=json.dumps(plan_for(numbers)), input_tokens=10, output_tokens=10)

    monkeypatch.setattr(pipeline, "call_llm", fake_call)
    knobs = knob_defs.validate({"lesson_components": ALL, "output_mode": "lesson", "repair_loops": 0, "video": True,
                                "video_voice": "mock", "video_chapters": json.dumps(CHAPTERS), **overrides})
    run = {"id": "a1b2c3d4e5f6", "status": "running", "deck_id": DECK.id, "provider": "mock", "model": "test",
           "theme": THEME.colors(), "knobs": knobs, "slides": [s.number for s in SLIDES],
           "progress": {"done": 0, "total": 1, "message": ""}, "results": [], "summary": {}, "error": ""}
    if subject:
        run["subject_profile"] = {"subject": subject, "subject_label": subject, "archetype": "conceptual_lecture"}
    (tmp_path / "runs" / run["id"]).mkdir(parents=True)
    if before:
        before()                    # a test may replace the fake model here
    pipeline._process_video(run, DECK, {}, THEME, SLIDES, 1, browser, {})
    run["sent"] = sent
    return run


# ----------------------------------------------------------------- the run
def test_each_chapter_gets_a_checked_lesson_and_a_video(tmp_path, monkeypatch):
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser())
    found = run["video"]["chapters"]
    assert [c["title"] for c in found] == ["First part", "Second part"]
    assert [c["state"] for c in found] == ["pass", "pass"]
    assert [r["slide"] for r in run["results"]] == [1, 2] and run["progress"]["done"] == 2
    folder = tmp_path / "runs" / run["id"] / "chapters"
    for name in ("ch01", "ch02"):
        assert (folder / name / "video.html").exists() and (folder / name / "video.srt").exists()
    plans = [s for s in run["sent"] if s["context"].get("mode") == "lesson"]
    assert "slide number 4" not in plans[0]["user"] and "slide number 4" in plans[1]["user"]



def test_a_resumed_run_keeps_finished_chapters_and_makes_the_rest(tmp_path, monkeypatch):
    # Row R40: the worker was restarted during chapters 4 to 6 of a book, and they were never made
    # (runs 07dd30801b71, 8d3dac32dc0a). A resumed run goes on from the first unfinished chapter.
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser())
    first = dict(run["video"]["chapters"][0])
    # Cut off while animating chapter 2, after its lesson was stored.
    run["video"]["chapters"][1].update(state="working", stage="animation")
    run["sent"].clear()
    pipeline._process_video(run, DECK, {}, THEME, SLIDES, 1, FakeBrowser(), {})
    assert run["video"]["chapters"][0] == first                         # kept as it was
    assert [c["state"] for c in run["video"]["chapters"]] == ["pass", "pass"]
    plans = [s for s in run["sent"] if s["context"].get("mode") == "lesson"]
    assert len(plans) == 1 and "slide number 4" in plans[0]["user"]     # only chapter 2 planned again
    assert [r["slide"] for r in run["results"]] == [1, 2] and run["progress"]["done"] == 2


def test_a_plan_that_can_not_be_read_is_written_by_code_and_the_chapter_is_made(tmp_path, monkeypatch):
    # Row R42: "the plan could not be read" made no video (run 9d6451d1836d).
    def make_unreadable():
        real = pipeline.call_llm                 # the test's fake model, set up by video_run

        def unreadable(provider, model, system, user, images, knob_values, context):
            if context.get("mode") == "lesson":
                return LLMResult(text="Sorry, here is the lesson: it covers the topics.", input_tokens=3,
                                 output_tokens=3)
            return real(provider, model, system, user, images, knob_values, context)
        monkeypatch.setattr(pipeline, "call_llm", unreadable)
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser(), before=make_unreadable)
    found = run["video"]["chapters"]
    assert [c["state"] for c in found] == ["pass", "pass"], [c["note"] for c in found]
    plan = {check["name"]: check for check in found[0]["checks"]}["plan"]
    assert plan["status"] == "warn" and "written by code" in plan["summary"]
    spec = run["results"][0]["spec"]
    assert [s["source_slides"] for s in spec["sections"]] == [[1], [2], [3]]


def test_a_plan_left_with_no_section_to_narrate_is_written_by_code_and_the_chapter_is_made(tmp_path, monkeypatch):
    # Run 19c8f80c05de: the lesson plan kept no section the video could narrate, and the video stopped on
    # "no source entries or no narratable sections". A plan of only a quiz has nothing to narrate either.
    def quiz_only():
        real = pipeline.call_llm

        def reply(provider, model, system, user, images, knob_values, context):
            if context.get("mode") == "lesson":
                plan = {"title": "Topics", "subtitle": "", "sections": [
                    {"component": "quiz", "heading": "Check", "source_slides": [1], "reason": "r",
                     "questions": [{"question": "Which topic?", "options": ["Topic 1", "Topic 2"]}]}]}
                return LLMResult(text=json.dumps(plan), input_tokens=3, output_tokens=3)
            return real(provider, model, system, user, images, knob_values, context)
        monkeypatch.setattr(pipeline, "call_llm", reply)
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser(), before=quiz_only)
    found = run["video"]["chapters"]
    assert [c["state"] for c in found] == ["pass", "pass"], [c["note"] for c in found]
    plan = {check["name"]: check for check in found[0]["checks"]}["plan"]
    assert plan["status"] == "warn" and "no section to narrate" in plan["summary"]
    assert [s["source_slides"] for s in run["results"][0]["spec"]["sections"]] == [[1], [2], [3]]


def test_a_model_that_can_not_be_reached_still_fails_the_chapter(tmp_path, monkeypatch):
    from pipeline.llm import LLMError

    def down(*args, **kwargs):
        raise LLMError("The provider did not answer.", "network")
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser(),
                    before=lambda: monkeypatch.setattr(pipeline, "call_llm", down))
    assert {c["state"] for c in run["video"]["chapters"]} == {"fail"}


def test_only_a_video_run_can_be_resumed(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path / "decks")
    (tmp_path / "decks" / DECK.id).mkdir(parents=True)
    (tmp_path / "decks" / DECK.id / "deck.json").write_text(DECK.model_dump_json(), encoding="utf-8")
    started = []
    monkeypatch.setattr(pipeline, "_execute", lambda run, deck, provider, theme: started.append((run, theme)))
    monkeypatch.setattr(pipeline.threading, "Thread", lambda target, args, daemon: type(
        "T", (), {"start": lambda self: target(*args)})())
    for run_id, video_knob in (("aaaaaaaaaaaa", True), ("bbbbbbbbbbbb", False)):
        (tmp_path / "runs" / run_id).mkdir(parents=True)
        (tmp_path / "runs" / run_id / "run.json").write_text(json.dumps({
            "id": run_id, "status": "running", "deck_id": DECK.id, "provider": "mock", "model": "m",
            "theme": THEME.colors(), "knobs": {"output_mode": "lesson", "video": video_knob}, "slides": [1],
            "progress": {"done": 1, "total": 2, "message": ""}, "results": [], "error": ""}), encoding="utf-8")
    pipeline.resume_run("aaaaaaaaaaaa")
    assert len(started) == 1 and started[0][0]["resumed"] == 1 and started[0][1] == THEME
    with pytest.raises(ValueError):
        pipeline.resume_run("bbbbbbbbbbbb")
    pipeline.RUNS.pop("aaaaaaaaaaaa", None)


def test_illustrated_mode_builds_numbered_chapters_with_no_animation_call(tmp_path, monkeypatch):
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser(), video_animation="illustrated", video_ai_images=False)
    chapters = run["video"]["chapters"]
    assert [chapter["state"] for chapter in chapters] == ["pass", "pass"]
    assert all(chapter["animation"]["model"] == 0 for chapter in chapters)
    folder = tmp_path / "runs" / run["id"] / "chapters"
    assert "Chapter 02" in (folder / "ch02" / "video.html").read_text(encoding="utf-8")

def test_a_made_up_sentence_is_never_said_the_book_is_read_instead(tmp_path, monkeypatch):
    """Run 72e01563: a beat that still fails the book check after the repair is read from the book by
    code, so the chapter gets a video and the invented sentence is never spoken."""
    def bad(numbers):
        script = script_for(numbers)
        script["beats"][1]["say"] += " It was invented by Alan Turing at Bletchley Park during the war."
        return script
    run = video_run(tmp_path, monkeypatch, script=bad, browser=FakeBrowser())
    chapter = run["video"]["chapters"][0]
    assert chapter["state"] == "pass" and chapter["has_player"]
    said = " ".join(beat["say"] for beat in chapter["beats"])
    assert "Turing" not in said and "Body text of slide number 1 here" in said
    narration = next(c for c in chapter["checks"] if c["name"] == "narration")
    assert narration["status"] == "warn" and narration["code"] == 1 and narration["model"] == 3


def test_a_chapter_keeps_at_most_three_explanations():
    beats = [{"section": 1, "say": "Light sleep comes first.", "marks": {}, "explain": f"Example {n}."}
             for n in range(5)]
    checks, cleaned = run_checks(beats)
    assert sum(1 for beat in cleaned if beat["explain"]) == 3
    assert "at most 3" in checks["marks"]["findings"][0]["detail"]


def test_an_explanation_is_labelled_and_waits_for_approval(tmp_path, monkeypatch):
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser(),
                    script=lambda n: script_for(n, explain="Like sorting socks into pairs."))
    chapter = run["video"]["chapters"][0]
    assert chapter["state"] == "review"
    assert chapter["ai_texts"][0]["text"] == "Like sorting socks into pairs." and not chapter["ai_texts"][0]["approved"]
    assert next(c for c in chapter["checks"] if c["name"] == "ai_text")["status"] == "warn"
    srt = (tmp_path / "runs" / run["id"] / "chapters" / "ch01" / "video.srt").read_text(encoding="utf-8")
    assert "[AI added] Like sorting socks" in srt           # labelled while it is spoken
    page = (tmp_path / "runs" / run["id"] / "chapters" / "ch01" / "video.html").read_text(encoding="utf-8")
    assert "AI added \\u00b7 Like sorting socks" in page       # its caption is labelled on screen too


def test_the_model_animates_and_the_player_has_its_code(tmp_path, monkeypatch):
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser())
    chapter = run["video"]["chapters"][0]
    assert chapter["animation"] == {"model": 4, "code": 0}
    page = (tmp_path / "runs" / run["id"] / "chapters" / "ch01" / "video.html").read_text(encoding="utf-8")
    assert "SS_BEAT['m1']" in page and "SS_BEAT['f1']" in page and "pulse(t, D * 0.8, 1.03);" in page
    assert "Papermorph engine" in page                       # the engine, with its credit, is inside the page
    assert next(c for c in chapter["checks"] if c["name"] == "animation")["status"] == "pass"


def test_code_that_breaks_the_rules_never_runs_and_the_beat_falls_back(tmp_path, monkeypatch):
    def evil(context):
        return {"beats": {str(n): "document.body.innerHTML = 'x'; const p = panel(0); mk('rect', {fill: '#ff0000'}, p);"
                          for n in context.get("failing") or context["fallbacks"]}}
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser(), code=evil, repair_loops=1)
    chapter = run["video"]["chapters"][0]
    assert chapter["animation"] == {"model": 0, "code": 4} and chapter["state"] == "pass"
    page = (tmp_path / "runs" / run["id"] / "chapters" / "ch01" / "video.html").read_text(encoding="utf-8")
    assert "document.body.innerHTML" not in page and "#ff0000" not in page
    fallback = next(c for c in chapter["checks"] if c["name"] == "animation")
    assert fallback["status"] == "warn" and "written by code plays instead" in fallback["findings"][0]["detail"]


def test_a_wrong_color_on_the_stage_fails_the_chapter(tmp_path, monkeypatch):
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser(color="rgb(255, 0, 0)"))
    chapter = run["video"]["chapters"][0]
    assert chapter["state"] == "fail"
    stage = next(c for c in chapter["checks"] if c["name"] == "stage")
    assert stage["status"] == "fail" and "not a theme color" in stage["findings"][0]["detail"]


def test_code_mode_makes_no_animation_call(tmp_path, monkeypatch):
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser(), video_animation="code")
    assert not [s for s in run["sent"] if s["context"].get("mode") == "video_code"]
    assert run["video"]["chapters"][0]["animation"] == {"model": 0, "code": 4}


def test_explanations_switched_off_are_removed(tmp_path, monkeypatch):
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser(), video_explanations=False,
                    script=lambda n: script_for(n, explain="An example of my own."))
    chapter = run["video"]["chapters"][0]
    assert chapter["state"] == "pass" and not chapter["ai_texts"]
    assert next(c for c in chapter["checks"] if c["name"] == "marks")["status"] == "warn"


def test_a_blank_frame_fails_the_chapter(tmp_path, monkeypatch):
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser(blank=True))
    chapter = run["video"]["chapters"][0]
    assert chapter["state"] == "fail"
    stage = next(c for c in chapter["checks"] if c["name"] == "stage")
    assert stage["status"] == "fail" and "Nothing is on the stage" in stage["findings"][0]["detail"]


def test_without_a_browser_there_is_a_player_but_no_mp4(tmp_path, monkeypatch):
    run = video_run(tmp_path, monkeypatch, browser=None)
    chapter = run["video"]["chapters"][0]
    assert chapter["has_player"] and not chapter["has_mp4"] and "No MP4" in chapter["note"]
    assert next(c for c in chapter["checks"] if c["name"] == "stage")["status"] == "skipped"


def test_a_lesson_screen_too_tall_does_not_stop_the_video(tmp_path, monkeypatch):
    """Run 2cad1514aff7: every chapter of a real deck failed because a lesson screen was too tall to show
    without scrolling. The video draws its own stage, so only the lesson's content checks may stop it."""
    real_evaluate = lesson.evaluate

    def tall(*args, **kwargs):
        outcome = real_evaluate(*args, **kwargs)
        outcome["checks"] = outcome["checks"] + [{"name": "layout", "label": "Layout", "status": "fail",
                                                  "summary": "too tall", "findings": []}]
        return outcome
    monkeypatch.setattr(lesson, "evaluate", tall)
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser())
    assert [c["state"] for c in run["video"]["chapters"]] == ["pass", "pass"]


def test_a_lesson_plan_that_failed_its_text_checks_still_makes_a_checked_video(tmp_path, monkeypatch):
    """Run 07dd30801b71: Gemini's lesson plans reworded a line, and no chapter of a 77 slide deck got a
    video. The video's own narration and stage checks look at what students see and hear, so the
    lesson's failures become a warning on the chapter instead."""
    real_evaluate = lesson.evaluate

    def reworded(*args, **kwargs):
        outcome = real_evaluate(*args, **kwargs)
        outcome["checks"] = outcome["checks"] + [{"name": "added_text", "label": "No unapproved added text",
                                                  "status": "fail", "summary": "1 piece",
                                                  "findings": [{"detail": '"Slide 25" is not on the slides.'}]}]
        return outcome
    monkeypatch.setattr(lesson, "evaluate", reworded)
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser())
    chapter = run["video"]["chapters"][0]
    assert chapter["state"] == "pass" and chapter["has_player"]
    warning = next(c for c in chapter["checks"] if c["name"] == "lesson")
    assert warning["status"] == "warn" and "Slide 25" in warning["findings"][0]["detail"]


def test_a_failed_lesson_page_makes_no_video_and_the_next_chapter_still_runs(tmp_path, monkeypatch):
    def broken_first(numbers):
        return "not json" if 1 in numbers else script_for(numbers)
    run = video_run(tmp_path, monkeypatch, script=broken_first, browser=FakeBrowser())
    assert [c["state"] for c in run["video"]["chapters"]] == ["fail", "pass"]


def test_the_offline_mock_model_makes_a_passing_video(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(video, "ffmpeg_path", lambda: None)
    knobs = knob_defs.validate({"lesson_components": ALL, "output_mode": "lesson", "temperature": 0, "video": True,
                                "video_voice": "mock", "repair_loops": 1})
    spec = lesson.evaluate(json.dumps(plan_for([1, 2, 3])), SLIDES[:3], THEME, knobs, None, False)["spec"]
    from pipeline.llm import call_llm
    record = video.make_chapter(tmp_path / "ch", "Book", spec, SLIDES[:3], THEME, knobs, {}, FakeBrowser(),
                                lambda system, user, context: call_llm({"type": "mock", "id": "mock"}, "m", system,
                                                                       user, [], knobs, context))
    assert record["status"] in ("pass", "review"), record["checks"]
    # Every beat is measured: its content kind and the scene drawn for it (video_measure.py).
    saved = json.loads((tmp_path / "ch" / "measure.json").read_text(encoding="utf-8"))
    assert saved == record["measure"] and len(saved) == len(record["beats"])
    assert all(row["kind"] and row["scene"] != "not recorded" for row in saved)


class OverlapBrowser(FakeBrowser):
    """Beat 1 overlaps until it is drawn as a safe scene, or always when `stubborn`."""
    def __init__(self, stubborn: bool = False):
        super().__init__()
        self.stubborn = stubborn

    def probe_page(self, html, script, argument):
        probe = super().probe_page(html, script, argument)
        # Beat 1 opens the chapter: its own scene is the title alone, its safe scene adds the rule below it.
        safe = re.search(r"SS_BEAT\['f1'\] = \(m, D\) => \{[^<]*mk\('rect', \{x: 240, y: 196", html)
        if self.stubborn or not safe:
            box = {"kind": "text", "textual": True, "text": "", "box": [100, 300, 400, 100], "colors": []}
            for frame in probe["frames"]:
                if frame["beat"] == 0:
                    frame["objects"] = frame["objects"] + [box, dict(box)]
        return probe


def _chapter_with(browser, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(video, "ffmpeg_path", lambda: None)
    knobs = knob_defs.validate({"lesson_components": ALL, "output_mode": "lesson", "temperature": 0, "video": True,
                                "video_voice": "mock", "repair_loops": 1, "video_animation": "code"})
    spec = lesson.evaluate(json.dumps(plan_for([1, 2, 3])), SLIDES[:3], THEME, knobs, None, False)["spec"]
    from pipeline.llm import call_llm
    return video.make_chapter(tmp_path / "ch", "Book", spec, SLIDES[:3], THEME, knobs, {}, browser,
                              lambda system, user, context: call_llm({"type": "mock", "id": "mock"}, "m", system,
                                                                     user, [], knobs, context))


def test_a_beat_that_fails_on_the_stage_is_drawn_again_and_the_chapter_passes(tmp_path, monkeypatch):
    # Row R39: one overlap used to fail the whole chapter, with no MP4 (runs 06c62bf935f4, 8c1ab6d8823c).
    browser = OverlapBrowser()
    record = _chapter_with(browser, tmp_path, monkeypatch)
    assert record["status"] in ("pass", "review"), [(c["name"], c["status"], c["findings"][:2])
                                                    for c in record["checks"] if c["status"] != "pass"]
    checks = {check["name"]: check for check in record["checks"]}
    assert checks["stage"]["status"] == "pass"
    assert checks["safe_scene"]["status"] == "warn" and checks["safe_scene"]["beats"] == [1]
    assert "overlap" in checks["safe_scene"]["findings"][0]["kind"]
    assert len(browser.pages) == 2                       # measured once more, after the redraw
    rows = {row["beat"]: row for row in record["measure"]}
    assert rows[1]["safe_scene"] and rows[1]["scene"] != "not recorded"
    assert not any(rows[n]["safe_scene"] for n in rows if n != 1)
    played = json.loads((tmp_path / "ch" / "animation.json").read_text(encoding="utf-8"))["fallbacks"]["1"]
    assert played == video_render.safe_code(None, "Book", [])


def _edge_unreachable(monkeypatch, fallback):
    real = tts.speak

    def speak(text, voice):
        if voice == "edge":
            raise tts.VoiceError("The Edge voice could not be reached (RuntimeError).")
        return real(text, "mock")
    monkeypatch.setattr(tts, "speak", speak)
    monkeypatch.setattr(tts, "fallback_voice", lambda voice: fallback)
    monkeypatch.setattr(knob_defs, "validate", lambda values, real=knob_defs.validate: {
        **real(values), "video_voice": "edge"})


def test_an_unreachable_voice_is_replaced_by_the_offline_voice_for_the_whole_chapter(tmp_path, monkeypatch):
    # Row R41: the Edge voice could not be reached and the chapter made no video (runs 1d3786dce7ce, 7142f8370113).
    _edge_unreachable(monkeypatch, "windows")
    record = _chapter_with(FakeBrowser(), tmp_path, monkeypatch)
    assert record["status"] in ("pass", "review"), record["note"]
    assert record["voice"] == "windows"
    voice = {check["name"]: check for check in record["checks"]}["voice"]
    assert voice["status"] == "warn" and "windows voice instead" in voice["summary"]


def test_with_no_voice_at_all_the_chapter_is_made_silent_and_marked_for_review(tmp_path, monkeypatch):
    # Row R104: Edge was unreachable for hours and every chapter failed at its last step, losing the paid work.
    _edge_unreachable(monkeypatch, None)
    record = _chapter_with(FakeBrowser(), tmp_path, monkeypatch)
    assert record["status"] == "review" and record["has_player"]
    assert "Edge voice could not be reached" in record["voice_missing"] and "silent" in record["note"]
    voice = {check["name"]: check for check in record["checks"]}["voice"]
    assert voice["status"] == "warn" and "make the voice again" in voice["summary"]


def test_a_voice_that_can_not_be_reached_falls_back_to_another_natural_voice_never_the_robot(monkeypatch):
    # The Windows voice made a probability video unusable when Edge sent no audio (run d1cb809b6390).
    monkeypatch.setattr(tts.os, "name", "nt")
    assert tts.fallback_voice("edge_ava") == "edge_emma" and tts.fallback_voice("edge_emma") == "edge_ava"
    assert tts.fallback_voice("edge") == "edge_emma"            # the older Andrew choice is spoken by Ava
    assert tts.fallback_voice("windows") is None


def test_the_chapter_fails_only_when_the_safe_scene_fails_too(tmp_path, monkeypatch):
    record = _chapter_with(OverlapBrowser(stubborn=True), tmp_path, monkeypatch)
    assert record["status"] == "fail"
    assert {check["name"]: check["status"] for check in record["checks"]}["stage"] == "fail"


# ----------------------------------------------------------- reading a reply
@pytest.mark.parametrize("reply, problem", [
    ("not json", "JSON"),
    ('{"beats": []}', "at least one beat"),
    ('{"beats": [{"section": 9, "say": "Hello"}]}', "section 9"),
    ('{"beats": [{"section": 1, "say": "[[a]]"}]}', "nothing to say"),
])
def test_a_script_that_can_not_be_used_is_a_format_failure(reply, problem):
    beats, problems = video.parse_script(reply, 4)
    assert beats is None and problem in " ".join(problems)


def test_anything_but_the_script_is_dropped():
    reply = json.dumps({"beats": [{"section": "2", "say": "Hello [[a]]there", "marks": {"a": {"highlight": "there",
                        "color": "#FF0000"}, "bad name!": {"reveal": 1}, "b": {"html": "<b>x</b>"}},
                        "style": "color:red"}], "css": "x"})
    beats, _ = video.parse_script(reply, 4)
    assert beats == [{"section": 2, "say": "Hello [[a]]there", "marks": {"a": {"highlight": "there"}}, "explain": ""}]


# ------------------------------------------------------------------ checks
PAGE = ('<header class="hero"><h1 data-role="heading">Sleep</h1></header>'
        '<section class="sec" data-section="1"><h2><span data-role="heading">Stages</span></h2>'
        '<ul><li>Light sleep comes first</li><li>Deep sleep has 4 phases</li></ul></section>'
        '<section class="sec" data-section="2"><p>EDA measures sweat gland activity</p></section>')
SOURCE = ["Stages", "Light sleep comes first", "Deep sleep has 4 phases", "EDA measures sweat gland activity"]


def run_checks(beats, explanations=True, max_seconds=180):
    beats = [{"marks": {}, "explain": "", **beat} for beat in beats]
    checks, cleaned = check_script(beats, SOURCE, PAGE, {1: 2, 2: 0}, 0.8, max_seconds,
                                   tts.MOCK_SECONDS_PER_WORD, explanations)
    return {c["name"]: c for c in checks}, cleaned


def test_guiding_words_and_marks_are_allowed():
    checks, _ = run_checks([{"section": 1, "say": "Let us look at this. [[a]]Light sleep comes first.",
                             "marks": {"a": {"reveal": 1}}}])
    assert checks["narration_source"]["status"] == "pass" and checks["marks"]["status"] == "pass"


def test_a_changed_number_fails():
    checks, _ = run_checks([{"section": 1, "say": "Deep sleep has 5 phases."}])
    assert checks["narration_source"]["status"] == "fail" and "5" in checks["narration_source"]["findings"][0]["detail"]


@pytest.mark.parametrize("marks, why", [
    ({"a": {"reveal": 3}}, "the section has 2"),
    ({"a": {"highlight": "sweat gland"}}, "not on this screen"),
    ({}, "no action"),
])
def test_a_mark_that_can_not_be_shown_is_removed_but_the_words_stay(marks, why):
    checks, cleaned = run_checks([{"section": 1, "say": "[[a]]Light sleep comes first.", "marks": marks}])
    assert checks["marks"]["status"] == "warn" and why in checks["marks"]["findings"][0]["detail"]
    assert cleaned[0]["say"] == "Light sleep comes first." and cleaned[0]["marks"] == {}


def test_a_reveal_on_a_section_with_no_list_is_removed():
    checks, cleaned = run_checks([{"section": 2, "say": "[[a]]EDA measures sweat gland activity.",
                                   "marks": {"a": {"reveal": 1}}}])
    assert cleaned[0]["marks"] == {} and "no list" in checks["marks"]["findings"][0]["detail"]


def test_a_script_that_is_too_long_fails():
    checks, _ = run_checks([{"section": 2, "say": " ".join(["EDA measures sweat gland activity."] * 40)}], max_seconds=30)
    assert checks["video_length"]["status"] == "fail"


def test_an_explanation_is_not_checked_against_the_book_but_listed():
    checks, cleaned = run_checks([{"section": 2, "say": "EDA measures sweat gland activity.",
                                   "explain": "Your palms sweat a little when you are nervous."}])
    assert checks["narration_source"]["status"] == "pass" and checks["ai_text"]["status"] == "warn"
    assert cleaned[0]["explain"]


# --------------------------------------------------------------- timeline
def test_a_mark_is_the_time_its_word_is_said():
    words = [(w, i * 1.0, i * 1.0 + 0.8) for i, w in enumerate("First light sleep then deep sleep".split())]
    assert video_render.mark_times("First [[a]]light sleep then [[b]]deep sleep", "", words) == {"a": 1.0, "b": 4.0}


def test_the_explanation_captions_are_labelled_ai():
    words = [(w, i * 1.0, i * 1.0 + 0.8) for i, w in enumerate("Light sleep Like a nap.".split())]
    cues = video.beat_cues(words, "Light sleep", "Like a nap.", 5.0)
    assert [(c["text"], bool(c.get("ai"))) for c in cues] == [("Light sleep", False), ("Like a nap.", True)]


def test_captions_follow_each_beat():
    beats = [{"length": 2.0, "cues": [{"at": 0.0, "end": 1.5, "text": "One"}]},
             {"length": 3.0, "cues": [{"at": 0.2, "end": 2.0, "text": "Two", "ai": True}]}]
    assert "00:00:02,200 --> 00:00:04,000\n[AI added] Two" in video.srt(beats)


def test_edge_uses_the_audio_duration_including_tail_silence(monkeypatch):
    import sys
    from types import SimpleNamespace

    class Edge:
        def __init__(self, *args, **kwargs):
            pass

        async def stream(self):
            yield {"type": "audio", "data": b"\x00" * 12000}
            yield {"type": "WordBoundary", "text": "Hello", "offset": 1000000, "duration": 5000000}

    monkeypatch.setitem(sys.modules, "edge_tts", SimpleNamespace(Communicate=Edge))
    speech = tts._edge("Hello", "voice")
    assert speech.duration == 2.0 and speech.words == [("Hello", 0.1, 0.6)]


def test_edge_can_speak_while_playwright_has_a_running_loop(monkeypatch):
    import asyncio
    import sys
    from types import SimpleNamespace

    class Edge:
        def __init__(self, *args, **kwargs):
            pass

        async def stream(self):
            yield {"type": "audio", "data": bytes(12000)}
            yield {"type": "WordBoundary", "text": "Hello", "offset": 1000000, "duration": 5000000}

    monkeypatch.setitem(sys.modules, "edge_tts", SimpleNamespace(Communicate=Edge))

    async def in_browser_thread():
        return tts._edge("Hello", "voice")

    speech = asyncio.run(in_browser_thread())
    assert speech.duration == 2.0 and speech.words == [("Hello", 0.1, 0.6)]


def test_mp4_uses_one_clock_for_fractional_beat_lengths():
    beats = [{"length": 1.055, "cues": [{"at": 0, "end": .5, "text": "One"}]}] * 20
    boundaries = video.frame_boundaries(beats, 10)
    assert boundaries[-1] == 211
    assert set(b - a for a, b in zip(boundaries, boundaries[1:])) == {10, 11}
    assert "00:00:01,100 --> 00:00:01,600" in video.srt(beats, [frame / 10 for frame in boundaries])


def test_spoken_text_has_no_marks():
    assert spoken("Hello [[a]]there [[b2]]friend") == "Hello there friend"


# ------------------------------------------------------------------- voice
def test_the_silent_voice_times_every_word_in_order():
    speech = tts.speak("Light sleep comes first", "mock")
    starts = [start for _, start, _ in speech.words]
    assert len(speech.words) == 4 and starts == sorted(starts) and speech.words[-1][2] <= speech.duration


def test_an_unknown_voice_is_refused():
    with pytest.raises(tts.VoiceError):
        tts.speak("Hello", "robot")


def test_a_spoken_clip_is_cached_by_its_text(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    calls = []

    def fake_windows(text):
        calls.append(text)
        return tts.Speech(tts.silent_wav(1.0), "wav", 1.0, tts.spread(text, 1.0))
    monkeypatch.setattr(tts, "_windows", fake_windows)
    first = tts.speak("Light sleep", "windows")
    again = tts.speak("Light  sleep", "windows")
    assert calls == ["Light sleep"] and again.duration == first.duration and again.words == first.words


# ------------------------------------------------------------------ player
MEDIA = [{"audio": b"", "extension": "wav", "voice": 2.0, "length": 2.6, "title": "One", "marks": {}, "cues": []}]


def test_text_from_the_model_can_not_break_out_of_the_player():
    evil = '</script><script>alert(1)</script><img src=x onerror=alert(2)>'
    media = [{**MEDIA[0], "title": evil, "cues": [{"at": 0, "end": 1, "text": evil}]}]
    fallback = video_render.fallback_code({"marks": {}}, {"heading": evil, "items": [{"title": evil}]}, evil, [])
    html = video_render.page(evil, THEME, media, {}, {1: fallback}, {}, [{"id": "q", "after": 0, "question": evil,
                                                                          "options": [evil, "b"], "answer": 0}])
    assert "<script>alert(1)" not in html and "<img src=x" not in html
    # the error catcher, the engine, the chapter data and helpers, the fallback beat, the start: nothing else
    assert html.count("</script>") == 5


@pytest.mark.parametrize("code, problem", [
    ("document.title = 'x';", "document"),
    ("window.alert(1);", "window"),
    ("const f = new Function('x');", "new"),
    ("fetch('https://x.org');", "fetch"),
    ("const p = panel(0); mk('rect', {fill: '#ff0000'}, p);", "Colours"),
    ("const p = panel(0); T(p, 'a', {fill: 'rgb(1,2,3)'});", "Colours"),
    ("const p = panel(0); T(p, '</script><script>alert(1)');", "</"),
    ("while (true) {}", "while"),
    ("for (let i = 0; ; i++) {}", "for (const x of list)"),
    ("const p = panel(0); T(p, `x`);", "backticks"),
    ("const p = panel(0); const k = COL['task'];", "Computed"),
    ("const p = panel(0); p.constructor.constructor('alert(1)')();", "constructor"),
    ("const p = panel(0); p.innerHTML = 'x';", "innerHTML"),
    ("const p = panel(0); mk('foreignObject', {}, p);", "plain shapes"),
    ("const p = panel(0); mk('image', {href: 'https://x.org/a.png'}, p);", "plain shapes"),
    ("sfx(0, 1, 'boom');", "sfx"),
    ("quiz(BAND, [], () => {});", "quiz"),
    ("seek(0, true);", "seek"),
])
def test_the_lint_refuses_code_that_leaves_the_engine(code, problem):
    assert any(problem in p for p in lint(code)), lint(code)


def test_the_lint_accepts_papermorph_code():
    code = ("const p = panel(0);\n"
            "const t = T(p, 'Sleep stages', {x: 120, y: 140, size: 50, fill: COL.task, o: 0});\nshow(t, .2, .6);\n"
            "const a = BOX(p, 'Light sleep', {x: 160, y: 380, w: 360, h: 150});\n"
            "const b = BOX(p, 'Deep sleep', {x: 620, y: 380, w: 360, h: 150, tone: 'whole'});\n"
            "show(a, m('a'), .5); show(b, m('b'), .5); LINK(p, a, b, m('b', .3));\n"
            "const line = path(p, 'M100 700H1500', {stroke: COL.dim, 'stroke-width': 3}, {d: 0});\ndraw(line, 1, .8);\n"
            "for (const e of [a, b]) { pulse(e, D * 0.8, 1.05); }\n"
            "const cam = camera(p, D, {x: 800, y: 450, z: 1});\ncam.to({z: 1.2}, D * 0.6, 1.5);\n"
            "prog(q => put(t, {x: 120 + 10 * q}), 1, Math.min(2, D));")
    assert lint(code) == []


def test_the_fallback_is_built_on_the_reveal_marks_and_passes_the_lint():
    beat = {"marks": {"a": {"reveal": 1}, "b": {"reveal": 2}, "h": {"highlight": "deep sleep"}}}
    section = {"heading": "Stages", "items": [{"title": "Light sleep"}, {"title": "Deep sleep"}]}
    code = video_render.fallback_code(beat, section, "Book", [])
    assert "show(ids[0], m(\"a\"), .5)" in code and "show(ids[1], m(\"b\"), .5)" in code
    assert "pulse(ids[1], m(\"h\"), 1.04)" in code and lint(code) == []


def test_the_fallback_never_overlaps_long_items_in_a_real_browser():
    """Run 72e01563, beat 2: a long item wrapped onto a second line ("interact") and ran into the next
    item, because each item had a fixed height. Items are now stacked by their real number of lines."""
    from pipeline.checks import LayoutChecker
    from pipeline.checks.animation import PROBE_JS

    items = ["Distinguish between LLM workflows and agents, and explain how agents perceive, decide and act "
             "in the environments they interact with over many steps"] * 3 + ["Define an agent", "Give examples"]
    items[0] = " ".join(["WWWWWWWWWW"] * 14)
    heading = " ".join(["Wide Writing"] * 9)
    section = {"heading": heading, "items": [{"title": text} for text in items]}
    code = video_render.fallback_code({"marks": {}}, section, "Agents", [])
    media = [{**MEDIA[0], "voice": 3.0}]
    page = video_render.page("Agents", THEME, media, {}, {1: code}, {}, [], capture=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip("needs a browser")
        probe = browser.probe_page(page, PROBE_JS, [1])
    found = check_frames(probe, {0}, items + [heading], 0.8, video_render.allowed_colors(THEME), coded=set())
    assert found[0] == [], found[0]


def test_the_fallback_draws_the_book_not_the_reworded_lesson():
    """Run 8fd7e80e, beat 3: the lesson plan reworded a slide line and the fallback drew it as it was."""
    from pipeline.checks.lesson_text import Source

    section = {"heading": "What is an Agent?", "source_slides": [1],
               "items": [{"title": "An Agent is an autonomous system that observes reasons and acts toward goals"}]}
    book = Source(lesson.source_texts(SLIDES, False), 0.8)
    drawn = video.book_section(section, SLIDES, book, False)
    assert [item["title"] for item in drawn["items"]] == ["Body text of slide number 1 here"]
    faithful = {"heading": "Topic 1", "source_slides": [1], "items": [{"title": "Body text of slide number 1 here"}]}
    assert video.book_section(faithful, SLIDES, book, False) is faithful
    # Run dbd8c68db7d4: the reworded sentence was the heading itself. The slide's title is drawn instead.
    sentence = {**faithful, "heading": "An Agent is an autonomous system that observes reasons and acts toward goals"}
    assert video.book_section(sentence, SLIDES, book, False)["heading"] == "Topic 1"


def test_every_colour_of_the_engine_is_a_theme_colour():
    colours = video_render.palette(THEME)
    allowed = {THEME.primary.lower(), THEME.accent.lower(), THEME.text.lower(), THEME.background.lower()}
    for name in ("chalk", "task", "good", "bad", "board", "nat", "whole", "int", "rat", "irr", "real"):
        assert colours[name].lower() in allowed, name


def test_frames_are_checked_for_color_text_overlap_and_blank():
    allowed = video_render.allowed_colors(THEME)
    box = lambda x, text="Light sleep comes first", color="rgb(132, 1, 50)": {  # noqa: E731
        "kind": "box", "textual": True, "text": text, "box": [x, 100, 300, 100], "colors": [color]}
    probe = {"defined": ["m1", "m2", "m3", "m4"], "errors": [], "frames": [
        {"beat": 0, "t": 1, "end": True, "failed": "", "objects": [box(0), box(1000)]},
        {"beat": 1, "t": 1, "end": True, "failed": "", "objects": [box(0, color="rgb(0, 128, 0)")]},
        {"beat": 2, "t": 1, "end": True, "failed": "", "objects": [box(0), box(50, text="Deep sleep has 9 phases")]},
        {"beat": 3, "t": 1, "end": True, "failed": "", "objects": []}]}
    found = check_frames(probe, {0, 1, 2, 3}, ["Light sleep comes first", "Deep sleep has 4 phases"], 0.8, allowed)
    assert found[0] == []
    assert found[1][0]["kind"] == "color"
    assert {f["kind"] for f in found[2]} == {"number", "overlap"}
    assert found[3][0]["kind"] == "blank"


@pytest.mark.skipif(video.ffmpeg_path() is None, reason="needs ffmpeg")
def test_an_mp4_is_made_from_a_wav_voice(tmp_path):
    """The Windows voice is a wav: padding it once had the same file name for ffmpeg's input and output."""
    import io

    from PIL import Image

    picture = io.BytesIO()
    Image.new("RGB", (160, 90), (132, 1, 50)).save(picture, "JPEG")

    class Film:
        def film(self, html, frames, on_frame):
            for _ in frames:
                on_frame(picture.getvalue())

    beats = [{"audio": tts.silent_wav(1.0), "extension": "wav", "voice": 1.0, "length": 1.5, "cues": []}]
    video.build_mp4("<html></html>", beats, tmp_path / "video.mp4", video.ffmpeg_path(), Film(), 10)
    assert (tmp_path / "video.mp4").stat().st_size > 1000


def test_a_quiz_section_is_not_narrated_and_its_heading_may_be_said():
    page = PAGE + '<section class="sec" data-section="3"><h2><span data-role="heading">Check yourself</span></h2></section>'
    beats = [{"section": 1, "say": "Next, Stages. Light sleep comes first.", "marks": {}, "explain": ""},
             {"section": 2, "say": "EDA measures sweat gland activity.", "marks": {}, "explain": ""}]
    checks, _ = check_script(beats, SOURCE, page, {1: 2, 2: 0, 3: 0}, 0.8, 180, tts.MOCK_SECONDS_PER_WORD, True,
                             headings=["Stages", "", "Check yourself"], unspoken={3})
    found = {c["name"]: c for c in checks}
    assert found["narration_source"]["status"] == "pass" and found["sections_covered"]["status"] == "pass"
    said = [{"section": 3, "say": "Next, Check yourself.", "marks": {}, "explain": ""}]
    checks, _ = check_script(said, SOURCE, page, {}, 0.8, 180, tts.MOCK_SECONDS_PER_WORD, True,
                             headings=["Stages", "", "Check yourself"])
    assert {c["name"]: c for c in checks}["narration_source"]["status"] == "pass"   # a heading the lesson allows


def test_quiz_questions_pause_after_their_section():
    spec = {"sections": [{"component": "text"}, {"component": "quiz", "questions": [
        {"question": "Which comes first?", "options": ["Light", "REM"], "answer_index": 0, "explanation": "Light."}]}]}
    beats = [{"section": 0}, {"section": 1}, {"section": 2}]
    assert video_render.questions_of(spec, beats)[0]["after"] == 2


def test_a_beat_without_code_from_the_model_falls_back(tmp_path, monkeypatch):
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser(),
                    code=lambda context: {"beats": {"1": "const p = panel(0); show(LINES(p, 'Topic 1'), 0, .5);"}})
    assert run["video"]["chapters"][0]["animation"] == {"model": 1, "code": 3}


# ---------------------------------------------------------------- chapters
def test_bookmarks_give_chapters_at_a_useful_level():
    toc = [[1, "Part I", 1], [2, "Chapter 1 Basics", 2], [2, "Chapter 2 Sorting", 20],
           [1, "Part II", 40], [2, "Chapter 3 Graphs", 41], [2, "Chapter 4 Trees", 60]]
    found = chapters.from_toc(toc, 80)
    assert [c["title"] for c in found] == ["Chapter 1 Basics", "Chapter 2 Sorting", "Chapter 3 Graphs", "Chapter 4 Trees"]
    assert found[0]["first"] == 1 and found[1]["first"] == 20 and found[-1]["last"] == 80


def test_chapter_titles_are_found_without_bookmarks():
    titles = ["Intro", "Chapter 1 Basics", "x", "x", "Chapter 2 More", "x"]
    deck = Deck(id="0f0e0d0c0b0a", name="b", kind="pdf",
                slides=[SlideIR(number=i + 1, title=t) for i, t in enumerate(titles)])
    found = chapters.from_titles(deck)
    assert [(c["first"], c["last"]) for c in found] == [(1, 4), (5, 6)]


def test_a_book_with_no_structure_is_cut_in_blocks(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    deck = Deck(id="0f0e0d0c0b0a", name="b", kind="pdf", slides=[SlideIR(number=i) for i in range(1, 32)])
    found, how = chapters.detect(deck)
    assert how == "blocks" and [(c["first"], c["last"]) for c in found] == [(1, 15), (16, 30), (31, 31)]


def test_chapters_from_the_wizard_are_cleaned():
    found = chapters.clean([{"title": "B", "first": 5, "last": 99}, {"title": " A ", "first": "1", "last": 4},
                            {"title": "bad", "first": "x"}], 10)
    assert found == [{"number": 1, "title": "A", "first": 1, "last": 4}, {"number": 2, "title": "B", "first": 5, "last": 10}]
    with pytest.raises(ValueError, match="starts inside"):
        chapters.clean([{"first": 1, "last": 5}, {"first": 3, "last": 8}], 10)


def test_every_video_setting_explains_itself():
    for key in ("video", "video_chapters", "video_voice", "video_minutes", "video_scene_words",
                "video_explanations", "narration_strictness", "video_mp4"):
        knob = knob_defs.KNOB_INDEX[key]
        assert knob["group"] == "Video" and knob["help"] and knob["expect"]


def test_an_unexpected_chapter_error_keeps_the_stage_and_does_not_block_the_next(tmp_path, monkeypatch):
    original = video.make_chapter

    def broken_first(*args, **kwargs):
        if kwargs["number"] == 1:
            args[9]("animation")
            raise TypeError("synthetic build failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(video, "make_chapter", broken_first)
    run = video_run(tmp_path, monkeypatch, browser=FakeBrowser())
    first, second = run["video"]["chapters"]
    assert first["state"] == "fail"
    assert first["failure"]["stage"] == "animation"
    assert first["failure"]["type"] == "TypeError"
    assert first["failure"]["location"]["function"] == "broken_first"
    assert second["has_player"]


def test_measure_distinguishes_intentional_rendering_and_model_failures(tmp_path, monkeypatch):
    illustrated = video_run(tmp_path, monkeypatch, browser=FakeBrowser(), video_animation="illustrated")
    rows = illustrated["video"]["chapters"][0]["measure"]
    assert {row["render_mode"] for row in rows} == {"procedural"}
    assert all(row["render_reason"] for row in rows)
    model = video_run(tmp_path / "model", monkeypatch, browser=FakeBrowser(), code=lambda context: {"beats": {}})
    rows = model["video"]["chapters"][0]["measure"]
    assert {row["render_mode"] for row in rows} == {"fallback"}
    assert all("No code" in row["render_reason"] for row in rows)


def test_comprehension_hold_changes_player_ends_without_changing_the_audio_clock():
    from pipeline.checks import LayoutChecker
    from pipeline.checks.animation import PROBE_JS

    spec = {"title": "Vector", "sections": [{"heading": "Vector", "text": "Vector"}]}
    short = {"audio": tts.silent_wav(4), "extension": "wav", "voice": 4,
             "marks": {}, "cues": [{"at": .5, "end": 1.5, "text": "Vector"}]}
    beats = [{**short, "comprehension": 2.5}, short]
    code = video_render.safe_code(spec["sections"][0], "Vector", [])
    html = video_render.page("Vector", THEME, beats, {}, {1: code, 2: code}, {}, [], capture=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip("needs a browser")
        probe = browser.probe_page(html, PROBE_JS, [2])
        timing = browser.probe_page(html, "() => [TIMINGS.b1.dur, TIMINGS.b2.dur, TIMINGS.b1.cues]", None)
    assert probe["ends"] == pytest.approx([6.5, 4.6])
    assert timing == [4, 4, [[.5, "Vector", 1.5]]]
    assert all(frame["t"] < probe["ends"][frame["beat"]] for frame in probe["frames"])


def test_the_run_still_saves_its_terminal_state_when_the_summary_raises(monkeypatch):
    def broken_summary(*args):
        raise TypeError("synthetic failure")

    saved = []
    monkeypatch.setattr(pipeline, "summarise", broken_summary)
    monkeypatch.setattr(pipeline, "_save", lambda run: saved.append(dict(run)))
    run = {"id": "known", "status": "running", "progress": {}, "summary": {}}
    pipeline._finish(run, {}, 0, "done", "")
    assert saved[0]["status"] == "error"
    assert saved[0]["failure"]["stage"] == "run summary"
    assert saved[0]["failure"]["location"]["function"] == "broken_summary"


def test_only_natural_voices_are_offered_and_older_choices_map_to_them():
    """Andrew and Brian sounded robotic (Razan, 1 December 2026): the wizard offers Ava and Emma."""
    assert {tts.EDGE_VOICES[v] for v in ("edge", "edge_ava", "edge_emma", "edge_brian")} == {
        "en-US-AvaMultilingualNeural", "en-US-EmmaMultilingualNeural"}
    assert knob_defs.validate({"video_voice": "edge_emma"})["video_voice"] == "edge_emma"
