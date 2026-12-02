"""Phase 1 of VIDEO_QUALITY_PLAN: every model call is traceable, every lost claim and every missing chapter has a
named cause, and the cost of a video is known by stage."""
import json
from pathlib import Path

from pipeline import llm, video_cost, video_lifecycle


def test_every_call_records_its_model_prompt_version_and_request_id():
    provider = {"id": "mock", "type": "mock"}
    a = llm.call_llm(provider, "mock-model", "System prompt one", "hello", [], {"max_tokens": 50}, {})
    b = llm.call_llm(provider, "mock-model", "System prompt two", "hello", [], {"max_tokens": 50}, {})
    rec = llm.lifecycle(a)
    assert rec["model"] == "mock-model" and len(rec["prompt_version"]) == 10 and rec["request_id"]
    assert a.prompt_version != b.prompt_version and a.request_id != b.request_id


def _run(tmp: Path, chapters: list[dict], files: dict[str, dict]) -> Path:
    run = tmp / "r1"
    run.mkdir(parents=True, exist_ok=True)
    for rel, data in files.items():
        (run / rel).parent.mkdir(parents=True, exist_ok=True)
        (run / rel).write_text(json.dumps(data), encoding="utf-8")
    (run / "run.json").write_text(json.dumps({
        "deck_name": "deck.pdf", "model": "m", "provider": "nope", "status": "done",
        "summary": {"input_tokens": 1000, "output_tokens": 500, "calls": 2},
        "video": {"chapters": chapters}}), encoding="utf-8")
    return tmp


def test_lost_claims_and_kept_bad_pictures_are_named(tmp_path):
    """The backpropagation run: a detected sheet error and an unevaluable sigmoid step were withheld, and a
    picture the critic scored 1 of 5 was kept. Each must show up with its cause."""
    chapters = [{"number": 1, "has_player": True, "attempts": [{"kind": "generate", "checks": {"pace": "fail"}, "raw": "{}"}]}]
    files = {
        "chapters/ch01/education_plan.json": {
            "approved": {"s1": {"statement": "Z = 0.48"}, "s2": {"statement": "never spoken"}},
            "blocked": [{"id": "s3"}, {"id": "s4"}],
            "findings": [{"claim": "s3", "detail": "The worksheet calculated 0.3 - 0.01(0.049241) = 0.30049, which contains an arithmetic error."},
                         {"claim": "s4", "detail": "s4: The proposed calculation could not be independently evaluated."}]},
        "chapters/ch01/script.json": [{"section": 1, "say": "Z equals 0.48. Figure copyright A. Author.", "scene": {"claim_ids": ["s1"]}}],
        "chapters/ch01/measure.json": [{"visual": "AI image", "quality": 1, "warnings": [{"check": "critic", "kind": "unclear"}]}],
    }
    rec = video_lifecycle.run_record("r1", _run(tmp_path, chapters, files))
    ch = rec["chapters"][0]
    causes = {c["id"]: (c["status"], c["cause"]) for c in ch["claims"]}
    assert causes == {"s1": ("taught", ""), "s2": ("approved_not_spoken", "script_left_it_out"),
                      "s3": ("withheld", "source_error_detected"), "s4": ("withheld", "calculation_not_evaluable")}
    assert set(ch["beats"][0]["flags"]) == {"low_scored_picture_kept", "credit_line_narrated"}


def test_a_chapter_without_video_says_why(tmp_path):
    """The CNN run: chapters blocked by the scene check, reported as done."""
    chapters = [{"number": 1, "has_player": False, "state": "fail",
                 "note": "The script still failed its checks, so no video was made for this chapter.",
                 "checks": [{"name": "education_scenes", "status": "fail"}]},
                {"number": 2, "has_player": False, "state": "waiting", "note": ""}]
    rec = video_lifecycle.run_record("r1", _run(tmp_path, chapters, {}))
    assert [c["no_video_cause"] for c in rec["chapters"]] == ["script_gate", "never_finished"]
    assert rec["chapters"][0]["blocked_by"] == ["education_scenes"] and rec["silently_incomplete"]
    inv = video_lifecycle.inventory([rec])
    assert inv["chapters_without_video_by_cause"] == {"script_gate": 1, "never_finished": 1}


def test_cost_is_split_by_stage_and_images_are_counted(tmp_path, monkeypatch):
    monkeypatch.setattr(video_cost, "_prices", lambda provider, model: (1.0, 2.0))   # dollars per million tokens
    chapters = [{"number": 1, "has_player": True, "seconds": 120, "image_cost": 0.068, "ai_images": [{}, {}],
                 "attempts": [{"kind": "generate", "input_tokens": 1_000_000, "output_tokens": 0},
                              {"kind": "critic", "input_tokens": 0, "output_tokens": 500_000}]}]
    row = video_cost.run_cost("r1", _run(tmp_path, chapters, {}), tmp_path / "none.db")
    assert row["cost_usd"]["script"] == 1.0 and row["cost_usd"]["critic"] == 1.0 and row["cost_usd"]["images"] == 0.068
    assert row["cost_usd"]["lesson"] == round((1000 * 1 + 500 * 2) / 1e6, 5)
    assert row["video_minutes"] == 2.0 and row["usd_per_video_minute"] == round(row["total_usd"] / 2, 4)
