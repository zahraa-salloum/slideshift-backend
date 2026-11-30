"""Phase 2 of VIDEO_QUALITY_PLAN: one authoritative scene model; script and subtitles derive from it exactly;
every version is kept and can be restored byte for byte, as a whole or one component of one scene."""
import json

from pipeline import config, scene_model as sm
from tests.pipeline.test_video import FakeBrowser, _chapter_with


def _made_chapter(tmp_path, monkeypatch):
    """A chapter made by the real pipeline (mock model and voice), saved as a run the model can read."""
    record = _chapter_with(FakeBrowser(), tmp_path, monkeypatch)
    run_dir = config.RUNS_DIR / "r1"
    (run_dir / "chapters").mkdir(parents=True)
    (tmp_path / "ch").rename(run_dir / "chapters" / "ch01")
    (run_dir / "run.json").write_text(json.dumps({
        "deck_id": "d1", "deck_name": "Book.pdf", "knobs": {"video_voice": "mock"},
        "video": {"chapters": [{**{k: v for k, v in record.items() if k not in {"attempts", "beats"}}, "number": 1,
                                "title": "Pages 1 to 3", "first": 1, "last": 3}]}}), encoding="utf-8")
    return run_dir / "chapters" / "ch01"


def test_a_new_chapter_round_trips_exactly(tmp_path, monkeypatch):
    folder = _made_chapter(tmp_path, monkeypatch)
    assert (folder / "timing.json").exists()
    model = sm.from_chapter("r1", 1)
    assert model.scenes and all(s.scene_id.startswith("r1.c1.s") for s in model.scenes)
    assert sm.subtitles(model) == (folder / "video.srt").read_text(encoding="utf-8")
    saved = json.loads((folder / "script.json").read_text(encoding="utf-8"))
    for derived, beat in zip(sm.script(model), saved):
        assert derived["say"] == beat["say"] and derived["section"] == beat["section"]
    assert all(s.audio["where"].startswith("video.html#TIMINGS.b") and s.duration > 0 for s in model.scenes)


def test_statuses_are_kept_apart():
    claim = sm._claim("c1", {"statement": "x = 0.3 - 0.01 * 0.049241 = 0.299508", "kind": "calculation",
                              "sources": ["p5e1"], "calculation": {"expression": "0.3 - 0.01 * 0.049241", "result": "0.299508"},
                              "correction": {"printed": "0.30049", "correct": "0.299508"}}, "pass")
    assert (claim.source_fidelity, claim.math_check, claim.external_evidence, claim.user_approval) == (
        "corrected", "corrected", "not_applicable", "pending")
    assert claim.source_pages == [5]


def test_every_version_is_kept_and_restores_byte_for_byte(tmp_path, monkeypatch):
    folder = _made_chapter(tmp_path, monkeypatch)
    store = sm.Store(folder)
    first = store.save(sm.from_chapter("r1", 1), "built")
    original = (store.history / "0001.json").read_bytes()
    assert store.save(sm.from_chapter("r1", 1), "built").version == 1        # unchanged: no new version

    model = store.current()
    model.scenes[0].narration[0].text = "An edited sentence."
    model.scenes[0].visual.code = "const p = panel(0);"
    edited = store.save(model, "narration", "lecturer edit", scene=model.scenes[0].scene_id, author="lecturer")
    assert edited.version == 2 and store.current().scenes[0].narration[0].text == "An edited sentence."

    back = store.restore(first.version, author="lecturer")
    assert back.version == 3 and (store.root / "model.json").read_bytes() == original
    assert [r.component for r in store.log()] == ["built", "narration", "restore"]


def test_one_component_of_one_scene_can_be_restored(tmp_path, monkeypatch):
    folder = _made_chapter(tmp_path, monkeypatch)
    store = sm.Store(folder)
    store.save(sm.from_chapter("r1", 1), "built")
    model = store.current()
    before_visual = model.scenes[0].visual.code
    model.scenes[0].narration[0].text = "Edited words."
    model.scenes[0].visual.code = "edited code"
    store.save(model, "scene", "two edits")
    store.restore_component(1, 1, "narration")
    now = store.current()
    assert now.scenes[0].narration[0].text != "Edited words." and now.scenes[0].visual.code == "edited code"
    assert before_visual != "edited code"
