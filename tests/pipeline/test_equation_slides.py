"""Slides with equations as pictures (Feed Forward Neural Networks BackProp.pdf, slides 25 and 26).

Run f2522d729837 found four problems, each tested here:
1. Rebuilt equations sat side by side in narrow columns and ran into each other.
2. Slide 25 is an animation step: a white shape covers its lower half. The hidden text and
   pictures were read anyway, so blank boxes and text that was not visible reached the page.
3. An equation line only 35 pt tall was taken for an icon and lost without any warning.
4. \\log h was drawn as "logh", with no space after the function name.
"""
import json

import pymupdf
import pytest

from pipeline import diagram_render, diagrams, figures, knobs as knob_defs, lesson
from pipeline.checks import LayoutChecker
from pipeline.ingest import _pdf_slide
from pipeline.schemas import Figure, Paragraph, SlideElement, SlideIR, Theme

THEME = Theme(primary="#12355B", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")
PICTURE = {"src": "data:image/png;base64,iVBORw0KGgo=", "alt": "Cost function", "width": 1400, "height": 133}
# The three equations of slide 26, as Gemini 3.5 Flash Lite read them.
EQUATIONS = [
    r"J(\theta) = -\frac{1}{m} \left[ \sum_{i=1}^m y^{(i)} \log h_\theta(x^{(i)}) + (1 - y^{(i)}) "
    r"\log(1 - h_\theta(x^{(i)})) \right] + \frac{\lambda}{2m} \sum_{j=1}^n \theta_j^2",
    r"J(\Theta) = - \frac{1}{m} \left[ \sum_{i=1}^{m} \sum_{k=1}^{K} y_k^{(i)} \log(h_{\Theta}(x^{(i)}))_k "
    r"+ (1 - y_k^{(i)}) \log(1 - (h_{\Theta}(x^{(i)}))_k) \right]",
    r"+ \frac{\lambda}{2m} \sum_{l=1}^{L-1} \sum_{i=1}^{s_l} \sum_{j=1}^{s_{l+1}} (\Theta_{ji}^{(l)})^2",
]


@pytest.fixture(scope="module")
def browser():
    with LayoutChecker() as checker:
        yield checker


def _png(width: int, height: int, color=(40, 90, 160)) -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), False)
    pixmap.set_rect(pixmap.irect, color)
    return pixmap.tobytes("png")


def _areas(page_builder) -> list[pymupdf.Rect]:
    doc = pymupdf.open()
    page_builder(doc.new_page(width=960, height=540))
    with pymupdf.open(stream=doc.tobytes(), filetype="pdf") as made:
        return [rect for rect, _ in figures.find_areas(made)[0]]


# ------------------------------------------------------------- 2. hidden content
def test_text_under_a_covering_shape_is_not_read():
    doc = pymupdf.open()
    page = doc.new_page(width=960, height=540)
    page.insert_text((80, 100), "Recall - For Logistic regression:", fontsize=24)
    page.insert_text((80, 300), "Neural network:", fontsize=24)
    page.draw_rect(pymupdf.Rect(0, 250, 960, 540), color=(1, 1, 1), fill=(1, 1, 1))      # the build step cover
    page.draw_rect(pymupdf.Rect(80, 380, 500, 440), color=(0.1, 0.2, 0.4), fill=(0.1, 0.2, 0.4))
    page.insert_text((100, 420), "White text on a dark box", fontsize=24, color=(1, 1, 1))
    text = " ".join(element.text for element in _pdf_slide(page, 25).elements)
    assert "Recall - For Logistic regression:" in text
    assert "Neural network:" not in text
    assert "White text on a dark box" in text                    # covered by nothing, so it is still read


def test_a_picture_under_a_covering_shape_is_not_a_figure():
    def build(page):
        page.insert_image(pymupdf.Rect(100, 60, 860, 200), stream=_png(760, 140))
        page.insert_image(pymupdf.Rect(100, 300, 860, 440), stream=_png(760, 140))
        page.draw_rect(pymupdf.Rect(0, 250, 960, 540), color=(1, 1, 1), fill=(1, 1, 1))
    assert [round(rect.y0) for rect in _areas(build)] == [60]


def test_a_picture_under_a_box_with_a_border_and_text_is_not_a_figure():
    """Slide 38 hides its equations under boxes with borders and text, so the cover is not one color."""
    def build(page):
        page.insert_image(pymupdf.Rect(100, 300, 600, 340), stream=_png(1000, 80))
        page.draw_rect(pymupdf.Rect(80, 280, 880, 360), color=(0.5, 0, 0.2), fill=(1, 1, 1), width=2)
        page.insert_text((300, 330), "Backward Compute error terms", fontsize=22, color=(0, 0.3, 1))
    assert _areas(build) == []


def test_a_picture_in_one_plain_color_that_is_not_the_background_is_still_a_figure():
    assert len(_areas(lambda page: page.insert_image(pymupdf.Rect(100, 60, 860, 200), stream=_png(760, 140)))) == 1


# ------------------------------------------------------------- 3. short equation lines
def test_a_short_wide_equation_line_is_a_figure_and_an_icon_is_not():
    def build(page):
        page.insert_image(pymupdf.Rect(100, 100, 400, 135), stream=_png(600, 70))     # 300 x 35 pt
        page.insert_image(pymupdf.Rect(20, 20, 50, 50), stream=_png(30, 30))          # an icon
    assert [(round(r.width), round(r.height)) for r in _areas(build)] == [(300, 35)]


def test_pieces_of_one_equation_line_become_one_figure():
    """Slide 26 draws h(x) in R^K and (h(x))_i = i-th output as two pictures on one line."""
    def build(page):
        page.insert_image(pymupdf.Rect(301, 294, 466, 329), stream=_png(330, 70))
        page.insert_image(pymupdf.Rect(500, 294, 798, 329), stream=_png(600, 70))
    assert [(round(r.x0), round(r.x1)) for r in _areas(build)] == [(301, 798)]


def test_figure_texts_follow_the_saved_box_and_never_pair_up_wrong_figures(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=960, height=540)
    page.insert_image(pymupdf.Rect(100, 60, 860, 200), stream=_png(760, 140))
    page.insert_text((120, 120), "inside the picture", fontsize=14)
    path = tmp_path / "source.pdf"
    doc.save(path)
    boxed = SlideIR(number=1, figures=[Figure(id="s1f1", file="a.png", width=10, height=10, box=[100, 60, 860, 200])])
    assert diagrams.figure_texts(path, [boxed]) == {"s1f1": "inside the picture"}
    # A deck read before boxes were saved, whose figures no longer match the areas found now.
    old = SlideIR(number=1, figures=[Figure(id=f"s1f{n}", file="a.png", width=10, height=10) for n in (1, 2)])
    assert diagrams.figure_texts(path, [old]) == {}


# ------------------------------------------------------------- 4. spacing after function names
def test_a_function_name_is_followed_by_a_thin_space_but_not_before_a_bracket():
    assert "<mi>log</mi><mspace" in diagram_render.latex_to_mathml(r"\log h_\theta(x)")
    assert "<mi>sin</mi><mspace" in diagram_render.latex_to_mathml(r"\sin x")
    assert "<mspace" not in diagram_render.latex_to_mathml(r"\log(1 - h)")


def test_a_sum_inside_big_brackets_keeps_its_limits_above_and_below():
    markup = diagram_render.latex_to_mathml(r"\left[ \sum_{i=1}^m y_i \right] + \sum_{j=1}^n x")
    assert "<msubsup><mo>&#x02211;" not in markup and markup.count("<munderover><mo>&#x02211;") == 2
    assert markup.count("<munderover>") == markup.count("</munderover>")
    assert "<msub><mi>y</mi>" in markup                          # ordinary indices stay where they were


# ------------------------------------------------------------- 1. equations on the page
def equation_page(layout: str, browser):
    slide = SlideIR(number=26, title="Cost function",
                    elements=[SlideElement(id="e1", kind="title", text="Cost function",
                                           paragraphs=[Paragraph(text="Cost function")]),
                              SlideElement(id="e2", kind="text", text="Recall - For Logistic regression:\nNeural network:",
                                           paragraphs=[Paragraph(text="Recall - For Logistic regression:"),
                                                       Paragraph(text="Neural network:")])],
                    figures=[Figure(id=f"s26f{n}", file="x.png", width=1400, height=133) for n in (1, 2, 3)])
    sources = {}
    for n, latex in enumerate(EQUATIONS, start=1):
        spec, problems = diagrams.parse_reply(json.dumps({"kind": "equation", "equations": [latex]}), diagrams.KINDS)
        assert spec is not None, problems
        figure_id = f"s26f{n}"
        sources[figure_id] = {**PICTURE, "diagram": diagram_render.render(spec, figure_id, PICTURE),
                              "record": {"figure": figure_id, "slide": 26, "kind": "equation", "status": "rebuilt",
                                         "labels": "unverified", "reason": ""}}
    plan = {"title": "Cost function", "sections": [
        {"component": "text", "heading": "Cost function", "source_slides": [26], "reason": "Two labels.",
         "text": "Recall - For Logistic regression:\nNeural network:", "figures": ["s26f1", "s26f2", "s26f3"]}]}
    values = knob_defs.validate({"output_mode": "lesson", "lesson_layout": layout, "figure_mode": "rebuild"})
    return lesson.evaluate(json.dumps(plan), [slide], THEME, values, browser, False, sources)


@pytest.mark.parametrize("layout", ["scroll", "slides"])
def test_wide_equations_fit_their_own_row_on_every_screen(layout, browser):
    if not browser.available:
        pytest.skip(browser.reason)
    outcome = equation_page(layout, browser)
    check = next(check for check in outcome["checks"] if check["name"] == "layout")
    assert check["status"] == "pass", check["findings"]


def test_each_equation_gets_the_full_width_and_stays_readable(browser):
    if not browser.available:
        pytest.skip(browser.reason)
    html = equation_page("scroll", browser)["html"]
    page = browser._page
    for width, smallest in ((1280, 17), (390, 14)):
        page.set_viewport_size({"width": width, "height": 720})
        page.set_content(html, wait_until="load")
        boxes = page.evaluate("""() => [...document.querySelectorAll('.dg-eq')].map(box => {
            const math = box.querySelector('math'), section = box.closest('.sec');
            return {box: box.closest('.diagram').getBoundingClientRect().width,
                    section: section.getBoundingClientRect().width,
                    size: parseFloat(getComputedStyle(math).fontSize)}; })""")
        assert len(boxes) == 3
        for box in boxes:
            assert box["box"] >= 0.95 * box["section"], (width, box)      # a row of its own, not a narrow column
            assert box["size"] >= smallest, (width, box)                    # shrunk to fit, but never unreadable


def test_show_original_sits_beside_an_equation_and_below_it_on_a_phone(browser):
    """Run 996411ca6fc3: a row of its own per button made slide 26 (four equations) 28% too tall."""
    if not browser.available:
        pytest.skip(browser.reason)
    html = equation_page("scroll", browser)["html"]
    page = browser._page
    for width, beside in ((1280, True), (390, False)):
        page.set_viewport_size({"width": width, "height": 720})
        page.set_content(html, wait_until="load")
        places = page.evaluate("""() => [...document.querySelectorAll('.diagram')].map(figure => {
            const eqs = figure.querySelector('.dg-eqs').getBoundingClientRect(),
                  button = figure.querySelector('[data-show="dg-orig"]').getBoundingClientRect();
            return {beside: button.left >= eqs.right && button.top < eqs.bottom,
                    below: button.top >= eqs.bottom - 1}; })""")
        assert len(places) == 3
        for place in places:
            assert place["beside" if beside else "below"], (width, place)


def test_an_equation_beside_a_picture_on_a_bullets_slide_is_shown(browser):
    # Row 237 (run f7ea723fb1a9, slide 18): the second of two figures, an equation, was 0 px wide.
    # The slide centres a figure's content, and an equation sizes itself from its box.
    if not browser.available:
        pytest.skip(browser.reason)
    from pipeline.render import render_slide
    from pipeline.schemas import SlideSpec

    picture = {**PICTURE, "src": "data:image/png;base64,"
               + __import__("base64").b64encode(_png(600, 82)).decode()}
    equation = diagram_render.render(
        diagrams.Equations(kind="equation", equations=[r"\text{CPU time} = \frac{a}{b}"]), "s18f2")
    spec = SlideSpec(layout="bullets", title="Instruction Performance",
                     items=[{"text": "The term CPI", "sub": [], "bullet": True}], figures=["s18f1", "s18f2"])
    html = render_slide(spec, THEME, 18, 25, figures={
        "s18f1": picture, "s18f2": {**picture, "diagram": equation}})
    page = browser._page
    page.set_viewport_size({"width": 1280, "height": 720})
    page.set_content(html, wait_until="load")
    width = page.evaluate("document.querySelector('[data-figure=s18f2] .dg-eqs').getBoundingClientRect().width")
    assert width > 300
