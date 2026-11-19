"""Row 226: the font chosen for a course or project was saved but never reached the pages, which
used the system font. It is now built into every slide and lecture page (fonts.py)."""
from pipeline import knobs as knob_defs
from pipeline.fonts import FONTS, font_css
from pipeline.lesson_render import render_lesson
from pipeline.render import render_slide
from pipeline.schemas import SlideSpec, Theme


def test_each_font_is_built_into_the_page_and_used():
    for name in FONTS:
        css = font_css(name)
        assert css.count("@font-face") == 2
        assert "data:font/woff2;base64," in css
        assert css.endswith(f'html,body{{font-family:"{name}",{FONTS[name][1]}}}')
    assert font_css("") == ""
    assert font_css("Comic Sans") == ""


def test_slides_and_lectures_use_the_chosen_font():
    spec = SlideSpec.model_validate({"layout": "bullets", "title": "Fonts", "items": ["One"]})
    slide = render_slide(spec, Theme(), 1, 2, font_name="Source Serif 4")
    assert '"Source Serif 4",serif' in slide
    assert "@font-face" not in render_slide(spec, Theme(), 1, 2)
    from pipeline.lesson import LessonPlan

    plan = LessonPlan.model_validate({"title": "Fonts", "sections": [
        {"component": "text", "heading": "One", "source_slides": [1], "reason": "r", "text": "t"}]})
    page = render_lesson(plan, Theme(), lambda text: True, False, font_name="Plus Jakarta Sans")
    assert '"Plus Jakarta Sans",sans-serif' in page


def test_the_font_is_a_run_setting():
    assert knob_defs.validate({"font": "Inter"})["font"] == "Inter"
    assert knob_defs.validate({})["font"] == ""
