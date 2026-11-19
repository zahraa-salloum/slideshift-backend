"""Long lessons: a selection split into parts, and a repair that sees only what failed.

With one call for a whole lecture (around 70 slides) the reply can be cut off or skip slides,
and every repair sends all the slides again. Worse, the previous plan in a repair is cut at
20000 characters, so a failing section past the cut is one the model is asked to fix but can
not see. These tests cover the knobs that answer that: Slides per lesson part, How lesson parts
are cut, and What a lesson repair sees.
"""
import json

from pipeline import config, lesson, pipeline
from pipeline import knobs as knob_defs
from pipeline.llm import LLMResult
from pipeline.schemas import Deck, SlideElement, SlideIR, Theme

THEME = Theme(primary="#840132", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")
ALL = list(lesson.COMPONENTS)


def slide(number: int, title: str = "", body: str = "") -> SlideIR:
    title = title or f"Topic {number}"
    return SlideIR(number=number, title=title, elements=[
        SlideElement(id=f"t{number}", kind="title", text=title),
        SlideElement(id=f"b{number}", kind="text", text=body or f"Body text of slide number {number} here")])


SLIDES = [slide(number) for number in range(1, 5)]
DECK = Deck(id="d1", name="Long", kind="pdf", slides=SLIDES)


def section(number: int, text: str = "") -> dict:
    return {"component": "text", "heading": f"Topic {number}", "source_slides": [number], "reason": "Prose.",
            "text": text or f"Body text of slide number {number} here"}


def plan(*sections: dict) -> str:
    return json.dumps({"title": "Long", "subtitle": "", "sections": list(sections)})


def knobs(**overrides) -> dict:
    return knob_defs.validate({"lesson_components": ALL, "output_mode": "lesson", **overrides})


def run_lesson(tmp_path, monkeypatch, replies: list[str], slides: list[SlideIR] = SLIDES,
               deck: Deck = DECK, **overrides) -> tuple[dict, list[str]]:
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path)
    (tmp_path / "r1").mkdir(exist_ok=True)
    sent: list[str] = []

    def fake_call(provider, model, system, user, images, knob_values, context):
        sent.append(user)
        return LLMResult(text=replies[len(sent) - 1], output_tokens=10, input_tokens=len(user))

    monkeypatch.setattr(pipeline, "call_llm", fake_call)
    run = {"id": "r1", "knobs": knobs(**overrides), "model": "test",
           "progress": {"done": 0, "total": 1, "message": ""}, "results": []}
    pipeline._process_lesson(run, deck, {}, THEME, slides, 1, None, {})
    return run["results"][0], sent


def numbers(parts: list[list[SlideIR]]) -> list[list[int]]:
    return [[s.number for s in part] for part in parts]


# ------------------------------------------------------------- cutting parts
def test_part_size_0_keeps_one_part():
    assert numbers(lesson.split_parts(SLIDES, 0, "count")) == [[1, 2, 3, 4]]


def test_a_selection_no_longer_than_the_part_size_stays_one_part():
    assert numbers(lesson.split_parts(SLIDES, 4, "count")) == [[1, 2, 3, 4]]


def test_count_cuts_every_n_slides_and_the_last_part_may_be_shorter():
    slides = [slide(number) for number in range(1, 8)]
    assert numbers(lesson.split_parts(slides, 3, "count")) == [[1, 2, 3], [4, 5, 6], [7]]


def test_a_continued_title_is_the_same_topic():
    for title in ("Sorting (cont.)", "Sorting cont", "Sorting continued", "Sorting (2)", "Sorting 2/3",
                  "sorting, cont'd", "Sorting part 2"):
        assert lesson.topic(title) == "sorting", title
    assert lesson.topic("Chapter 2") == "chapter 2"         # a plain number is part of the title


def test_topic_keeps_slides_of_one_title_together():
    titles = ["Intro", "Sorting", "Sorting (cont.)", "Merging", "Merging", "Merging (3)", "Summary"]
    slides = [slide(number, title) for number, title in enumerate(titles, start=1)]
    assert numbers(lesson.split_parts(slides, 3, "topic")) == [[1, 2, 3], [4, 5, 6], [7]]


def test_topic_cuts_a_run_longer_than_the_part_size():
    slides = [slide(1, "Intro")] + [slide(number, "Proofs") for number in range(2, 7)]
    parts = lesson.split_parts(slides, 2, "topic")
    assert numbers(parts) == [[1], [2, 3], [4, 5], [6]]
    assert all(len(part) <= 2 for part in parts)


def test_a_slide_with_no_title_joins_the_topic_above():
    slides = [slide(1, "Sorting"), SlideIR(number=2, title="", elements=[
        SlideElement(id="b2", kind="text", text="Body text of slide number 2 here")]), slide(3, "Merging")]
    assert numbers(lesson.split_parts(slides, 2, "topic")) == [[1, 2], [3]]


def test_joined_plans_keep_the_part_order_and_skip_a_part_with_no_plan():
    first = {"title": "One", "subtitle": "s", "sections": [section(1)]}
    second = {"title": "Two", "subtitle": "", "sections": [section(3), section(4)]}
    joined = lesson.join_plans([first, None, second])
    assert joined["title"] == "One"
    assert [s["source_slides"] for s in joined["sections"]] == [[1], [3], [4]]
    assert lesson.join_plans([None, None]) is None


# --------------------------------------------------------- running in parts
def test_part_size_0_is_one_call_exactly_as_before(tmp_path, monkeypatch):
    result, sent = run_lesson(tmp_path, monkeypatch, [plan(*[section(n) for n in range(1, 5)])])
    assert len(sent) == 1 and "part 1 of" not in sent[0]
    assert result["status"] == "pass" and result["parts"] == []
    assert [attempt["kind"] for attempt in result["attempts"]] == ["generate"]


def test_each_part_is_its_own_call_and_the_joined_page_is_checked_as_a_whole(tmp_path, monkeypatch):
    replies = [plan(section(1), section(2)), plan(section(3), section(4))]
    result, sent = run_lesson(tmp_path, monkeypatch, replies, lesson_part_size=2)
    assert len(sent) == 2
    assert "part 1 of 2" in sent[0] and "part 2 of 2" in sent[1]
    assert "slide number 1" in sent[0] and "slide number 3" not in sent[0]
    assert "slide number 3" in sent[1] and "slide number 1" not in sent[1]
    assert [attempt["kind"] for attempt in result["attempts"]] == ["generate", "generate", "join"]
    assert [attempt.get("part") for attempt in result["attempts"]] == [1, 2, None]
    assert [s["source_slides"] for s in result["spec"]["sections"]] == [[1], [2], [3], [4]]
    assert result["status"] == "pass" and result["calls"] == 2
    assert [(p["part"], p["slides"], p["status"]) for p in result["parts"]] == [(1, [1, 2], "pass"), (2, [3, 4], "pass")]


def test_a_part_that_skips_a_slide_fails_the_joined_page(tmp_path, monkeypatch):
    replies = [plan(section(1), section(2)), plan(section(3))]          # slide 4 left out
    result, _ = run_lesson(tmp_path, monkeypatch, replies, lesson_part_size=2, repair_loops=0)
    checks = {check["name"]: check["status"] for check in result["checks"]}
    assert checks["lost_text"] == "fail"
    assert result["parts"][1]["checks"]["lost_text"] == "fail"


def cut_off_run(tmp_path, monkeypatch, replies: list[LLMResult], **overrides) -> tuple[dict, list[str]]:
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path)
    (tmp_path / "r1").mkdir()
    sent: list[str] = []

    def fake_call(provider, model, system, user, *rest):
        sent.append(user)
        return replies[len(sent) - 1]

    monkeypatch.setattr(pipeline, "call_llm", fake_call)
    run = {"id": "r1", "knobs": knobs(**overrides), "model": "test",
           "progress": {"done": 0, "total": 1, "message": ""}, "results": []}
    pipeline._process_lesson(run, DECK, {}, THEME, SLIDES, 1, None, {})
    return run, sent


def test_a_cut_off_part_is_planned_again_in_two_halves(tmp_path, monkeypatch):
    # Run 18f44f9f4c28: the reply for slides 1 to 20 was cut off twice, and the page started at slide 21.
    replies = [LLMResult(text=plan(section(1), section(2))),
               LLMResult(text=plan(section(3), section(4))[:40], truncated=True),
               LLMResult(text=plan(section(3))), LLMResult(text=plan(section(4)))]
    run, sent = cut_off_run(tmp_path, monkeypatch, replies, lesson_part_size=2, repair_loops=0)
    result = run["results"][0]
    assert [(p["slides"], p["status"], p["truncated"]) for p in result["parts"]] == [
        ([1, 2], "pass", False), ([3, 4], "split", True), ([3], "pass", False), ([4], "pass", False)]
    assert [s["source_slides"] for s in result["spec"]["sections"]] == [[1], [2], [3], [4]]
    assert result["status"] == "pass"
    assert "part 4 of 4" in sent[3]
    assert "planned again in two halves" in result["attempts"][1]["note"]
    assert pipeline.summarise({**run, "status": "done"}, {}, 1.0)["truncated_calls"] == 1


def test_a_cut_off_slide_on_its_own_is_not_split_again(tmp_path, monkeypatch):
    replies = [LLMResult(text=plan(section(1), section(2))),
               LLMResult(text=plan(section(3), section(4))[:40], truncated=True),
               LLMResult(text=plan(section(3))[:20], truncated=True), LLMResult(text=plan(section(4)))]
    run, sent = cut_off_run(tmp_path, monkeypatch, replies, lesson_part_size=2, repair_loops=0)
    result = run["results"][0]
    assert len(sent) == 4
    assert [p["status"] for p in result["parts"]] == ["pass", "split", "fail", "pass"]
    assert result["status"] == "fail"           # slide 3 is missing from the page, and the checks say so


# ------------------------------------------------------------- nearby slides
def test_with_parts_the_nearby_slides_are_sent_as_context_only(tmp_path, monkeypatch):
    replies = [plan(section(1), section(2)), plan(section(3), section(4))]
    _, sent = run_lesson(tmp_path, monkeypatch, replies, lesson_part_size=2, deck_context="neighbours")
    assert "slide number 3" in sent[0] and "nearby slide 3, context only" in sent[0]
    assert "slide number 2" in sent[1] and "nearby slide 2, context only" in sent[1]
    assert "=== SLIDE 3 ===" not in sent[0]


def test_without_parts_the_nearby_slides_are_not_sent(tmp_path, monkeypatch):
    two = SLIDES[:2]
    _, sent = run_lesson(tmp_path, monkeypatch, [plan(section(1), section(2))], slides=two,
                         deck_context="neighbours")
    assert "context only" not in sent[0] and "slide number 3" not in sent[0]


def test_text_leaked_from_a_nearby_slide_fails_that_part(tmp_path, monkeypatch):
    leaked = section(2, "Body text of slide number 2 here. Body text of slide number 3 here")
    replies = [plan(section(1), leaked), plan(section(3), section(4))]
    result, _ = run_lesson(tmp_path, monkeypatch, replies, lesson_part_size=2, deck_context="neighbours",
                              repair_loops=0)
    assert result["parts"][0]["checks"]["added_text"] == "fail"


# ------------------------------------------------------- what a repair sees
INVENTED = section(2, "Body text of slide number 2 here. It is always the fastest sort.")


def test_a_focused_repair_sends_only_the_failing_section_and_its_slide(tmp_path, monkeypatch):
    first = plan(section(1), INVENTED, section(3), section(4))
    fix = json.dumps({"replace": {"2": section(2)}})
    result, sent = run_lesson(tmp_path, monkeypatch, [first, fix], repair_loops=1, lesson_repair_input="focused")
    repair = sent[1]
    assert "slide number 2" in repair
    assert "Body text of slide number 1" not in repair and "Body text of slide number 4" not in repair
    assert "Section 1: text, Topic 1" in repair and "Section 2: {" in repair
    assert result["status"] == "pass"
    assert result["attempts"][1]["repair_input"] == "focused"
    assert result["attempts"][1]["focused_sections"] == [2] and result["attempts"][1]["focused_slides"] == [2]


def test_a_full_repair_still_sends_every_slide(tmp_path, monkeypatch):
    first = plan(section(1), INVENTED, section(3), section(4))
    fix = json.dumps({"replace": {"2": section(2)}})
    result, sent = run_lesson(tmp_path, monkeypatch, [first, fix], repair_loops=1,
                              lesson_repair_input="full")
    assert all(f"Body text of slide number {n} here" in sent[1] for n in range(1, 5))
    assert result["attempts"][1]["repair_input"] == "full" and result["attempts"][1]["hidden_sections"] == []


def test_lost_text_points_the_focused_repair_at_its_slide():
    spec = json.loads(plan(section(1), section(3)))
    outcome = lesson.evaluate(json.dumps(spec), SLIDES[:3], THEME, knobs(), None, False)
    failing, slides = lesson.focus(outcome["spec"], outcome["checks"], [1, 2, 3])
    assert slides == [2] and failing == []        # no section has slide 2 yet, so the model adds one


def test_findings_that_name_no_section_or_slide_fall_back_to_the_full_input():
    checks = [{"name": "colors", "status": "fail", "findings": [{"detail": "The color #FF0000 is not in the theme."}]}]
    assert lesson.focus(json.loads(plan(section(1))), checks, [1]) == ([], [])


def test_a_full_repair_records_a_failing_section_past_the_cut(tmp_path, monkeypatch):
    long_text = "Body text of slide number 1 here " * 120
    sections = [section(1, long_text) for _ in range(6)] + [INVENTED]
    assert lesson.shown_sections(json.loads(plan(*sections))) < 7
    fix = json.dumps({"replace": {"7": section(2)}})
    slides = SLIDES[:2]
    result, sent = run_lesson(tmp_path, monkeypatch, [plan(*sections), fix], slides=slides, repair_loops=1,
                              lesson_repair_input="full")
    assert "are not shown" in sent[1]
    assert result["attempts"][1]["hidden_sections"] == [7]
    run = {"results": [result], "status": "done", "model": "test"}
    assert pipeline.summarise(run, {}, 1.0)["repairs_with_hidden_sections"] == 1


def test_a_focused_repair_shows_a_failing_section_even_in_a_long_plan(tmp_path, monkeypatch):
    long_text = "Body text of slide number 1 here " * 120
    sections = [section(1, long_text) for _ in range(6)] + [INVENTED]
    fix = json.dumps({"replace": {"7": section(2)}})
    result, sent = run_lesson(tmp_path, monkeypatch, [plan(*sections), fix], slides=SLIDES[:2], repair_loops=1,
                              lesson_repair_input="focused")
    assert "are not shown" not in sent[1] and "Section 7: {" in sent[1]
    assert result["status"] == "pass"


def test_the_numbered_plan_cut_is_unchanged():
    long = section(1, "Body text of slide number 1 here " * 120)
    spec = json.loads(plan(*[long] * 10))
    shown = lesson.shown_sections(spec)
    text = lesson.numbered_plan(spec)
    assert f"Section {shown}: " in text and f"Section {shown + 1}: " not in text
    assert f"(Sections {shown + 1} to 10 are not shown." in text


# ------------------------------------------- which version a repair keeps (row 98)
def checks(**statuses: str) -> list[dict]:
    return [{"name": name, "status": status} for name, status in statuses.items()]


def test_a_reply_that_can_not_be_read_is_never_better_than_a_plan():
    """A reply that can not be read runs only the format check, so it showed 1 failure and beat a
    plan with 3. In the settings sweep that dropped 20 slides from a 70 slide lesson."""
    broken = checks(format="fail")
    usable = checks(format="pass", added_text="fail", lost_text="fail", layout="fail")
    assert pipeline.worse(broken, usable) and not pipeline.worse(usable, broken)
    assert pipeline.worse(checks(format="pass", lost_text="fail", layout="fail"), checks(format="pass", lost_text="fail"))
    assert not pipeline.worse(checks(format="pass", lost_text="fail"), checks(format="pass", lost_text="fail"))


def test_a_repair_that_trades_a_failure_for_a_new_one_is_not_kept():
    """Settings sweep: a repair fixed lost text but dropped a figure that was on the page, and was kept
    because the count stayed at one. With the same count, breaking a check that passed is worse."""
    before = checks(format="pass", lost_text="fail", figures="pass")
    assert pipeline.worse(checks(format="pass", lost_text="pass", figures="fail"), before)
    assert not pipeline.worse(checks(format="pass", lost_text="fail", figures="pass"), before)
    assert not pipeline.worse(checks(format="pass", lost_text="pass", figures="pass"), before)


def test_a_repair_that_can_not_be_read_keeps_the_earlier_plan(tmp_path, monkeypatch):
    first = plan(section(1), section(2, "Words that are on no slide at all"), section(3))   # added and lost text
    result, sent = run_lesson(tmp_path, monkeypatch, [first, "not json at all"], repair_loops=1)
    assert len(sent) == 2
    assert sorted({n for s in result["spec"]["sections"] for n in s["source_slides"]}) == [1, 2, 3]
    assert result["attempts"][-1]["note"].startswith("Worse than the earlier version")


def test_a_readable_repair_replaces_a_first_reply_that_could_not_be_read(tmp_path, monkeypatch):
    repaired = plan(section(1), section(2, "Words that are on no slide at all"), section(3))  # 2 failures, but a page
    result, _ = run_lesson(tmp_path, monkeypatch, ["not json at all", repaired], repair_loops=1)
    assert result["spec"] and len(result["spec"]["sections"]) == 3
    assert not result["attempts"][-1]["note"]


# ------------------------------------------- slides missing from the page (row 98)
BODIES = {1: "Firewalls filter incoming traffic", 2: "Encryption hides message content",
          3: "Hashing detects tampering quickly", 4: "Backups restore deleted records"}
OWN = [slide(number, body=body) for number, body in BODIES.items()]
OWN_DECK = Deck(id="d1", name="Long", kind="pdf", slides=OWN)


def own(number: int, text: str = "") -> dict:
    return section(number, text or BODIES[number])


def covered(result: dict) -> dict:
    return next(check for check in result["checks"] if check["name"] == "slides_covered")


def test_a_slide_left_out_of_the_plan_is_named(tmp_path, monkeypatch):
    """The sweep saw slides 18, 27 and 28 skipped. Lost text listed their lines, but no check said
    which slides were gone, so a repair could not be told to add them back."""
    result, _ = run_lesson(tmp_path, monkeypatch, [plan(own(1), own(2), own(4))], OWN, OWN_DECK, repair_loops=0)
    check = covered(result)
    assert check["status"] == "fail" and check["findings"][0]["detail"].startswith("Slide 3 is not on the page")


def test_a_part_with_no_plan_is_named_on_the_joined_page(tmp_path, monkeypatch):
    """A part the model failed even after repair was left out with no check naming it (row 98)."""
    replies = [plan(own(1), own(2)), "not json at all", "still not json"]
    result, _ = run_lesson(tmp_path, monkeypatch, replies, OWN, OWN_DECK, lesson_part_size=2, repair_loops=1)
    check = covered(result)
    assert check["status"] == "fail" and check["findings"][0]["detail"].startswith("Slides 3 to 4 are not on the page")


def test_a_slide_whose_text_is_on_the_page_is_covered_even_when_its_number_is_not_listed(tmp_path, monkeypatch):
    merged = own(2, f"{BODIES[2]}. {BODIES[3]}")
    result, _ = run_lesson(tmp_path, monkeypatch, [plan(own(1), merged, own(4))], OWN, OWN_DECK, repair_loops=0)
    assert covered(result)["status"] == "pass"


def test_every_slide_on_the_page_passes(tmp_path, monkeypatch):
    result, _ = run_lesson(tmp_path, monkeypatch, [plan(*[own(n) for n in range(1, 5)])], OWN, OWN_DECK)
    assert covered(result)["status"] == "pass" and result["status"] == "pass"


def test_slide_ranges_are_short():
    assert lesson.slide_ranges([21, 22, 23, 40, 18, 27, 28]) == ["18", "21 to 23", "27 to 28", "40"]


# ------------------------------------------- one quiz at the end of a split lesson
def quiz(slide_number: int, question: str) -> dict:
    return {"component": "quiz", "heading": f"Check Your Understanding {slide_number}", "source_slides": [slide_number],
            "questions": [{"question": question, "options": ["a", "b"], "answer_index": 0}]}


def test_the_quizzes_of_the_parts_become_one_quiz_at_the_end():
    """Each part is planned as a lesson of its own, so each ended with a quiz, and the joined page
    had a quiz after every 20 slides."""
    first = {"title": "One", "sections": [section(1), quiz(1, "First?"), section(2)]}
    second = {"title": "Two", "sections": [section(3), quiz(3, "Second?")]}
    joined = lesson.join_plans([first, second])
    assert [s["component"] for s in joined["sections"]] == ["text", "text", "text", "quiz"]
    last = joined["sections"][-1]
    assert [q["question"] for q in last["questions"]] == ["First?", "Second?"]
    assert last["heading"] == "Check Your Understanding 1" and last["source_slides"] == [1, 3]


def test_a_lesson_with_no_quiz_gets_none_when_joined():
    joined = lesson.join_plans([{"title": "One", "sections": [section(1)]}, {"title": "Two", "sections": [section(2)]}])
    assert [s["component"] for s in joined["sections"]] == ["text", "text"]


# ------------------------------------------- a repair changes only what failed (row 210)
def test_a_repair_changes_only_the_failed_sections(tmp_path, monkeypatch):
    """Row 210: the repair was asked to fix only the failed sections, but nothing held it to that, so
    it could rewrite or remove sections that had passed. Now only failed sections may change."""
    first = plan(section(1), INVENTED, section(3), section(4))
    rewrite = section(3, "Body text of slide number 3 here, said again by the model.")
    fix = json.dumps({"replace": {"2": section(2), "3": rewrite}, "remove": [4]})
    result, sent = run_lesson(tmp_path, monkeypatch, [first, fix], repair_loops=1)
    assert "Only these sections failed: 2." in sent[1]
    sections = result["spec"]["sections"]
    assert [s["text"] for s in sections] == [section(n)["text"] for n in (1, 2, 3, 4)]
    repair = result["attempts"][1]
    assert repair["repair_sections"] == [2] and repair["repair_input"] == "focused"
    notes = [f["detail"] for f in result["checks"][0]["findings"]]
    assert any("Sections 3, 4 passed their checks" in note for note in notes)


def test_a_new_section_may_go_anywhere_and_a_page_wide_failure_opens_every_section():
    spec = json.loads(plan(section(1), section(2), section(3)))
    merged, _ = lesson.apply_patch(spec, json.dumps({"insert_after": {"3": [section(4)]}}), [1])
    assert len(merged["sections"]) == 4
    colors = [{"name": "colors", "status": "fail", "findings": [{"detail": "#FF0000 is not in the theme."}]}]
    assert lesson.repair_scope(spec, colors, [1, 2, 3]) is None
    traced = [{"name": "layout", "status": "fail", "findings": [
        {"kind": "tall_screen", "detail": "Screen 3 (section 2) is 754 px tall."},
        {"kind": "note", "detail": "Screen 2 was 886 px tall, so its pictures were made smaller."}]},
        {"name": "figures", "status": "fail", "findings": [{"detail": "s3f1: original picture used."}]}]
    assert lesson.repair_scope(spec, traced, [1, 2, 3]) == [2, 3]


def test_a_whole_plan_from_a_repair_keeps_the_sections_that_passed():
    spec = json.loads(plan(section(1), INVENTED, section(3)))
    whole = plan(section(1, "Body text of slide number 1 here, reworded."), section(2), section(3))
    merged, notes = lesson.apply_patch(spec, whole, [2])
    assert [s["text"] for s in merged["sections"]] == [section(n)["text"] for n in (1, 2, 3)]
    assert any("Section 1 passed its checks" in note for note in notes)
    shorter = plan(section(1), section(2))
    assert lesson.apply_patch(spec, shorter, [2])[0] is None


def test_a_lecture_reports_its_parts_and_joins_the_right_count(tmp_path, monkeypatch):
    """Row 211: the processing page showed 0% while the parts of a lecture were planned one by one,
    and the join said "Joining 0 parts" for 5 parts (the list of parts was empty by then)."""
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path)
    (tmp_path / "r1").mkdir(exist_ok=True)
    seen: list[dict] = []
    run = {"id": "r1", "knobs": knobs(lesson_part_size=2), "model": "test",
           "progress": {"done": 0, "total": 1, "message": ""}, "results": []}
    replies = [plan(section(1), section(2)), plan(section(3), section(4))]

    def fake_call(provider, model, system, user, images, knob_values, context):
        seen.append(dict(run["progress"]["lesson"]))
        return LLMResult(text=replies[len(seen) - 1], output_tokens=10, input_tokens=len(user))

    monkeypatch.setattr(pipeline, "call_llm", fake_call)
    pipeline._process_lesson(run, DECK, {}, THEME, SLIDES, 1, None, {})
    assert [(s["part"], s["done"], s["parts"], s["stage"]) for s in seen] == [(1, 0, 2, "plan"), (2, 1, 2, "plan")]
    assert run["progress"]["lesson"] == {"parts": 2, "done": 2, "part": 2, "stage": "done", "first": 3, "last": 4}
    join = run["results"][0]["attempts"][-1]
    assert join["note"].startswith("2 parts joined")
