import json

import pytest

from pipeline import icons, storyboard, video, video_render
from pipeline.checks import LayoutChecker
from pipeline.checks.animation import PROBE_JS
from pipeline.checks.lesson_text import Source
from pipeline.schemas import Theme


def test_safe_scene_drops_table_numbers_missing_from_the_book():
    topic = "Protons neutrons electrons helium nuclei react during atomic processes"
    source = Source(["Particles in Nuclear Reactions", topic, "A proton has mass number 1."], .8)
    section = {"heading": "Particles in Nuclear Reactions", "rows": [[topic, "0"]]}
    assert source.covers(video_render._items(section)[0])
    checked = video.book_section(section, [], source, False)
    assert checked["rows"] == []
    assert "Particles in Nuclear Reactions" in video_render.safe_code(checked, "Atoms", [])
    assert "· 0" not in video_render.safe_code(checked, "Atoms", [])


def test_long_quiz_options_leave_room_for_the_prompt_and_feedback():
    media = [{"audio": b"", "extension": "wav", "voice": 4, "marks": {}, "cues": []}]
    question = {"id": "agents", "after": 0, "question": "What is the primary difference between a chatbot and an agent?",
                "options": ["Chatbots use language models while agents do not.",
                            "Agents perform actions to accomplish goals, rather than only answering a message.",
                            "Chatbots are fully autonomous planners.",
                            "There is no difference between the two."],
                "answer": 1, "explanation": "An agent can act toward a goal."}
    page = video_render.page("Agents", Theme(), media, {}, {1: "panel(0);"}, {}, [question], capture=True)
    probe = """async () => {
      seek(1, false);
      await new Promise(resolve => requestAnimationFrame(resolve));
      const card = document.querySelector('.card.quiz');
      const rect = selector => card.querySelector(selector).getBoundingClientRect();
      const prompt = rect('.prompt'), options = rect('.opts');
      const buttons = card.querySelectorAll('.opt');
      buttons[0].click();
      const wrong = card.querySelector('.fb.no') !== null;
      buttons[1].click();
      const correct = card.querySelector('.fb.ok') !== null;
      await new Promise(resolve => requestAnimationFrame(resolve));
      return { width: prompt.width, stacked: prompt.bottom <= options.top,
               fits: card.getBoundingClientRect().bottom <= document.getElementById('ui').getBoundingClientRect().bottom,
               wrong, correct, next: !card.querySelector('.go').hidden };
    }"""
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        result = browser.probe_page(page, probe, None)
    assert result["width"] >= 700 and result["stacked"] and result["fits"]
    assert result["wrong"] and result["correct"] and result["next"]


def test_sparse_icon_compare_warns_without_failing_the_stage():
    theme = Theme()
    asset = icons.data_uri("atom", theme.primary)
    side = {"icon": "atom", "label": "Atom", "points": [], "at": ""}
    scene = {"template": "compare", "title": "Atoms", "left": side, "right": side}
    code = storyboard.scene_code(scene, {("icon", "atom"): "icon:atom"}, [], 5, [], {})
    media = [{"audio": b"", "extension": "wav", "voice": 5, "marks": {}, "cues": []}]
    page = video_render.page("Atoms", theme, media, {}, {1: code}, {"icon:atom": asset}, [],
                             capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        probe = browser.probe_page(page, PROBE_JS, [1])
    result = video.stage_check(probe, 1, ["Atoms", "Atom"], .8, theme, "", density=True)
    assert result["status"] == "warn"
    assert result["beats"] == []
    assert any(f["kind"] == "empty_stage" and f["beat"] == 1 for f in result["findings"])


@pytest.mark.parametrize(("first", "second", "expected", "code"), [(1, 4, 4, "new code"), (2, 1, 2, "old code")])
def test_critic_rescores_only_replans_and_keeps_the_better_scene(monkeypatch, first, second, expected, code):
    from pipeline import video_critic, video_measure
    from pipeline.llm import LLMResult

    seen = []
    best = {1: {"scene": "old", "extras": []}, 2: {"scene": "strong", "extras": []}}
    fallbacks = {1: "old code", 2: "other"}
    def critique(_beats, _media, numbers, html, _browser, _ask):
        seen.append((numbers, html))
        answer = {n: {"score": (first if len(seen) == 1 else second) if n == 1 else 5,
                      "problem": "unclear", "fix": "explain"} for n in numbers}
        return answer, LLMResult(text=json.dumps(answer))
    monkeypatch.setattr(video_critic, "critique", critique)
    def replan(numbers, _notes, _left):
        assert numbers == {1}
        best[1] = {"scene": "new", "extras": []}
        fallbacks[1] = "new code"
        return {"beats": [1], "attempts": [], "ai_images": [], "cost": 0}
    beats = [{"say": "Atom", "section": 0}, {"say": "Cell", "section": 0}]
    result = video.critic_pass(beats, [], best, lambda *_, **kw: fallbacks[1], None, None, {}, {}, replan, fallbacks)
    assert seen == [([1, 2], "old code"), ([1], "new code")]
    assert fallbacks[1] == code and best[1]["quality"] == expected
    assert best[1]["quality_first"] == first and best[1]["quality_replanned"] == second
    assert "before" in result["check"]["summary"] and "after" in result["check"]["summary"]
    rows = video_measure.beat_rows(beats, None, [], [], best)
    assert rows[0]["quality_first"] == first and rows[0]["quality_replanned"] == second
    assert "Clarity before / after" in video_measure.report([], rows)

