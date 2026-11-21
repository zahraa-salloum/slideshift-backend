"""CENG415 chapter 1 (run cef75f091cd2, 51 slides, Gemini 3.5 Flash Lite): 19 slides failed.

Row 164: diagrams drawn with PowerPoint shapes were never figures, so their labels ("router",
"toll booth") were left as slide text and the diagram itself was lost.
Row 165: a repair that kept every word but ran over the footer lost to a first reply with 24% of
the words, because failures were counted equally.
Row 166: slides whose drawn diagram was lost passed the figures check.
Row 167: the scanned slide failed "No added text" though there was no text to compare with.
"""
import re

import pymupdf

from pipeline import figures, pipeline
from pipeline.checks.text_source import check_text
from pipeline.schemas import Paragraph, SlideElement, SlideIR


def _element(number: int, index: int, *texts: str, bullet: bool = False, kind: str = "text") -> SlideElement:
    return SlideElement(id=f"s{number}e{index}", kind=kind, text="\n".join(texts),
                        paragraphs=[Paragraph(text=text, bullet=bullet) for text in texts])


def _diagram_slide(path) -> SlideIR:
    """A slide like CENG415 ch1 slide 37: bullets on the left, a diagram of boxes, lines and
    labels on the right. One bullet uses the word "router" too."""
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=540)
    page.insert_text((60, 60), "Network core", fontsize=32)
    page.insert_text((40, 120), "• a router forwards packets", fontsize=16)
    page.insert_text((40, 420), "• links carry bits", fontsize=16)
    for x, y in ((420, 150), (580, 150), (500, 300)):
        page.draw_rect(pymupdf.Rect(x, y, x + 90, y + 50), color=(0, 0, 0), fill=(0.2, 0.6, 0.9))
    page.draw_line(pymupdf.Point(510, 175), pymupdf.Point(580, 175))
    page.draw_line(pymupdf.Point(465, 200), pymupdf.Point(545, 300))
    page.draw_line(pymupdf.Point(625, 200), pymupdf.Point(545, 300))
    page.insert_text((432, 180), "router", fontsize=14)
    page.insert_text((592, 180), "server", fontsize=14)
    page.insert_text((508, 330), "Tier 1 ISP", fontsize=14)
    page.insert_text((520, 165), "100 km", fontsize=11)
    doc.save(path)
    return SlideIR(number=1, title="Network core", elements=[
        _element(1, 1, "Network core", kind="title"),
        _element(1, 2, "a router forwards packets", "links carry bits", bullet=True),
        _element(1, 3, "router"), _element(1, 4, "server"), _element(1, 5, "Tier 1 ISP"), _element(1, 6, "100 km"),
    ])


# ---------------------------------------------------------------- row 164
def test_a_diagram_drawn_with_shapes_becomes_a_figure_with_its_labels(tmp_path):
    slide = _diagram_slide(tmp_path / "deck.pdf")
    figures.extract(tmp_path / "deck.pdf", [slide], tmp_path)
    assert len(slide.figures) == 1
    figure = slide.figures[0]
    assert figure.drawn and (tmp_path / figure.file).exists()
    assert figure.box[0] > 400                                          # the diagram, not the bullets
    assert sorted(figure.labels) == ["100 km", "Tier 1 ISP", "router", "server"]
    # The labels are part of the picture now, so they are no longer slide text the model must write,
    # and the bullet that also says "router" stays.
    assert slide.source_texts(False) == ["Network core", "a router forwards packets", "links carry bits"]
    assert slide.loose_shapes == 0


def test_a_label_is_used_once_and_pdf_subscripts_still_match():
    """Slide 46: "ticket" beside the diagram is slide text, though the diagram has "ticket (purchase)".
    Slide 43: the PDF writes the label "Rs bits/sec" as "R s bits/sec". A one letter label "A"
    is not found inside another word."""
    slide = SlideIR(number=46, elements=[
        _element(46, 1, "ticket (purchase)"), _element(46, 2, "ticket"),
        _element(46, 3, "Rs bits/sec"), _element(46, 4, "A")])
    taken = figures.take_labels(slide, ["ticket (purchase)", "R s  bits/sec", "packet arriving"])
    assert sorted(taken) == ["Rs bits/sec", "ticket (purchase)"]
    assert slide.source_texts(False) == ["ticket", "A"]
    assert [element.id for element in slide.elements] == ["s46e1", "s46e2"]


def test_a_text_box_moves_into_the_diagram_whole_or_not_at_all():
    """Slide 29: "Tier-1 ISPs &" is the first line of a caption whose other line is not in the diagram."""
    slide = SlideIR(number=29, elements=[
        _element(29, 1, "Tier-1 ISPs &", "Content Distributors, interconnect (peer) privately")])
    assert figures.take_labels(slide, ["Tier-1 ISPs &"]) == []
    assert len(slide.source_texts(False)) == 2


def test_text_mixed_into_the_shapes_is_not_cut_out(tmp_path):
    """Slides 26 and 48: shapes drawn around bullets. Cutting them out would take the text along."""
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=540)
    for y in (120, 200, 280):
        page.draw_rect(pymupdf.Rect(60, y, 660, y + 60), color=(0, 0, 0))
        page.draw_line(pymupdf.Point(360, y + 60), pymupdf.Point(360, y + 80))
        page.insert_text((80, y + 35), "• a long bullet of slide text inside a drawn box", fontsize=16)
    doc.save(tmp_path / "mixed.pdf")
    slide = SlideIR(number=1, elements=[_element(1, 1, *["a long bullet of slide text inside a drawn box"] * 3,
                                                 bullet=True)])
    figures.extract(tmp_path / "mixed.pdf", [slide], tmp_path)
    assert slide.figures == []
    assert len(slide.source_texts(False)) == 3


# ---------------------------------------------------------------- second run, 017fa3b1d5b2
def test_two_diagrams_on_a_slide_share_out_whole_text_boxes():
    """Row 168, slide 46: the right diagram used up the "airplane routing" line of the left one's
    box, and that whole box stayed slide text beside the picture."""
    slide = SlideIR(number=46, elements=[
        _element(46, 1, "ticket (purchase)", "airplane routing"),
        _element(46, 2, "airplane routing"), _element(46, 3, "airplane routing")])
    right, left = figures.take_all_labels(slide, [["airplane routing", "airplane routing"],
                                                  ["ticket (purchase)", "airplane routing"]])
    assert left == ["ticket (purchase)", "airplane routing"]
    assert right == ["airplane routing", "airplane routing"]
    assert slide.elements == []


def test_a_label_matched_exactly_is_used_before_part_of_a_longer_one():
    """Slide 30: the "ISP" line of a "Tier 2 / ISP" box took the "ISP" out of a "Tier 1 ISP" label."""
    slide = SlideIR(number=30, elements=[_element(30, 1, "Tier 2", "ISP"), _element(30, 2, "Tier 1 ISP")])
    assert sorted(figures.take_labels(slide, ["Tier 1 ISP", "Tier 2", "ISP"])) == ["ISP", "Tier 1 ISP", "Tier 2"]
    assert slide.elements == []


def test_a_link_in_a_diagram_is_a_short_label():
    """Row 169, slide 11: "Get http://www.awl.com/kurose-ross" counted as 7 words, so it was not a label,
    and the bottom of the diagram ("<file>") was cut off."""
    text = "Get http://www.awl.com/kurose-ross"
    assert figures._is_label(text, [text], set())
    assert not figures._is_label(" machines rather than humans", [" machines rather than humans"], set())


def test_a_drawn_diagram_is_saved_at_its_own_size(tmp_path):
    """Row 170, slide 10: every drawn crop was saved 1200 px wide, so a small legend was shown as big
    as the main diagram and pushed it off the slide."""
    slide = _diagram_slide(tmp_path / "deck.pdf")
    figures.extract(tmp_path / "deck.pdf", [slide], tmp_path)
    figure = slide.figures[0]
    width_pt = figure.box[2] - figure.box[0]
    assert abs(figure.width - width_pt * figures.DRAWN_PX_PER_PT) <= 2


def test_a_drawn_diagram_is_kept_as_drawn_without_a_model_call(tmp_path):
    """Row 171, slide 43: drawn again, a sharp drawn diagram became empty boxes labelled "R_s"."""
    from pipeline import diagrams
    from pipeline.schemas import Figure

    (tmp_path / "s43f1.png").write_bytes(b"png")
    slide = SlideIR(number=43, figures=[Figure(id="s43f1", file="s43f1.png", width=10, height=10, drawn=True)])

    def call(*args):
        raise AssertionError("a drawn diagram must not be sent to the model")

    records = diagrams.rebuild([slide], {"s43f1": {"src": "x"}}, {"id": "gemini", "type": "openai"}, "m",
                               {"diagram_kinds": ["flow"]}, tmp_path, call)
    assert [(r["figure"], r["status"], r["kind"]) for r in records] == [("s43f1", "kept", "keep")]
    assert "picture" not in records[0]                     # so it is never replaced by an AI picture


def test_text_running_into_the_footer_makes_auto_fit_shrink_it():
    """Row 172, slides 21 and 26: the last lines covered the course footer, which the layout check
    reports as an overlap, and auto fit only shrank text for overflow."""
    from pipeline.checks import has_overflow
    footer = {"findings": [{"kind": "overlap",
                            "detail": 'li "802.11a 54 Mbps"  overlaps  div.foot-course "CENG415 · Chapter 1"'}]}
    number = {"findings": [{"kind": "overlap", "detail": 'li.plain "?"  overlaps  div.pageno "21 / 51"'}]}
    inside = {"findings": [{"kind": "overlap", "detail": 'li "a"  overlaps  figure.fig'}]}
    assert has_overflow(footer) and has_overflow(number)
    assert not has_overflow(inside)


# ---------------------------------------------------------------- third run, a90036b6489b
def test_a_line_under_two_columns_is_shown():
    """Row 174, slides 35 and 36: two_column had no place for "dnodal = dproc + dqueue + dtrans + dprop",
    so the model dropped it in every run (and a reply that kept it was refused as a hidden field)."""
    from pipeline.render import render_slide
    from pipeline.schemas import SlideSpec, Theme

    spec = SlideSpec.model_validate({"layout": "two_column", "title": "Four sources of packet delay",
                                     "left": {"heading": "dproc", "items": ["check bit errors"]},
                                     "right": {"heading": "dqueue", "items": ["time waiting"]},
                                     "text": "dnodal = dproc + dqueue + dtrans + dprop"})
    assert spec.problems(["two_column"]) == []
    html = render_slide(spec, Theme(), 35, 51)
    assert '<p class="caption under">dnodal = dproc + dqueue + dtrans + dprop</p>' in html


def test_figures_beside_the_text_share_the_column_by_size():
    """Row 175, slide 10: each figure beside the text was capped at 232 px, so a legend, a second legend
    and the network diagram ran off the slide, and the diagram was as small as the legends."""
    from pipeline import render

    figures = {"s10f1": {"width": 267, "height": 362}, "s10f2": {"width": 262, "height": 187},
               "s10f3": {"width": 652, "height": 882}}
    style = render._side_heights(["s10f1", "s10f2", "s10f3"], figures)
    heights = {fid: int(h) for fid, h in re.findall(r'data-figure="(s10f\d)"\] img\{max-height:(\d+)px', style)}
    assert sum(heights.values()) + 2 * render.SIDE_GAP <= render.SIDE_ROOM
    assert heights["s10f3"] > heights["s10f1"] > heights["s10f2"]
    assert render._side_heights(["s10f1"], figures) == ""                  # one figure keeps the usual size


def test_a_plain_heading_over_three_levels_keeps_them():
    """Row 176, slide 30: a plain line, bullets under it and sub-bullets under those. Folded to two
    levels, the bullets became sub-points and a reply that kept the three levels failed."""
    from pipeline.schemas import outline_of

    def element(*rows):
        return {"kind": "text", "paragraphs": [{"text": t, "level": lv, "bullet": b} for t, lv, b in rows]}

    three = element(("tier-2 ISPs", 0, False), ("connect to tier-1", 1, True), ("many customers", 2, True),
                    ("tier 2 pays", 2, True), ("peer directly", 1, True))
    assert [row["sub"] for row in outline_of([three])] == [False, False, True, True, False]
    two = element(("Design flow:", 0, False), ("(1) Design entry", 1, False), ("(2) Synthesis", 1, False))
    assert [row["sub"] for row in outline_of([two])] == [False, True, True]     # unchanged


def test_the_scanned_page_itself_is_an_optional_figure(tmp_path):
    """Row 177, slide 23: a slide with no text is read by the AI from its picture. The picture of the
    whole page is a figure too, and showing it repeated the text; the figures check required it."""
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=540)
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 640, 420), False)
    pixmap.set_rect(pixmap.irect, (240, 240, 240))
    pixmap.set_rect(pymupdf.IRect(40, 40, 300, 200), (20, 60, 160))
    page.insert_image(pymupdf.Rect(40, 100, 680, 520), stream=pixmap.tobytes("png"))
    doc.save(tmp_path / "scan.pdf")
    slide = SlideIR(number=23, elements=[])
    figures.extract(tmp_path / "scan.pdf", [slide], tmp_path)
    assert [figure.scan for figure in slide.figures] == [True]
    assert "s23f1 is the scanned slide itself" in figures.prompt_line(slide)
    check = figures.check_figures([], [slide], html="<p>the text the AI read</p>")
    assert check["status"] == "pass"


# ---------------------------------------------------------------- fourth run, 4e1806fd72b6
def test_superscripts_keep_their_meaning(tmp_path):
    """Row 178, slides 20 and 36: "K = 10³" was read as "K = 103" and "2x10⁸" as "2x108"."""
    from pptx import Presentation

    from pipeline import ingest

    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    frame = slide.shapes.add_textbox(0, 0, 4000000, 2000000).text_frame

    def write(paragraph, *pieces):
        for text, baseline in pieces:
            run = paragraph.add_run()
            run.text = text
            if baseline:
                run._r.get_or_add_rPr().set("baseline", baseline)

    write(frame.paragraphs[0], ("K = 10", None), ("3", "30000"), (" = 1000", None))
    write(frame.add_paragraph(), ("H", None), ("2", "-25000"), ("O and R", None), ("s", "-25000"))
    write(frame.add_paragraph(), ("the 5", None), ("th", "30000"), (" run", None))
    deck.save(tmp_path / "deck.pptx")
    slides, _ = ingest._pptx_slides(tmp_path / "deck.pptx")
    assert slides[0].source_texts(False)[-3:] == ["K = 10³ = 1000", "H₂O and Rs", "the 5th run"]
    from pipeline.checks.text_source import tokens
    assert tokens("10³") == tokens("103")                  # the checks still match either way of writing


def test_a_diagram_that_fills_the_slide_is_cut_without_its_title(tmp_path):
    """Row 179, slide 48: the whole slide is one diagram. Refused for its size, its 57 labels were
    written as a list."""
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=540)
    page.insert_text((60, 50), "Encapsulation", fontsize=30)
    for x in range(40, 680, 80):
        for y in range(80, 520, 70):
            page.draw_rect(pymupdf.Rect(x, y, x + 70, y + 60), color=(0, 0, 0))
    for x, y, text in ((50, 105, "source"), (290, 245, "router"), (530, 455, "destination")):
        page.insert_text((x, y), text, fontsize=10)
    doc.save(tmp_path / "full.pdf")
    slide = SlideIR(number=48, title="Encapsulation", elements=[
        _element(48, 1, "Encapsulation", kind="title"), _element(48, 2, "source"),
        _element(48, 3, "router"), _element(48, 4, "destination")])
    figures.extract(tmp_path / "full.pdf", [slide], tmp_path)
    assert len(slide.figures) == 1 and slide.figures[0].drawn
    assert slide.figures[0].box[1] > 50                                # starts under the title
    assert slide.source_texts(False) == ["Encapsulation"]


def test_text_beside_a_diagram_is_cleared_from_its_crop(tmp_path):
    """Row 180, slides 15 and 34: the end of a bullet ("rn):", "kets queue, wait for turn") and the page
    number showed inside the cropped diagram."""
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=540)
    for x, y in ((380, 150), (540, 150), (460, 300), (540, 440)):
        page.draw_rect(pymupdf.Rect(x, y, x + 90, y + 50), color=(0, 0, 0), fill=(0.2, 0.6, 0.9))
    page.draw_line(pymupdf.Point(470, 175), pymupdf.Point(540, 175))
    page.draw_line(pymupdf.Point(425, 200), pymupdf.Point(505, 300))
    page.draw_line(pymupdf.Point(505, 350), pymupdf.Point(585, 440))
    page.insert_text((392, 180), "router", fontsize=14)
    page.insert_text((150, 270), "• a long bullet running into the diagram", fontsize=16)
    page.insert_text((600, 485), "7", fontsize=12)                        # the page number, in the corner
    doc.save(tmp_path / "stray.pdf")
    with pymupdf.open(tmp_path / "stray.pdf") as made:
        areas = figures.drawn_areas(made[0], figures.repeated_drawings(made), 1, "",
                                    [_element(1, 1, "router")])
    (area, labels, strays), = areas
    assert labels == ["router"]
    assert len(strays) == 2                                             # the bullet line and the page number
    assert strays[0].x0 < area.x0 and strays[1].y0 > 470                # not the label
    slide = SlideIR(number=1, elements=[_element(1, 1, "router"),
                                        _element(1, 2, "a long bullet running into the diagram", bullet=True)])
    figures.extract(tmp_path / "stray.pdf", [slide], tmp_path)
    with pymupdf.open(tmp_path / "stray.pdf") as original:
        assert "bullet" in original[0].get_text()                       # the file itself is unchanged


def test_text_under_pictures_and_filled_shapes_is_hidden():
    """Row 181, slide 21: a text box under three cloud shapes (none covers it alone) never shows."""
    from pipeline.ingest import _under_pictures

    stack = [("s21e4", (414, 179, 696, 342)), ("cover", (384, 132, 551, 285)),
             ("cover", (546, 146, 707, 307)), ("cover", (411, 272, 677, 486))]
    assert _under_pictures(stack) == {"s21e4"}
    beneath = [("cover", (384, 132, 707, 486)), ("s21e4", (414, 179, 696, 342))]     # the text is on top
    assert _under_pictures(beneath) == set()
    partly = [("s21e4", (414, 179, 696, 342)), ("cover", (384, 132, 551, 285))]
    assert _under_pictures(partly) == set()


def test_the_cover_pictures_are_optional(tmp_path):
    """Row 182, slide 1: the logo and the title drawn as pictures had to be shown, so the cover became a
    figure slide with cut pieces of the title."""
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=540)
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 200), False)
    pixmap.set_rect(pixmap.irect, (30, 120, 60))
    page.insert_image(pymupdf.Rect(60, 100, 260, 300), stream=pixmap.tobytes("png"))
    page.insert_text((300, 200), "CENG415 Communication Networks", fontsize=24)
    doc.save(tmp_path / "cover.pdf")
    slide = SlideIR(number=1, title="CENG415 Communication Networks",
                    elements=[_element(1, 1, "CENG415 Communication Networks", kind="title")])
    figures.extract(tmp_path / "cover.pdf", [slide], tmp_path)
    assert [figure.cover for figure in slide.figures] == [True]
    assert figures.prompt_line(slide) == ""                  # not offered to the model at all (row 184)
    assert figures.check_figures([], [slide], html="<h1>CENG415 Communication Networks</h1>")["status"] == "pass"


# ---------------------------------------------------------------- sixth run, 35d9a0e6c075
def test_a_short_plain_line_is_paired_with_its_own_item():
    """Row 183, slides 17 and 29: the plain label "frequency" was paired with the sub-bullet "frequency
    division (...)", which holds the same word, and reported as shown with a bullet."""
    from pipeline.checks.structure import check_structure

    html = ('<ul><li>dividing link bandwidth into pieces<ul class="sub">'
            '<li>frequency division (telephone frequency band is 4kHz)</li><li>time division</li></ul></li>'
            '<li class="plain">frequency</li><li class="plain">time</li></ul>')
    outline = [{"text": "dividing link bandwidth into pieces", "sub": False, "bullet": True},
               {"text": "frequency division (telephone frequency band is 4kHz)", "sub": True, "bullet": True},
               {"text": "time division", "sub": True, "bullet": True},
               {"text": "frequency", "sub": False, "bullet": False},
               {"text": "time", "sub": False, "bullet": False}]
    assert check_structure(html, outline)["status"] == "pass"
    shown = html.replace('<li class="plain">frequency</li>', "<li>frequency</li>")
    assert [f["kind"] for f in check_structure(shown, outline)["findings"]] == ["extra_bullet"]


def test_the_cover_pictures_are_not_offered_to_the_model():
    """Row 184, slide 1: offered as optional, the cut title pictures were still put in a figure layout."""
    from pipeline.schemas import Figure

    cover = SlideIR(number=1, figures=[Figure(id="s1f1", file="a.png", width=10, height=10, cover=True)])
    assert figures.prompt_line(cover) == ""
    slide = SlideIR(number=2, figures=[Figure(id="s2f1", file="a.png", width=10, height=10)])
    assert figures.prompt_line(slide) == "[figures] s2f1"


def test_symbol_font_characters_become_unicode(tmp_path):
    """Row 185, slide 21: a Wingdings arrow was a private use character, shown as a box, and the model
    left out "Node receives complete packet before forwarding -> next slide" in four runs."""
    from pptx import Presentation

    from pipeline.ingest import _pptx_slides, symbol_text

    assert symbol_text("", None, "Wingdings") == "➔"
    assert symbol_text(" next slide", None, "Wingdings") == " next slide"      # letters keep their font
    assert symbol_text("a ³ 1", "Symbol") == "α ≥ 1"                       # in Symbol, letters are Greek
    assert symbol_text("a  b", None) == "a  b"                            # an unknown one is left out

    deck = Presentation()
    paragraph = deck.slides.add_slide(deck.slide_layouts[5]).shapes.add_textbox(0, 0, 4000000, 900000) \
        .text_frame.paragraphs[0]
    for text in ("before forwarding ", "", " next slide"):
        run = paragraph.add_run()
        run.text = text
        sym = run._r.get_or_add_rPr().makeelement(
            "{http://schemas.openxmlformats.org/drawingml/2006/main}sym", {"typeface": "Wingdings"})
        run._r.get_or_add_rPr().append(sym)
    deck.save(tmp_path / "deck.pptx")
    slides, _ = _pptx_slides(tmp_path / "deck.pptx")
    assert slides[0].source_texts(False)[-1] == "before forwarding ➔ next slide"


# ---------------------------------------------------------------- row 166
def test_a_diagram_that_could_not_be_cut_out_is_a_warning_not_a_pass():
    lost = SlideIR(number=17, elements=[_element(17, 1, "FDM", "TDM")], loose_shapes=80)
    check = figures.check_figures([], [lost], html="<p>FDM</p>")
    assert check["status"] == "warn"
    assert check["findings"][0]["kind"] == "diagram_not_cut"
    assert figures.check_figures([], [SlideIR(number=1, loose_shapes=3)], html="") is None
    table = SlideIR(number=2, loose_shapes=40, elements=[SlideElement(id="t", kind="table", text="a | b")])
    assert figures.check_figures([], [table], html="") is None                   # a table drawn with lines
    assert figures.check_figures([], [SlideIR(number=3)], html="") is None       # an old deck: not counted


# ---------------------------------------------------------------- row 165
def _checks(**statuses: str) -> list[dict]:
    return [{"name": name, "status": status} for name, status in statuses.items()]


def test_a_repair_that_brings_back_the_words_is_kept_over_a_layout_problem():
    first = _checks(format="pass", lost_text="fail", structure="fail", layout="pass")     # 24% of the words
    repair = _checks(format="pass", lost_text="pass", structure="fail", layout="fail")    # every word, runs over the footer
    assert not pipeline.worse(repair, first)
    assert pipeline.worse(first, repair)
    # Slides 34 and 42: one failure each, lost text against a bullet problem.
    assert not pipeline.worse(_checks(format="pass", lost_text="pass", structure="fail"),
                              _checks(format="pass", lost_text="fail", structure="pass"))
    # A dropped figure is lost content too, so trading lost words for it is still not kept.
    assert pipeline.worse(_checks(format="pass", lost_text="pass", figures="fail"),
                          _checks(format="pass", lost_text="fail", figures="pass"))


# ---------------------------------------------------------------- row 167
def test_a_slide_with_no_text_is_checked_by_eye_not_failed():
    html = "<h1>Quantitative Comparison of Packet Switching</h1><p>200 Mbps link shared by N users</p>"
    added, lost = check_text(html, [], 0.85, [])
    assert added["status"] == "warn" and added["findings"][0]["kind"] == "read_from_picture"
    assert lost["status"] == "skipped"
    assert pipeline.fail_count([added, lost]) == 0                  # so no repair is asked for


def test_a_header_band_on_every_page_is_not_a_figure(tmp_path):
    """Row 267, EECE 490 C3: a frame around the title, the line under it and the logo, on every slide
    at boxes that are not whole points, were cut out as a drawn figure. A real diagram still is one."""
    logo = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 30), False)
    logo.set_rect(logo.irect, (200, 30, 30))
    doc = pymupdf.open()
    for number in range(4):
        page = doc.new_page(width=720, height=405)
        page.draw_rect(pymupdf.Rect(24.5, 11.8, 695.5, 56.9), color=(0.2, 0.2, 0.5))
        page.draw_line(pymupdf.Point(30.7, 56.5), pymupdf.Point(468.7, 56.5))
        page.draw_rect(pymupdf.Rect(574.5, 11.8, 710.3, 56.9), color=(0.5, 0.2, 0.2))
        page.insert_image(pymupdf.Rect(600.5, 15.5, 660.5, 52.5), pixmap=logo)
        page.insert_text((40, 45), f"Exploring data {number}", fontsize=22)
        page.insert_text((40, 120), "• a bullet of the slide", fontsize=16)
        if number == 2:
            for x, y in ((420, 150), (580, 150), (500, 300)):
                page.draw_rect(pymupdf.Rect(x, y, x + 90, y + 50), color=(0, 0, 0), fill=(0.2, 0.6, 0.9))
            page.draw_line(pymupdf.Point(465, 200), pymupdf.Point(545, 300))
            page.draw_line(pymupdf.Point(625, 200), pymupdf.Point(545, 300))
    doc.save(tmp_path / "band.pdf")
    with pymupdf.open(tmp_path / "band.pdf") as made:
        repeated = figures.repeated_drawings(made)
        found = [figures.drawn_areas(page, repeated, made.page_count, f"Exploring data {i}",
                                     [_element(i, 1, "a bullet of the slide", bullet=True)])
                 for i, page in enumerate(made)]
    assert [len(areas) for areas in found] == [0, 0, 1, 0]
    assert found[2][0][0].y0 > 100                                      # the diagram, not the header
