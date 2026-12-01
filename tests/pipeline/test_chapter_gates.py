"""Chapter checks degrade per scene instead of costing the whole chapter (rows R98, R102, R103)."""
from pipeline import video, video_plan as vp

APPROVED = {"approved": {
    "c1": {"section": 1, "statement": "Z = 0.48"}, "c2": {"section": 1, "statement": "a = 0.6177"},
    "c3": {"section": 2, "statement": "dJ/da = 0.835"}}}


def _beat(section, claims, objective="Forward pass", say="Text.", marks=None):
    return {"section": section, "say": say, "marks": marks or {}, "explain": "",
            "scene": {"title": "T", "objective": objective, "claim_ids": claims, "visual_purpose": "Show it.",
                      "transition": "cut"}}


def test_steps_of_one_objective_are_a_sequence_not_a_repeat():
    """Backpropagation: forward pass steps share one objective and each adds a claim; they failed the chapter."""
    beats, notes = vp.tidy_scenes([_beat(1, ["c1"]), _beat(1, ["c2"])], APPROVED)
    assert len(beats) == 2 and not notes and beats[1]["scene"]["transition"] == "continue"
    assert vp.check_scenes(beats, APPROVED) == []


def test_a_true_repeat_is_joined_to_the_previous_beat_with_its_marks_renamed():
    first = _beat(1, ["c1"], say="Z is [[a]]0.48.", marks={"a": {"highlight": "0.48"}})
    again = _beat(1, ["c1"], say="So [[a]]Z equals 0.48.", marks={"a": {"highlight": "Z"}})
    beats, notes = vp.tidy_scenes([first, again], APPROVED)
    assert len(beats) == 1 and "joined" in notes[0]
    assert beats[0]["say"] == "Z is [[a]]0.48. So [[b]]Z equals 0.48." and set(beats[0]["marks"]) == {"a", "b"}
    assert vp.check_scenes(beats, APPROVED) == []


def test_unapproved_claims_are_removed_and_a_beat_with_only_those_is_left_out():
    """'Claim IDs c4_7 are not approved for this section' failed the backpropagation rerun."""
    beats, notes = vp.tidy_scenes([_beat(1, ["c1", "c4_7"]), _beat(2, ["c9"], objective="Backward")], APPROVED)
    assert len(beats) == 1 and beats[0]["scene"]["claim_ids"] == ["c1"] and len(notes) == 2


def test_failing_beats_are_left_out_when_most_of_the_chapter_survives(monkeypatch):
    checks = [{"name": "education_scenes", "status": "fail", "findings": [{"beat": 2, "detail": "Beat 2: bad"}]},
              {"name": "pace", "status": "warn"}]
    best = {"beats": [_beat(1, ["c1"]), _beat(1, ["c2"]), _beat(2, ["c3"])], "checks": checks}
    monkeypatch.setattr(video, "check_beats", lambda beats, *a: ([{"name": "education_scenes", "status": "pass"}], beats))
    new, dropped = video.drop_failing_beats(best, {}, [], "", {})
    assert len(new["beats"]) == 2 and dropped[0]["reason"] == "Beat 2: bad"
    assert not video._fails(new["checks"]) and new["checks"][-1]["name"] == "dropped_beats"


def test_a_chapter_level_failure_is_not_hidden_by_dropping_beats(monkeypatch):
    best = {"beats": [_beat(1, ["c1"])], "checks": [{"name": "video_length", "status": "fail", "findings": []}]}
    new, dropped = video.drop_failing_beats(best, {}, [], "", {})
    assert new is best and dropped == []


def test_more_than_half_failing_keeps_the_chapter_failed(monkeypatch):
    checks = [{"name": "education_scenes", "status": "fail", "findings": [{"beat": 1}, {"beat": 2}]}]
    best = {"beats": [_beat(1, ["c1"]), _beat(1, ["c2"]), _beat(2, ["c3"])], "checks": checks}
    new, dropped = video.drop_failing_beats(best, {}, [], "", {})
    assert dropped == [] and video._fails(new["checks"])


def test_a_repeated_claim_id_is_renamed_instead_of_stopping_the_chapter():
    """CNN chapter 2: 'c1: The claim ID was used more than once' stopped the whole chapter (row R103)."""
    import json

    class Result:
        input_tokens = output_tokens = 0
        latency = 0.0

        def __init__(self, text):
            self.text = text
    understanding = {"subject": "CNN", "level": "university", "topics": [
        {"section": 1, "objective": "Convolution", "claims": [
            {"id": "c1", "statement": "A convolution layer applies learnable filters.", "kind": "fact", "sources": ["p1e1"]}]},
        {"section": 2, "objective": "Pooling", "claims": [
            {"id": "c1", "statement": "Pooling reduces the spatial size.", "kind": "fact", "sources": ["p2e1"]}]}]}
    calls = []

    def ask(system, user, knobs):
        calls.append(knobs["mode"])
        if knobs["mode"] == "video_understanding":
            return Result(json.dumps(understanding))
        ids = [c["id"] for t in json.loads(user)["understanding"]["topics"] for c in t["claims"]]
        return Result(json.dumps({"claims": [{"id": i, "verdict": "verified", "reason": "Printed."} for i in ids]}))

    class Element:
        def __init__(self, text):
            self.kind, self.text, self.from_picture = "text", text, False

    class Slide:
        def __init__(self, number, text):
            self.number, self.title, self.elements, self.figures, self.notes = number, "", [Element(text)], [], ""
    slides = [Slide(1, "A convolution layer applies learnable filters."), Slide(2, "Pooling reduces the spatial size.")]
    spec = {"sections": [{"heading": "Convolution", "source_slides": [1]}, {"heading": "Pooling", "source_slides": [2]}]}
    out = vp.analyze("CNN", spec, slides, False, ask)
    assert set(out["approved"]) == {"c1", "c1_2"}, out["findings"]


def _covered(sections, failing=()):
    skipped = [n for n in range(1, 6) if n not in sections]
    beats = [_beat(n, ["c1"] if n == 1 else []) for n in sections]
    checks = [{"name": "sections_covered", "status": "warn" if skipped else "pass",
               "findings": [{"detail": f"Section {n} is not in the video."} for n in skipped]},
              {"name": "pace", "status": "fail" if failing else "pass"},
              {"name": "narration_source", "status": "fail" if failing else "pass", "beats": list(failing),
               "findings": [{"beat": b, "detail": f"Beat {b}: not in the book"} for b in failing]}]
    return {"beats": beats, "checks": checks, "raw": ""}


def test_a_wider_script_with_a_few_bad_beats_replaces_a_one_beat_script(monkeypatch):
    """CNN chapter 2: one beat for 17 sections was kept over a coverage script with two failing beats (row R106)."""
    best = _covered([1])
    candidate = _covered([1, 2, 3, 4, 5], failing=(4,))
    monkeypatch.setattr(video, "check_beats", lambda beats, *a: (
        [{"name": "sections_covered", "status": "warn", "findings": [{"detail": "Section 4 is not in the video."}]}], beats))
    chosen = video.prefer_coverage(best, candidate, [2, 3, 4, 5], {}, [], "", {})
    assert len(chosen["beats"]) == 4 and video.skipped_sections(chosen) == [4]


def test_a_coverage_script_that_covers_nothing_more_is_ignored():
    best = _covered([1, 2])
    assert video.prefer_coverage(best, _covered([1, 2]), [3, 4, 5], {}, [], "", {}) is best


def test_uncited_claims_are_listed_in_plan_order():
    beats = [_beat(1, ["c1"]), _beat(2, ["c3"])]
    assert video.uncited_claims(beats, APPROVED) == ["c2"]


def test_a_script_that_narrates_more_approved_claims_replaces_a_short_one(monkeypatch):
    """Run e0ede4d084e0 taught 5 of 14 approved claims in 85 seconds."""
    short = {"beats": [_beat(1, ["c1"])], "checks": [{"name": "pace", "status": "pass"}], "raw": ""}
    longer = {"beats": [_beat(1, ["c1"]), _beat(1, ["c2"]), _beat(2, ["c3"])],
              "checks": [{"name": "pace", "status": "fail"}], "raw": ""}
    chosen = video.prefer_claims(short, longer, ["c2", "c3"], APPROVED, {}, [], "", {})
    assert chosen is longer and video.uncited_claims(chosen["beats"], APPROVED) == []
    assert video.prefer_claims(short, short, ["c2", "c3"], APPROVED, {}, [], "", {}) is short


def test_a_chapter_with_more_than_ten_minutes_of_text_is_split_into_parts():
    """A 60 page chapter in one six minute video was rushed (1 December 2026): a video teaches at most 10 minutes."""
    from pipeline import chapters
    from pipeline.schemas import Deck, SlideIR

    words = " ".join(["word"] * 500)                         # 500 words a page: three pages fill one video
    deck = Deck(id="d", name="Book", kind="pdf", slides=[SlideIR(number=n, title="", notes=words) for n in range(1, 8)])
    parts = chapters.fit([{"number": 1, "title": "Atoms", "first": 1, "last": 7}], deck)
    assert [(p["first"], p["last"]) for p in parts] == [(1, 3), (4, 6), (7, 7)]
    assert parts[0]["title"] == "Atoms (part 1 of 3)" and all(p["split"] for p in parts)
    assert all(p["minutes"] <= chapters.MAX_MINUTES for p in parts) and [p["number"] for p in parts] == [1, 2, 3]
    short = chapters.fit([{"number": 1, "title": "Atoms", "first": 1, "last": 2}], deck)
    assert short[0]["title"] == "Atoms" and not short[0]["split"]


def test_a_section_the_plan_skipped_is_reported_and_the_chapter_goes_on():
    """CNN chapter 3 (run 0a05c681543a): 'The content plan does not cover every section' stopped the chapter."""
    import json

    class Result:
        input_tokens = output_tokens = 0
        latency = 0.0

        def __init__(self, text):
            self.text = text
    understanding = {"subject": "CNN", "level": "university", "topics": [
        {"section": 1, "objective": "Convolution", "claims": [
            {"id": "c1", "statement": "A convolution layer applies learnable filters.", "kind": "fact", "sources": ["p1e1"]}]}]}

    def ask(system, user, knobs):
        if knobs["mode"] == "video_understanding":
            return Result(json.dumps(understanding))
        return Result(json.dumps({"claims": [{"id": "c1", "verdict": "verified", "reason": "Printed."}]}))

    class Element:
        def __init__(self, text):
            self.kind, self.text, self.from_picture = "text", text, False

    class Slide:
        def __init__(self, number, text):
            self.number, self.title, self.elements, self.figures, self.notes = number, "", [Element(text)], [], ""
    slides = [Slide(1, "A convolution layer applies learnable filters."), Slide(2, "Pooling reduces the spatial size.")]
    spec = {"sections": [{"heading": "Convolution", "source_slides": [1]}, {"heading": "Pooling", "source_slides": [2]}]}
    out = vp.analyze("CNN", spec, slides, False, ask)
    assert set(out["approved"]) == {"c1"} and any(f["kind"] == "plan_gap" for f in out["findings"])
