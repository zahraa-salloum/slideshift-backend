"""Row 324: the Field Notes lesson template was published with CSS cut off in its last rule
(".timeline>li::before{...;top:"). It went into the page before the code and diagram styles, so
the code screen lost its lines, its colours and its Copy code button."""
from pipeline import template_check, templates
from pipeline.lesson_render import CSS as LESSON_CSS  # noqa: F401 - the page's own styles load
from pipeline.render import render_slide
from pipeline.schemas import SlideSpec, Theme

CUT = ".card{border-radius:16px}\n.timeline>li::before{width:30px;height:30px;left:0;top:"


def test_a_rule_left_open_is_dropped():
    assert templates.closed(CUT) == ".card{border-radius:16px}"
    whole = ".a{color:var(--text)}@media (max-width:600px){.a{padding:0}}/* } */.b::after{content:'}'}"
    assert templates.closed(whole) == whole
    assert templates.closed("") == ""


def test_the_styles_after_a_cut_template_still_apply():
    spec = SlideSpec.model_validate({"layout": "bullets", "title": "Timing a page load", "items": ["one"]})
    html = render_slide(spec, Theme(), 2, 10, template_css=CUT)
    assert "top:" not in html.split(".timeline>li::before", 1)[-1][:40] or ".timeline" not in html
    assert ":root{--fit:" in html.split(".card{border-radius:16px}", 1)[1]


def test_a_cut_template_is_not_published():
    assert "The CSS is cut off: its last rule is not closed." in template_check.lint(CUT, "lesson")
    assert not any("cut off" in problem for problem in template_check.lint(".card{border-radius:16px}", "lesson"))


def test_figures_get_no_frame_from_a_template():
    """Row 326: six slide templates framed the figure area and its picture (".fig img,.fig{border:...}"),
    so a chart or a code panel got a box, or two. The page takes the frame off, and the lint refuses it."""
    import pytest
    from pipeline.checks import LayoutChecker

    framing = ".fig img,.fig{border-radius:4px;border:1.5px solid var(--primary);box-shadow:6px 6px 0 var(--accent)}"
    problems = template_check.lint(framing, "slides")
    assert any(problem.startswith("Figures get no frame") for problem in problems)
    for fine in (".fig img{border-radius:12px}", ".fig{border:0}", ".card{border:1px solid var(--line)}",
                 ".figure-note{border:1px solid var(--line)}"):
        assert not any("no frame" in problem for problem in template_check.lint(fine, "slides")), fine

    spec = SlideSpec.model_validate({"layout": "figure", "title": "Load time by step", "figures": ["s10f1"]})
    picture = {"s10f1": {"src": "data:image/png;base64,AA", "alt": "chart", "width": 600, "height": 400}}
    html = render_slide(spec, Theme(), 10, 12, figures=picture, template_css=framing)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        browser.measure(html, 14)
        frames = browser._page.evaluate("""() => [...document.querySelectorAll('.fig, .fig img')].map(e => {
            const s = getComputedStyle(e); return [s.borderTopWidth, s.boxShadow]; })""")
    assert frames and all(width == "0px" and shadow == "none" for width, shadow in frames), frames
