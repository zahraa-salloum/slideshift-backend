"""CENG415 chapter 1 (run cef75f091cd2, 51 slides, Gemini 3.5 Flash Lite): 19 slides failed.

Row 164: diagrams drawn with PowerPoint shapes were never figures, so their labels ("router",
"toll booth") were left as slide text and the diagram itself was lost.
Row 165: a repair that kept every word but ran over the footer lost to a first reply with 24% of
the words, because failures were counted equally.
Row 166: slides whose drawn diagram was lost passed the figures check.
Row 167: the scanned slide failed "No added text" though there was no text to compare with.
"""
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
