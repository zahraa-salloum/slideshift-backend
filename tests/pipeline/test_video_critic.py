"""Row R48: a model that can see scores each scene, and weak scenes are planned again once."""
import json

from pipeline import config, knobs as knob_defs, lesson, video, video_critic
from pipeline.llm import LLMResult

from .test_video import ALL, SLIDES, THEME, FakeBrowser, plan_for


def test_scores_are_read_and_clamped():
    reply = json.dumps({"scenes": {"1": {"score": 9, "problem": "x"}, "2": {"score": 0}, "7": {"score": 3},
                                   "3": {"problem": "no score"}}})
    assert video_critic.parse(reply, [1, 2, 3]) == {1: {"score": 5, "problem": "x", "fix": ""},
                                                    2: {"score": 1, "problem": "", "fix": ""}}
    assert video_critic.parse("not json", [1]) == {}


def test_a_weak_scene_is_planned_again_with_the_critics_words(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(video, "ffmpeg_path", lambda: None)
    knobs = knob_defs.validate({"lesson_components": ALL, "output_mode": "lesson", "temperature": 0, "video": True,
                                "video_voice": "mock", "repair_loops": 1, "video_animation": "illustrated",
                                "image_provider": "mock", "image_model": "mock-image"})
    spec = lesson.evaluate(json.dumps(plan_for([1, 2, 3])), SLIDES[:3], THEME, knobs, None, False)["spec"]
    from pipeline.llm import call_llm
    asked = []

    def ask(system, user, context):
        asked.append((context.get("mode"), user, len(context.get("images") or [])))
        if context.get("mode") == "video_critic":
            scores = {str(n): {"score": 4} for n in context["numbers"]}
            scores["2"] = {"score": 1, "problem": "A clock does not show alpha particles.", "fix": "Use an image."}
            return LLMResult(text=json.dumps({"scenes": scores}), input_tokens=9, output_tokens=9)
        return call_llm({"type": "mock", "id": "mock"}, "m", system, user, [], knobs, context)
    record = video.make_chapter(tmp_path / "ch", "Book", spec, SLIDES[:3], THEME, knobs, {}, FakeBrowser(), ask)
    critic = [entry for entry in asked if entry[0] == "video_critic"]
    assert len(critic) == 2 and critic[0][2] == len(record["beats"])
    assert critic[1][2] == 1  # only the replanned beat is scored again
    boards = [entry for entry in asked if entry[0] == "video_storyboard"]
    assert len(boards) == 2 and "A clock does not show alpha particles." in boards[1][1]
    assert "Beat 2," in boards[1][1] and "Beat 3," not in boards[1][1]       # only the weak beat again
    check = {c["name"]: c for c in record["checks"]}["critic"]
    assert check["status"] == "warn" and "1 weak" in check["summary"]
    rows = {row["beat"]: row for row in record["measure"]}
    assert rows[2]["quality"] == 1 and rows[3]["quality"] == 4


def test_without_a_browser_the_critic_is_skipped(tmp_path, monkeypatch):
    class NoFilm(FakeBrowser):
        def film(self, html, frames, on_frame):
            raise RuntimeError("No browser is available to film the video")
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(video, "ffmpeg_path", lambda: None)
    knobs = knob_defs.validate({"lesson_components": ALL, "output_mode": "lesson", "temperature": 0, "video": True,
                                "video_voice": "mock", "repair_loops": 1, "video_animation": "illustrated",
                                "image_provider": "mock", "image_model": "mock-image"})
    spec = lesson.evaluate(json.dumps(plan_for([1, 2, 3])), SLIDES[:3], THEME, knobs, None, False)["spec"]
    from pipeline.llm import call_llm
    record = video.make_chapter(tmp_path / "ch", "Book", spec, SLIDES[:3], THEME, knobs, {}, NoFilm(),
                                lambda s, u, c: call_llm({"type": "mock", "id": "mock"}, "m", s, u, [], knobs, c))
    assert {c["name"]: c["status"] for c in record["checks"]}["critic"] == "skipped"
    assert record["status"] in ("pass", "review")
