"""Run e968b3975bea (EECE 503P C0 V2, slides mode, 83 slides).

Row 336: slides 64 and 65 had no page: both replies of slide 64 were cut off JSON, and both of slide 65
put figures on a title layout. Every slide now gets a page built by code from its own text.
"""
from collections import Counter

from pipeline import config, fallback, pipeline
from pipeline import knobs as knob_defs
from pipeline.llm import LLMResult
from pipeline.schemas import Deck, Paragraph, SlideElement, SlideIR, Theme

THEME = Theme(primary="#840132", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")


def _popularity() -> SlideIR:
    return SlideIR(number=64, title="AI Agents Popularity", elements=[
        SlideElement(id="s64e1", kind="title", text="AI Agents Popularity"),
        SlideElement(id="s64e2", kind="text", text="hype\nindustry", paragraphs=[
            Paragraph(text="This fascination with AI Agents is not only a hype, it is a paradigm shift.", bullet=True),
            Paragraph(text="Today, AI agents can be integrated in almost every industry.", bullet=True),
            Paragraph(text="Retail and banking first", level=1, bullet=True)])])


def _run(tmp_path, monkeypatch, slide: SlideIR, reply: str) -> dict:
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    (tmp_path / "runs" / "a1b2c3d4e5f7").mkdir(parents=True)
    knobs = knob_defs.validate({"output_mode": "template", "repair_loops": 0})
    run = {"id": "a1b2c3d4e5f7", "knobs": knobs, "slides": [slide.number], "results": [],
           "progress": {"done": 0, "total": 1, "message": ""}}
    deck = Deck(id="0f0e0d0c0b0b", name="C0", kind="pdf", slides=[slide])
    pipeline._process_slide(run, deck, {}, THEME, slide, 1, reply, LLMResult(text=reply), 1.0, None, {})
    return run["results"][0]


def test_a_slide_whose_replies_can_not_be_used_still_gets_a_page(tmp_path, monkeypatch):
    entry = _run(tmp_path, monkeypatch, _popularity(), '{"layout": "bullets", "title": "AI Agents Popul')
    assert entry["has_html"] and entry["spec"]["layout"] == "bullets"
    assert entry["spec"]["title"] == "AI Agents Popularity"
    assert entry["spec"]["items"][1]["sub"] == ["Retail and banking first"]
    page = (tmp_path / "runs" / "a1b2c3d4e5f7" / "s64_r1.html").read_text(encoding="utf-8")
    assert "every industry" in page
    checks = {check["name"]: check for check in entry["checks"]}
    assert checks["format"]["status"] == "warn" and "built by code" in checks["format"]["summary"]
    assert checks["added_text"]["status"] == "pass" and checks["lost_text"]["status"] == "pass"
    assert entry["attempts"][-1]["kind"] == "source_fallback"


def test_a_section_slide_gets_its_title_page():
    slide = SlideIR(number=65, title="Part 6: Applications of AI Agents", elements=[
        SlideElement(id="s65e1", kind="title", text="Part 6: Applications of AI Agents")])
    spec = fallback.source_spec(slide, ["title", "bullets"])
    assert spec.layout == "title" and spec.title == "Part 6: Applications of AI Agents"
    assert fallback.source_spec(slide, ["bullets"]) is None          # no layout the course allows can hold it


# Row 337: slide 75 is one illustration with the course footer over it; it was left out as a
# background and the slide had an empty page.
def _illustration(path) -> None:
    import cv2
    import numpy as np
    import pymupdf
    image = np.full((736, 1312, 3), (205, 220, 230), dtype=np.uint8)
    cv2.circle(image, (656, 368), 220, (180, 130, 60), 60)
    doc = pymupdf.open()
    for number in range(3):
        page = doc.new_page(width=720, height=405)
        page.insert_text((30, 392), "EECE 503P/798S: Agentic Systems", fontsize=8)
        if number == 1:
            page.insert_image(page.rect, stream=cv2.imencode(".png", image)[1].tobytes())
        else:
            page.insert_text((40, 60), f"Slide {number + 1}", fontsize=24)
    doc.save(path)


def test_a_slide_that_is_one_picture_keeps_it(tmp_path):
    import pymupdf

    from pipeline import figures
    _illustration(tmp_path / "deck.pdf")
    with pymupdf.open(tmp_path / "deck.pdf") as doc:
        assert figures.find_areas(doc)[1] == []                       # before: a background
        assert len(figures.find_areas(doc, {1})[1]) == 1              # a slide with no text of its own


def test_a_page_sized_picture_with_no_text_is_no_scan(tmp_path):
    import pymupdf

    from pipeline import figures, ocr
    from pipeline.schemas import Figure
    _illustration(tmp_path / "deck.pdf")
    slide = SlideIR(number=2, figures=[Figure(id="s2f1", file="f.png", width=1312, height=736,
                                              box=[0, 0, 720, 405], scan=True)])
    ocr._start_worker()
    with pymupdf.open(tmp_path / "deck.pdf") as doc:
        ocr._read_slide(slide, doc[1], ocr.candidates(slide))
    assert not slide.figures[0].scan and "scanned" not in figures.prompt_line(slide)


# Row 338: the funnel of slide 47 reaches over the dashed boxes under it; its crop showed their dashes
# and half words.
def test_what_crosses_the_edge_of_a_picture_is_not_in_its_crop(tmp_path):
    import cv2
    import numpy as np
    import pymupdf

    from pipeline import figures
    icon = np.full((512, 512, 3), 255, dtype=np.uint8)
    cv2.line(icon, (100, 50), (256, 450), (0, 0, 0), 30)
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=405)
    page.insert_text((40, 40), "Agents in Our Everyday Life", fontsize=20)
    page.insert_image(pymupdf.Rect(95, 168, 231, 304), stream=cv2.imencode(".png", icon)[1].tobytes())
    box = pymupdf.Rect(60, 290, 150, 330)                            # a dashed box crossing the bottom edge
    page.draw_rect(box, color=(0.5, 0, 0.2), dashes="[4] 0", width=1.5)
    page.insert_text((70, 300), "Represents someone", fontsize=9)
    doc.save(tmp_path / "deck.pdf")
    slides = [SlideIR(number=1, title="Agents in Our Everyday Life", elements=[
        SlideElement(id="s1e1", kind="title", text="Agents in Our Everyday Life"),
        SlideElement(id="s1e2", kind="text", text="Represents someone")])]
    figures.extract(tmp_path / "deck.pdf", slides, tmp_path)
    crop = cv2.imread(str(tmp_path / slides[0].figures[0].file))
    maroon = (crop[:, :, 2] > 90) & (crop[:, :, 0] < 90) & (crop[:, :, 1] < 60)
    assert not maroon.any()                                          # no dash of the box
    assert (crop < 60).all(axis=2).mean() > 0.02                     # the drawing is there


# Row 339: a slide with no title started at the very top of the page.
def test_a_slide_with_no_title_starts_below_the_top():
    from pipeline.render import render_slide
    from pipeline.schemas import SlideSpec
    html = render_slide(SlideSpec(layout="callout", text="The hottest new programming language is English"),
                        THEME, 21, 83)
    assert 'class="content untitled"' in html and ".content.untitled>:first-child{margin-top:40px}" in html
    titled = render_slide(SlideSpec(layout="callout", title="Quote", text="x"), THEME, 21, 83)
    assert "content untitled" not in titled


# Row 340: slide 38 is one sentence; the model gave it the figure layout with no figure, an empty page.
def test_a_figure_layout_with_no_figure_becomes_a_title_slide(tmp_path, monkeypatch):
    slide = SlideIR(number=38, title="But, this simulation is quite lossy!", elements=[
        SlideElement(id="s38e1", kind="title", text="But, this simulation is quite lossy!")])
    entry = _run(tmp_path, monkeypatch, slide, '{"layout": "figure", "title": "But, this simulation is quite lossy!", "figures": ["s38f1"]}')
    assert entry["spec"]["layout"] == "title" and entry["has_html"]
    format_check = next(check for check in entry["checks"] if check["name"] == "format")
    assert any("title slide by code" in finding["detail"] for finding in format_check["findings"])


# Row 341: diagrams of slides 22 and 24 were never cut out: the title's box and line, a rule between two
# parts, the box behind a paragraph and the "+ + +" signs chained the whole slide into one group that
# held the slide's text. Text laid out in boxes (slides 9, 44) stays text.
def _box(page, rect, word=""):
    import pymupdf
    page.draw_rect(pymupdf.Rect(rect), color=(0.5, 0, 0.2), width=1)
    if word:
        page.insert_text((rect[0] + 6, rect[1] + 18), word, fontsize=11)


def test_a_title_with_symbols_bigger_than_it_is_still_the_title():
    import pymupdf

    from pipeline import figures, ingest
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=405)
    page.insert_text((30, 45), "All Capabilities in One Place", fontsize=20)
    page.insert_text((150, 150), "+      +      +", fontsize=40)
    assert ingest._pdf_slide(page, 24).title == "All Capabilities in One Place"
    assert figures._is_label("+ + +", ["+ + +"], set())


def test_the_header_a_rule_and_a_framed_paragraph_do_not_join_a_diagram():
    import pymupdf

    from pipeline import figures, ingest
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=405)
    page.insert_text((30, 45), "LLMs Flip the Script", fontsize=20)
    page.draw_rect(pymupdf.Rect(24, 24, 560, 54), color=(1, 1, 1), width=0.5)      # the title's box
    page.draw_line((24, 58), (480, 58), color=(0.5, 0, 0.2), width=1.5)          # the line under it
    _box(page, (250, 62, 400, 80), "All Technologies")                          # a heading 4 pt under it
    for x in (40, 180, 320):                                                     # the diagram: boxes and arrows
        _box(page, (x, 100, x + 100, 160))
        page.draw_line((x + 100, 130), (x + 140, 130), color=(0, 0, 0), width=2)
    page.draw_line((100, 190), (620, 190), color=(0.6, 0.6, 0.6), width=1)       # a rule between two parts
    page.draw_rect(pymupdf.Rect(100, 330, 620, 380), color=(0.9, 0.9, 0.9), fill=(0.95, 0.95, 0.95))
    page.insert_text((110, 350), "Examples: electricity, cryptography, computing, flight, internet, GPS and more.",
                     fontsize=11)
    for x in (100, 300):                                                         # a second part under the rule
        _box(page, (x, 210, x + 120, 260))
        page.draw_line((x + 120, 235), (x + 180, 235), color=(0, 0, 0), width=2)
    slide = ingest._pdf_slide(page, 22)
    areas = [area for area, _, _ in figures.drawn_areas(page, Counter(), 1, slide.title, slide.elements)]
    assert areas and all(area.y0 > 58 and area.y1 < 330 for area in areas)
    assert not any(area.y0 < 190 < area.y1 for area in areas)                     # the rule split them


def test_text_laid_out_in_boxes_is_no_diagram():
    import pymupdf

    from pipeline import figures
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=405)
    page.insert_text((30, 45), "What Happens", fontsize=20)
    for index, word in enumerate(["Perceive", "Remember", "Plan", "Use tools", "Adapt"]):
        _box(page, (60 + 120 * index, 150, 160 + 120 * index, 190), word)
    assert figures.drawn_areas(page, Counter(), 1, "What Happens", []) == []


# Row 342: slide 36's LLM diagram (2.4 times wider than tall) beside the text, stacked with a tall
# picture, was 139 x 59 px.
def test_one_very_wide_figure_takes_the_figures_under_the_text():
    from pipeline.render import picture_place
    from pipeline.schemas import SlideSpec
    spec = SlideSpec(layout="callout", title="LLMs Are Simulations of Humans", text="People spirits",
                     items=[{"text": "1. Trained on Human Data"}, {"text": "2. Learned Patterns, Knowledge & Behavior"},
                            {"text": "3. Generates Human-like Outputs"}], figures=["s36f1", "s36f2"])
    figures = {"s36f1": {"width": 1310, "height": 550}, "s36f2": {"width": 230, "height": 660}}
    assert picture_place(spec, figures, 36) == "below"
    figures["s36f1"] = {"width": 700, "height": 550}
    assert picture_place(spec, figures, 36) != "below"


# Row 343: slide 63's photos have PowerPoint reflections, black pictures under a see-through mask,
# which were cut out as two more figures showing the words over them.
def test_a_picture_its_mask_hides_is_no_figure_but_a_one_colour_icon_is():
    import numpy as np
    import pymupdf

    from pipeline import figures

    import cv2

    def masked(icon: bool) -> bytes:
        image = np.zeros((150, 200, 4), np.uint8)              # black...
        image[..., 3] = 5                                     # ...under a see-through mask: a reflection
        if icon:                                              # an icon: its shape in the mask
            image[..., :3] = 30          # PyMuPDF places identical pictures alike, so not quite black
            image[..., 3] = 0
            image[40:110, 60:140, 3] = 255
        return cv2.imencode(".png", image)[1].tobytes()

    doc = pymupdf.open()
    page = doc.new_page(width=720, height=405)
    page.insert_text((30, 45), "Why Are AI Agents Suddenly Everywhere?", fontsize=20)
    page.insert_image(pymupdf.Rect(100, 200, 300, 350), stream=masked(False))         # a reflection
    page.insert_image(pymupdf.Rect(400, 200, 600, 350), stream=masked(True))          # a black icon
    areas = [rect for rect, _ in figures.find_areas(doc)[0]]
    assert len(areas) == 1 and areas[0].x0 >= 399
