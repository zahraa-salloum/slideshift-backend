"""Phase 6 gate: nothing drawn after it is spoken; subtitles inside their beat's voice."""
import json

import pytest

from pipeline import network_scene as ns, sync_check
from tests.pipeline.test_network_scene import DATA


def _page(tmp_path, timings, scenes):
    (tmp_path / "video.html").write_text("<script>window.TIMINGS = " + json.dumps(timings) + ";</script>", encoding="utf-8")
    (tmp_path / "semantic-scenes.json").write_text(json.dumps({"scenes": scenes}), encoding="utf-8")
    return tmp_path


CUES = [[0.0, "Now we perform forward propagation.", 2.0], [2.0, "First, Z one two evaluates to 0.48.", 4.0]]


def test_a_value_drawn_after_it_is_spoken_is_reported(tmp_path):
    late = [{"beat": 2, "rendered": True, "events": [{"action": "forward", "value": 0.48, "at": 5.5}]}]
    report = sync_check.chapter(_page(tmp_path, {"b2": {"dur": 6.0, "cues": CUES}}, late))
    assert not report["ok"] and report["late"][0]["spoken"] < 4.0


def test_a_value_drawn_from_its_subtitle_is_on_time(tmp_path):
    """With an estimated voice the network events used even staging and showed values 1 to 8 seconds early or late;
    they now follow the subtitle that says the value."""
    net = ns.recognize(DATA)
    beat = next(b for b in DATA["beats"] if "0.48" in b["say"])
    clip = {"words": [], "voice": 4.0, "estimated_timing": True,
            "cues": [{"at": a, "text": t, "end": e} for a, t, e in CUES]}
    scene = ns.plan(net, beat, clip, DATA, lambda pattern, c: None)
    event = next(e for e in scene["events"] if e.get("value") == 0.48)
    said = sync_check.spoken_at(CUES, 0.48)
    assert said - event["at"] == pytest.approx(ns.LEAD)
    report = sync_check.chapter(_page(tmp_path, {"b4": {"dur": 4.0, "cues": CUES}}, [{"beat": 4, **scene}]))
    assert report["late"] == []


def test_overlapping_or_overlong_subtitles_are_reported(tmp_path):
    cues = [[0.0, "One.", 2.0], [1.5, "Two overlaps.", 3.0], [3.0, "Three runs past the voice.", 5.0]]
    report = sync_check.chapter(_page(tmp_path, {"b1": {"dur": 4.0, "cues": cues}}, []))
    assert len(report["subtitles"]) == 2
