"""Run 2d1f2fcecb5d (EECE 490 C4, slides mode, 214 slides).

Row 318: bullets had no place for the slide's lead in sentence, so both replies for slide 201 were
refused and it had no page.
Row 319: the hat of y-hat sits on its y by design, but the layout check called it an overlap
(slides 96, 114 and 119).
"""
import pytest

from pipeline.render import render_slide
from pipeline.schemas import SlideSpec, Theme

LEAD = "The entropy of a discrete random variable is a number that quantifies the uncertainty."


def test_bullets_show_their_lead_in_sentence():
    spec = SlideSpec.model_validate({"layout": "bullets", "title": "What is entropy", "text": LEAD,
                                     "items": ["Entropy is the average surprise", "p_i is a probability"]})
    assert spec.problems(["bullets"]) == []
    html = render_slide(spec, Theme(), 201, 215)
    assert html.index(LEAD) < html.index("Entropy is the average surprise")


def test_an_accent_on_its_letter_is_no_overlap():
    from pipeline.checks import LayoutChecker
    from pipeline.checks.layout import check_layout

    spec = SlideSpec.model_validate({"layout": "bullets", "title": "Logistic Regression", "items": ["MARK"]})
    html = render_slide(spec, Theme(), 96, 215)
    hat = ('<math display="block" style="font-size:64px"><mrow><mover accent="true"><mrow><mi>y</mi></mrow>'
           '<mo>^</mo></mover><mo>=</mo><mi>b</mi></mrow></math>')
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        data, _, _ = browser.measure(html.replace("MARK", hat, 1), 14)
        assert check_layout(data, [])["status"] == "pass", data["overlaps"]
        # The same hat pulled onto the y outside an accent is still an overlap.
        piled = hat.replace("<mover accent=\"true\">", "<mrow>").replace("</mover>", "</mrow>").replace(
            "<mo>^</mo>", '<mo lspace="0" style="margin-left:-0.5em">^</mo>')
        data, _, _ = browser.measure(html.replace("MARK", piled, 1), 14)
        assert data["overlaps"]


# Row 320: pictures of text the upload had no time for (its 90 s ran out by slide 31) were read by the
# AI from the slide picture, and every line it wrote failed "No added text".
PROSE = ["We defined a cost function and this is what we would like to minimize.",
         "Two commonly applied mathematical approaches are used to find the minimum.",
         "The derivative of a smooth function is zero at its lowest point here."]


def _text_picture_deck(path):
    import pymupdf
    picture = pymupdf.open()
    page = picture.new_page(width=600, height=130)
    for row, line in enumerate(PROSE):
        page.insert_text((15, 32 + 38 * row), line, fontsize=16)
    png = page.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
    deck = pymupdf.open()
    slide = deck.new_page(width=720, height=405)
    slide.insert_text((40, 50), "Minimizing the Cost", fontsize=24)
    slide.insert_image(pymupdf.Rect(60, 100, 660, 230), stream=png)
    deck.save(path)


def _slide():
    from pipeline.schemas import Figure, SlideElement, SlideIR
    return SlideIR(number=1, title="Minimizing the Cost",
                   elements=[SlideElement(id="s1e1", kind="title", text="Minimizing the Cost")],
                   figures=[Figure(id="s1f1", file="figure_s1f1.png", width=1200, height=260,
                                   box=[60, 100, 660, 230])])


def test_pictures_left_by_the_upload_are_read_at_the_run(tmp_path):
    from pipeline import ocr
    pdf = tmp_path / "deck.pdf"
    _text_picture_deck(pdf)
    slide = _slide()
    budget = ocr.BUDGET_SECONDS
    ocr.BUDGET_SECONDS = -1                  # the upload has no time left
    try:
        notes = ocr.read_slides(pdf, [slide])
    finally:
        ocr.BUDGET_SECONDS = budget
    assert not slide.pictures_read and "first project" in notes[-1]
    assert ocr.read_left(pdf, [slide]) == [1]
    text = next(element for element in slide.elements if element.from_picture)
    assert text.figure == "s1f1" and "cost function" in text.text and slide.pictures_read == ocr.VERSION
    assert ocr.read_left(pdf, [slide]) == []           # read once


def test_a_drawn_figure_with_no_text_of_its_own_may_be_a_picture_of_text():
    from pipeline import ocr
    slide = _slide()
    slide.figures[0].drawn = True
    assert ocr.candidates(slide)                         # slides 25, 48, 197
    slide.figures[0].labels = ["Input", "Output"]
    assert not ocr.candidates(slide)                     # a diagram drawn with shapes and its own labels
    slide.figures[0].labels = []
    slide.picture_page = True
    assert not ocr.candidates(slide)                     # read whole by scanned.py


def test_the_text_of_a_shown_picture_may_be_written_out_but_need_not_be():
    from pipeline.checks.text_source import check_text
    html = ("<html><body><h1>Minimizing the Cost</h1><ul><li>" + PROSE[0] + "</li></ul>"
            "<img src='x.png'></body></html>")
    added, lost = check_text(html, ["Minimizing the Cost"], 0.8, [], allowed_texts=PROSE)
    assert added["status"] == "pass" and lost["status"] == "pass"
    added, _ = check_text(html, ["Minimizing the Cost"], 0.8, [])
    assert added["status"] == "fail"                     # before the fix


# Row 321: a deck's reading was kept for good, so a better reader never reached the decks read before
# it, unless someone reset them by hand (EECE 490 C2 after row 316).
def test_a_reading_by_an_older_reader_is_read_again_once(tmp_path, monkeypatch):
    from pipeline import ocr
    pdf = tmp_path / "deck.pdf"
    _text_picture_deck(pdf)
    slide = _slide()
    assert ocr.read_left(pdf, [slide]) == [1]
    assert slide.pictures_read == ocr.VERSION
    assert ocr.read_left(pdf, [slide]) == []                     # the same reader: kept
    monkeypatch.setattr(ocr, "VERSION", ocr.VERSION + 1)       # a better reader
    assert ocr.read_left(pdf, [slide]) == [1]
    assert sum(element.from_picture for element in slide.elements) == 1      # read again, not twice
    assert [element.id for element in slide.elements] == ["s1e1", "s1e2"]
    assert slide.pictures_read == ocr.VERSION


def test_decks_saved_with_true_are_version_one():
    from pipeline import ocr, scanned
    from pipeline.schemas import SlideIR
    slide = SlideIR.model_validate({"number": 3, "picture_page": True, "picture_read": True,
                                    "pictures_read": True})
    assert slide.picture_read == scanned.VERSION == 1 and slide.pictures_read == ocr.VERSION == 1
    assert SlideIR(number=4).pictures_read == 0


def test_lecture_pictures_have_no_frame():
    """Row 322: every picture of a lecture had a 1px frame, so a screenshot or a boxed diagram was framed
    twice, and charts and icons got a box they do not need. Pictures have no frame, as on slides."""
    import re
    from pipeline.lesson_render import CSS
    rule = re.search(r"\.fig img\{([^}]*)\}", CSS)[1]
    assert "border" not in rule
