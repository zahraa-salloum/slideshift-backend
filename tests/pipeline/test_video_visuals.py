"""Row R43: more pictures in illustrated chapters, with AI images filling the gap."""
import json

import pytest

from pipeline import config, illustrated_video, knobs as knob_defs, lesson, video, video_render, video_visuals
from pipeline.checks import LayoutChecker
from pipeline.checks.animation import PROBE_JS, check_frames
from pipeline.schemas import Theme

from .test_safe_scene import PIXEL
from .test_video import SLIDES, THEME, ALL, FakeBrowser, plan_for


def _beats(count, pictures=()):
    return [{"section": n, "say": "word " * (n + 3), "marks": {}, "explain": "",
             **({"picture": "a cube of small cubes"} if n in pictures else {})} for n in range(1, count + 1)]


def test_ai_images_fill_beats_with_no_visual_up_to_the_share_and_the_limit():
    beats = _beats(10, pictures={7})
    have = {1: "book figure", 2: "drawn diagram"}
    # balanced: 6 of 10 beats, 2 have a visual, so 4 more; the beat the model described comes first
    chosen = video_visuals.wanted(beats, have, "balanced", 10, True)
    assert len(chosen) == 4 and 7 in chosen and not {1, 2} & set(chosen)
    assert len(video_visuals.wanted(beats, have, "many", 10, True)) == 7
    assert video_visuals.wanted(beats, have, "many", 3, True) == sorted(video_visuals.wanted(beats, have, "many", 3, True))
    assert len(video_visuals.wanted(beats, have, "many", 3, True)) == 3          # the limit wins
    assert video_visuals.wanted(beats, have, "many", 10, False) == []            # AI images off
    assert video_visuals.wanted(beats, have, "few", 10, True) == [7]             # 3 of 10: one more


def test_the_picture_description_is_one_plain_line():
    cleaned = video_visuals.picture_text('<script>"a heart" {pumping}</script>')
    assert cleaned == "script a heart pumping /script" and not set('<>"{}') & set(cleaned)
    assert len(video_visuals.picture_text("x " * 300)) <= video_visuals.MAX_PICTURE_CHARS
    assert video_visuals.picture_text(42) == ""


def test_the_image_prompt_asks_for_no_writing_and_never_sends_a_colour_code():
    prompt = video_visuals.prompt_for({"say": "Four cubed is sixty four.", "picture": "a cube of 64 small cubes"},
                                      "Cube roots", THEME.colors())
    assert "a cube of 64 small cubes" in prompt and "no writing" in prompt and "#" not in prompt


def test_an_illustrated_chapter_gets_ai_images_that_wait_for_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(video, "ffmpeg_path", lambda: None)
    knobs = knob_defs.validate({"lesson_components": ALL, "output_mode": "lesson", "temperature": 0, "video": True,
                                "video_voice": "mock", "repair_loops": 1, "video_animation": "illustrated",
                                "video_visuals": "many", "image_provider": "mock", "image_model": "mock-image",
                                "video_director": False, "video_ai_images": True})
    spec = lesson.evaluate(json.dumps(plan_for([1, 2, 3])), SLIDES[:3], THEME, knobs, None, False)["spec"]
    from pipeline.llm import call_llm
    record = video.make_chapter(tmp_path / "ch", "Book", spec, SLIDES[:3], THEME, knobs, {}, FakeBrowser(),
                                lambda system, user, context: call_llm({"type": "mock", "id": "mock"}, "m", system,
                                                                       user, [], knobs, context))
    images = record["ai_images"]
    assert images and all(item["id"].startswith("img") and not item["approved"] for item in images)
    assert {item["id"] for item in images} <= {text["id"] for text in record["ai_texts"]}
    assert record["status"] == "review"                       # the lecturer approves each AI image
    visuals = {check["name"]: check for check in record["checks"]}["visuals"]
    assert visuals["sources"].get("AI image") == len(images)
    rows = {row["beat"]: row for row in record["measure"]}
    assert all(rows[int(item["id"][3:])]["visual"] == "AI image" for item in images)
    page = (tmp_path / "ch" / "video.html").read_text(encoding="utf-8")
    assert video_visuals.AI_CAPTION in page
    assert len(list((tmp_path / "video_images").glob("*.png"))) == len(images)    # cached for a rerun


def test_a_picture_its_caption_and_the_heading_never_overlap_in_a_real_browser():
    theme = Theme()
    beat = {"say": "A cube built from small cubes.", "marks": {"a": {"highlight": "small cubes"}},
            "callout": {"text": "built from small cubes", "mark": "a"}}
    section = {"heading": "Cube roots and cubes"}
    codes = {1: illustrated_video.draw_with_assets(beat, section, "Powers", [{"figure": "ai:1", "ai": True}]),
             2: illustrated_video.draw_with_assets({**beat, "callout": {}}, section, "Powers",
                                                   [{"equation": "4³ = 64"}, {"figure": "ai:2", "ai": True}])}
    media = [{"audio": b"", "extension": "wav", "voice": 6.0, "marks": {"a": 2.0}, "cues": []} for _ in codes]
    page = video_render.page("Powers", theme, media, {}, codes, {"ai:1": PIXEL, "ai:2": PIXEL}, [],
                             capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        probe = browser.probe_page(page, PROBE_JS, [len(media)])
    assert not probe["errors"], probe["errors"]
    found = check_frames(probe, {0, 1}, ["Cube roots and cubes", "A cube built from small cubes.", "4³ = 64",
                                         video_visuals.AI_CAPTION], .8, video_render.allowed_colors(theme), coded=set())
    assert found == {0: [], 1: []}
    texts = {o.get("text") for f in probe["frames"] if f["t"] > 3 for o in f["objects"]}
    assert "Cube roots and cubes" in texts and video_visuals.AI_CAPTION in texts


# ----------------------------------------------------------- the equation scene (row R44)
POWERS = ["6² = 6 × 6 = 36. We say that ‘6 squared is 36’, or ‘6 to the power 2 is 36’.",
          "√79 = 8.8882, to four decimal places. Your calculator will",
          "√a + b = √a + √b.", "However your attention is drawn to a common error. It is not true that",
          "The cube root of a number, is the number which when cubed gives the original number. For example, "
          "because 4³ = 64 we know that the cube root of 64 is 4, written"]


def test_only_the_equation_and_whole_sentences_are_taken_from_a_paragraph():
    found = {item["equation"]: item for item in illustrated_video.book_equations(POWERS)}
    assert set(found) == {"6² = 6 × 6 = 36", "√79 = 8.8882", "√a + b = √a + √b", "4³ = 64"}
    assert found["6² = 6 × 6 = 36"]["words"] == "We say that ‘6 squared is 36’, or ‘6 to the power 2 is 36’."
    assert "calculator will" not in found["√79 = 8.8882"]["words"]           # the cut tail is left out
    assert found["4³ = 64"]["words"].startswith("The cube root of a number") and "written" not in found["4³ = 64"]["words"]
    assert found["√a + b = √a + √b"]["error"] and not found["6² = 6 × 6 = 36"]["error"]
    assert illustrated_video.equation_pieces("2⁵ = 2 × 2 × 2 × 2 × 2 = 32") == ["2⁵", "= 2", "× 2", "× 2", "× 2", "× 2", "= 32"]


def test_the_equation_builds_piece_by_piece_and_a_common_error_is_struck_in_a_real_browser():
    theme = Theme()
    assets = illustrated_video.book_equations(POWERS)
    by = {item["equation"]: item for item in assets}
    beat = {"say": "Six squared is six times six.", "marks": {}}
    codes = {1: illustrated_video.draw_with_assets(beat, {"heading": "Powers"}, "Powers", [by["6² = 6 × 6 = 36"]]),
             2: illustrated_video.draw_with_assets(beat, {"heading": "Square roots"}, "Powers",
                                                   [by["√a + b = √a + √b"], by["4³ = 64"]])}
    media = [{"audio": b"", "extension": "wav", "voice": seconds, "marks": {}, "cues": []} for seconds in (6.0, 9.0)]
    page = video_render.page("Powers", theme, media, {}, codes, {}, [], capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        probe = browser.probe_page(page, PROBE_JS, [len(media)])
    assert not probe["errors"], probe["errors"]
    found = check_frames(probe, {0, 1}, ["Powers", "Square roots", "Six squared is six times six."] + POWERS
                         + ["Common error"], .8, video_render.allowed_colors(theme), coded=set())
    assert found == {0: [], 1: []}
    pieces = [{o["text"] for o in f["objects"] if o.get("text") in ("6²", "= 6", "× 6", "= 36")}
              for f in probe["frames"] if f["beat"] == 0]
    assert any(0 < len(seen) < 4 for seen in pieces) and pieces[-1] == {"6²", "= 6", "× 6", "= 36"}
    shown = {o.get("text") for f in probe["frames"] if f["beat"] == 1 for o in f["objects"]}
    assert "Common error" in shown and not any("written" in (text or "") for text in shown)
