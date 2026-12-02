import copy
import json

import pytest

from app.core.errors import AppError, ConflictError
from app.services.video_studio import Studio
from pipeline import tts, video_render, video_revision
from pipeline.checks import LayoutChecker

ONE = "A producer places a message at the tail."
TWO = "A consumer removes a message at the head."
PLAN = {"sections": [{"heading": "Message queue", "source_slides": [1], "items": [ONE, TWO]}]}
CLAIMS = {
    "tail": {"id": "tail", "section": 1, "statement": ONE, "sources": ["p1e1"]},
    "head": {"id": "head", "section": 1, "statement": TWO, "sources": ["p1e2"]},
}
RUN = {"theme": {}, "knobs": {}, "provider": "gemini"}


@pytest.fixture
def studio(tmp_path, monkeypatch):
    from pipeline.schemas import SlideElement, SlideIR, Theme

    slides = [
        SlideIR(
            number=1,
            title="Message queue",
            elements=[
                SlideElement(id="one", kind="text", text=ONE),
                SlideElement(id="two", kind="text", text=TWO),
            ],
        )
    ]
    entries = {"p1e1": {"page": 1, "text": ONE}, "p1e2": {"page": 1, "text": TWO}}
    monkeypatch.setattr(video_revision, "context", lambda *_: (PLAN, slides, entries))
    media = [
        {
            "audio": tts.silent_wav(2),
            "extension": "wav",
            "voice": 2,
            "title": "Message queue",
            "marks": {},
            "cues": [{"at": 0, "end": 2, "text": sentence}],
        }
        for sentence in (ONE, TWO)
    ]
    scenes = {
        i: video_render.safe_code({"heading": "Message queue", "items": [text]}, "Messages", [])
        for i, text in enumerate((ONE, TWO), 1)
    }
    page = video_render.page("Message queue", Theme(), media, {}, scenes, {}, [], illustrated=True)
    (tmp_path / "video.html").write_text(page, encoding="utf-8")
    source = {
        "approved": CLAIMS,
        "blocked": [{"id": "wrong", "section": 1}],
        "findings": [{"claim": "wrong", "detail": "The source conflicts with this claim."}],
    }
    (tmp_path / "education_plan.json").write_text(json.dumps(source), encoding="utf-8")
    chapter = {
        "number": 1,
        "title": "Message queue",
        "first": 1,
        "last": 1,
        "state": "pass",
        "has_player": True,
        "has_mp4": True,
        "voice": "mock",
        "checks": [],
        "ai_texts": [],
        "beats": [
            {
                "section": 1,
                "say": text,
                "explain": "",
                "duration": 2.6,
                "scene": {
                    "title": "Message queue",
                    "objective": "Understand the queue",
                    "visual_purpose": "Show a source sentence",
                    "transition": "cut",
                    "claim_ids": [key],
                },
            }
            for text, key in ((ONE, "tail"), (TWO, "head"))
        ],
        "attempts": [
            {
                "kind": "video_verify",
                "raw": json.dumps(
                    {
                        "claims": [
                            {
                                "id": "wrong",
                                "verdict": "source_conflict",
                                "reason": "Conflicts with the source.",
                            }
                        ]
                    }
                ),
            }
        ],
    }
    return Studio(tmp_path, chapter)


def test_claim_approval_keeps_the_evidence_status_and_blocks_contradictions(studio):
    initial = studio.view(RUN)
    assert initial["exports"]["draft"]
    studio.decide(RUN, "tail", "APPROVED")
    claims = {item["id"]: item for item in studio.view(RUN)["claims"]}
    assert claims["tail"]["review"] == "APPROVED"
    assert claims["tail"]["evidence"] == "SOURCE_SUPPORTED"
    assert claims["tail"]["sources"][0]["page"] == 1
    with pytest.raises(AppError, match="contradiction"):
        studio.decide(RUN, "wrong", "APPROVED")
    studio.decide(RUN, "tail", "REJECTED")
    assert not studio.view(RUN)["exports"]["verified"]
    assert not studio.view(RUN)["exports"]["reviewed"]


def test_one_scene_preview_preserves_other_audio_and_restores_the_original(studio, monkeypatch):
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
    original = (studio.folder / "video.html").read_text(encoding="utf-8")
    before, _, _ = video_revision._json_span(original, "window.TIMINGS = ")
    original_other = copy.deepcopy(studio.chapter["beats"][1])
    monkeypatch.setattr(video_revision, "_suggest", lambda *_: (ONE, 11, 8))
    draft, usage = studio.propose(RUN, 1, "prompt", "Keep the verified explanation.", "original")
    assert usage == (11, 8)
    assert studio.current()[0] == "original"
    candidate = studio.folder / "revisions" / draft
    after, _, _ = video_revision._json_span(
        (candidate / "video.html").read_text(encoding="utf-8"), "window.TIMINGS = "
    )
    assert before["b2"] == after["b2"]
    assert before["b1"] != after["b1"]
    assert "-->" in (candidate / "video.srt").read_text(encoding="utf-8")
    studio.apply(draft, "original")
    reopened = Studio(studio.folder, studio.chapter)
    active, _, chapter = reopened.current()
    assert active == draft
    assert chapter["beats"][1] == original_other
    assert not chapter["has_mp4"]
    with pytest.raises(ConflictError):
        reopened.apply(draft, "original")
    reopened.lock(1, True)
    assert reopened.view(RUN)["locked"] == [1]
    with pytest.raises(ConflictError, match="Unlock"):
        reopened.apply("original", draft, restore=True)
    reopened.lock(1, False)
    reopened.apply("original", draft, restore=True)
    assert reopened.current()[1] == studio.folder
    assert (studio.folder / "video.html").read_text(encoding="utf-8") == original


def test_rejected_prompt_publishes_no_draft(studio, monkeypatch):
    monkeypatch.setattr(
        video_revision, "_suggest", lambda *_: ("A consumer enters at the tail.", 11, 8)
    )
    with pytest.raises(AppError, match="checked claims"):
        studio.propose(RUN, 1, "prompt", "Reverse the flow.", "original")
    assert studio.current()[0] == "original"
    assert studio.view(RUN)["history"] == []


def test_export_requires_all_claims_and_keeps_review_separate(studio):
    chapter = studio.chapter
    chapter["checks"] = [
        {"name": name, "status": "pass"}
        for name in ("narration_source", "education_scenes", "stage")
    ]
    assert studio.view(RUN)["exports"] == {"draft": True, "verified": True, "reviewed": True}
    for claim in ("tail", "head"):
        studio.decide(RUN, claim, "APPROVED")
    assert studio.view(RUN)["exports"] == {"draft": True, "verified": True, "reviewed": True}
    chapter["beats"][0]["scene"]["claim_ids"].append("missing")
    assert studio.view(RUN)["exports"] == {"draft": True, "verified": False, "reviewed": False}


def test_rejected_claim_is_removed_from_narration_and_captions(studio):
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
    beat = studio.chapter["beats"][0]
    beat["scene"]["claim_ids"] = ["tail", "head"]
    studio.decide(RUN, "tail", "REJECTED")
    draft, _ = studio.propose(RUN, 1, "narration", TWO, "original")
    studio.apply(draft, "original")
    _, folder, chapter = studio.current()
    assert chapter["beats"][0]["scene"]["claim_ids"] == ["head"]
    assert chapter["beats"][0]["say"] == TWO
    captions = (folder / "video.srt").read_text(encoding="utf-8")
    assert ONE not in captions
    assert TWO in captions


def test_accepting_uncertainty_does_not_verify_the_claim(studio):
    plan_file = studio.folder / "education_plan.json"
    plan = json.loads(plan_file.read_text(encoding="utf-8"))
    plan["blocked"].append({"id": "uncertain", "section": 1})
    plan_file.write_text(json.dumps(plan), encoding="utf-8")
    chapter = studio.chapter
    chapter["checks"] = [
        {"name": name, "status": "pass"}
        for name in ("narration_source", "education_scenes", "stage")
    ]
    chapter["beats"][0]["scene"]["claim_ids"] = ["uncertain"]
    studio.decide(RUN, "uncertain", "APPROVED")
    studio.decide(RUN, "head", "APPROVED")
    studio.decide(RUN, "wrong", "REJECTED")
    review = studio.view(RUN)
    claims = {c["id"]: c for c in review["claims"]}
    assert (claims["uncertain"]["evidence"], claims["uncertain"]["review"]) == (
        "UNVERIFIED",
        "APPROVED",
    )
    assert claims["wrong"]["review"] == "REJECTED"
    assert review["exports"] == {"draft": True, "verified": False, "reviewed": True}


def test_particle_scattering_requires_the_active_cited_evidence():
    from pipeline.video_scene_edit import options

    beat = {"section": 1, "scene": {"claim_ids": ["foil"]}}
    spec = {"sections": [{"source_slides": [3]}]}
    evidence = {"foil": {"statement": "The foil experiment", "sources": ["p3e1"]}}
    sources = {
        "p3e1": {
            "page": 3,
            "kind": "text",
            "text": "Alpha particles pass through gold foil. A few bounce back.",
        }
    }
    assert options(spec, beat, sources, {}, evidence)["scattering"]
    assert not options(spec, beat, sources, {}, {})["scattering"]
    evidence["foil"]["sources"] = ["not-cited"]
    assert not options(spec, beat, sources, {}, evidence)["scattering"]


def test_particle_scattering_curves_show_passage_and_reversal():
    from pipeline.video_scene_edit import scattering_tracks

    tracks = scattering_tracks()
    assert len(tracks) >= 5
    assert all(track[0][0] == -6 for track in tracks)
    assert all(-6 <= x <= 6 and -4 <= y <= 4 for track in tracks for x, y in track)
    assert tracks[0][-1][0] > 5
    assert tracks[len(tracks) // 2][-1][0] < -5
