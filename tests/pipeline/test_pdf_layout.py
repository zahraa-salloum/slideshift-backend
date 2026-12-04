"""PDF to Slides: words and pictures sharing a slide (Razan's document, run ff28de1a4a70, 4 December 2026)."""
from __future__ import annotations

from pipeline import pdf_layout
from pipeline.pipeline import _suppress_duplicate_figures
from pipeline.render import render_slide
from pipeline.schemas import Figure, Item, SlideIR, SlideSpec, Theme

THEME = Theme(primary="#840132", accent="#D3D3D3", text="#222222", background="#FFFFFF")


def _slide(*figures: Figure) -> SlideIR:
    return SlideIR(number=4, title="OCR Checks and Lecturer Review", figures=list(figures))


def test_a_figure_caption_is_not_a_point_beside_its_figure():
    # Slide 12 showed "Figure 6. How December runs ended ..." as a bullet beside the chart it names.
    spec = SlideSpec(layout="bullets", title="Results", figures=["s5f1"], items=[
        Item(text="Figure 6. How December runs ended. PDF to Slides: 37 runs."),
        Item(text="Most chapters wait for the lecturer on purpose."),
    ])
    kept = pdf_layout.drop_captions(spec)
    assert [item.text for item in kept.items] == ["Most chapters wait for the lecturer on purpose."]
    # With no figure on the slide the line is the slide's own text and stays.
    assert pdf_layout.drop_captions(spec.model_copy(update={"figures": []})).items == spec.items


def test_a_picture_that_names_the_points_carries_the_slide_with_a_short_note():
    # Slide 4: the picture shows OCR Check, Academic Review, Lecturer Review, and the same three
    # steps were written out again beside it.
    picture = Figure(id="s4p1", file="figure_s4p1.png", width=900, height=400, drawn=True,
                     vision_kind="illustration",
                     picture_words=["academic", "check", "lecturer", "ocr", "review"])
    spec = SlideSpec(layout="steps", title="OCR Checks and Lecturer Review", figures=["s4p1"],
                     text="Verification and quality control stages before publication:", items=[
                         Item(text="OCR Verification: Generated pictures are read by OCR."),
                         Item(text="Academic Review: An academic review marks every claim."),
                         Item(text="Lecturer Final Sign-Off: The lecturer reviews in the editor."),
                     ])
    shown = pdf_layout.picture_tells(spec, _slide(picture))
    assert shown.layout == "figure" and shown.picture_note
    assert shown.figures == ["s4p1"] and not shown.items
    assert shown.text == "Verification and quality control stages before publication:"


def test_a_picture_that_does_not_name_the_points_keeps_them():
    picture = Figure(id="s4p1", file="figure_s4p1.png", width=900, height=400, drawn=True,
                     picture_words=["network", "weights"])
    spec = SlideSpec(layout="bullets", title="T", figures=["s4p1"], items=[
        Item(text="OCR Verification: read by OCR."), Item(text="Academic Review: marks every claim."),
    ])
    assert pdf_layout.picture_tells(spec, _slide(picture)) == spec


def test_a_crop_of_the_table_is_not_shown_under_the_rebuilt_table():
    # Slides 6 and 13: the page's table crop stayed under the same table rebuilt, because the
    # source drawings are kept in PDF to Slides.
    crop = Figure(id="s2f3", file="figure_s2f3.png", width=600, height=200, drawn=True, labels=[
        "Status", "Items", "Supported by the source 418", "Figure checked 85", "Outdated 3"])
    spec = SlideSpec(layout="table", title="Status Items", figures=["s2f3"], headers=["Status", "Items"],
                     rows=[["Supported by the source", "418"], ["Figure checked", "85"], ["Outdated", "3"]])
    assert _suppress_duplicate_figures(spec, _slide(crop), preserve_source_drawings=True) == {"s2f3"}
    assert spec.figures == []


def test_a_diagram_with_other_words_stays_beside_the_table():
    diagram = Figure(id="s2f4", file="figure_s2f4.png", width=600, height=300, drawn=True,
                     labels=["encoder", "decoder", "attention"])
    spec = SlideSpec(layout="table", title="T", figures=["s2f4"], headers=["Status", "Items"],
                     rows=[["Supported by the source", "418"]])
    assert _suppress_duplicate_figures(spec, _slide(diagram), preserve_source_drawings=True) == set()


def test_titles_labels_and_text_each_have_their_font_and_point_names_are_bold():
    spec = SlideSpec(layout="bullets", title="How the video works",
                     items=[Item(text="Source Review: reads each chapter."), Item(text="A plain point.")])
    page = render_slide(spec, THEME, 2, 9, font_name="Inter", roles=True)
    assert '"Merriweather"' in page and '"IBM Plex Sans"' in page
    assert '<b class="term">Source Review:</b> reads each chapter.' in page
    plain = render_slide(spec, THEME, 2, 9, font_name="Inter")
    assert '"Merriweather"' not in plain and 'class="term"' not in plain


def test_the_picture_note_is_a_dotted_box_under_the_picture():
    spec = SlideSpec(layout="figure", title="T", text="Stages before publication.", figures=["s4p1"],
                     picture_note=True)
    figures = {"s4p1": {"src": "data:image/png;base64,", "alt": "stages", "width": 900, "height": 400}}
    page = render_slide(spec, THEME, 4, 9, figures=figures, roles=True)
    assert 'class="caption picture-note"' in page and "dotted" in page
    assert page.index('class="figs"') < page.index('class="caption picture-note"')


def test_a_caption_as_title_keeps_only_its_words():
    spec = SlideSpec(layout="bullets", title="Figure 6. How December Runs Ended", items=[Item(text="a")])
    assert pdf_layout.drop_captions(spec).title == "How December Runs Ended"


def test_three_of_five_points_named_in_the_picture_is_enough():
    # Run f3cf561fe836 slide 3: the picture shows OCR Check, Academic Review and Lecturer Editor, and the
    # five steps stayed beside it.
    picture = Figure(id="s3p1", file="figure_s3p1.png", width=900, height=300, drawn=True,
                     picture_words=["academic", "check", "editor", "lecturer", "ocr", "review", "templates"])
    spec = SlideSpec(layout="steps", title="Pipeline", figures=["s3p1"], items=[
        Item(text="Teaching Sequence: the model plans each slide."), Item(text="Programmatic Build: code builds it."),
        Item(text="OCR Quality Check: pictures are read."), Item(text="Academic Review: claims are marked."),
        Item(text="Lecturer Review: the lecturer downloads it."),
    ])
    assert pdf_layout.picture_tells(spec, _slide(picture)).layout == "figure"


def test_a_crop_whose_words_are_the_points_is_left_off():
    # Slide 14: the cost table under the same costs written as points.
    crop = Figure(id="s6f1", file="figure_s6f1.png", width=600, height=120, drawn=True, labels=[
        "PDF to Slides", "$0.047 per passed slide", "Video", "$0.025 per minute of video"])
    spec = SlideSpec(layout="bullets", title="Cost", figures=["s6f1"], items=[
        Item(text="PDF to Slides: $0.047 per passed slide"), Item(text="Video: $0.025 per minute of video")])
    assert _suppress_duplicate_figures(spec, _slide(crop), preserve_source_drawings=True) == {"s6f1"}


def test_a_table_crop_whose_lines_are_on_a_slide_gets_no_slide_of_its_own():
    from pipeline.split import _words_already_placed
    crop = Figure(id="s5f2", file="figure_s5f2.png", width=600, height=200, drawn=True,
                  labels=["Beats on the network", "8 of 20", "25 of 25", "Model cost", "$0.044"])
    placed = {"beats", "on", "the", "network", "8", "of", "20", "25", "model", "cost", "$0.044"}
    assert _words_already_placed(crop, placed)
    assert not _words_already_placed(crop, {"beats", "network"})


def test_a_generated_picture_loses_its_white_margin():
    # The image model's pictures had wide white margins, so the picture was drawn small (row 478).
    import io

    from PIL import Image

    from pipeline.figures import trim_png
    image = Image.new("RGB", (1000, 600), (254, 255, 253))
    image.paste((40, 90, 200), (100, 200, 900, 400))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    _, width, height = trim_png(buffer.getvalue())
    assert width < 830 and height < 220
    full = Image.new("RGB", (400, 300), (40, 90, 200))
    buffer = io.BytesIO()
    full.save(buffer, format="PNG")
    assert trim_png(buffer.getvalue())[1:] == (400, 300)


def test_the_lead_line_is_boxed_on_a_slide_without_a_diagram():
    spec = SlideSpec(layout="bullets", title="T", text="What this slide is about.", items=[Item(text="a point")])
    rule = ".caption.lead,.content>p.caption"
    assert rule in render_slide(spec, THEME, 2, 9, roles=True)
    assert rule not in render_slide(spec, THEME, 2, 9)
    assert rule not in render_slide(spec.model_copy(update={"layout": "process"}), THEME, 2, 9, roles=True)


def test_a_title_of_two_sentences_keeps_the_first():
    # Run 3ae743a6645f slide 14: a figure's caption cut to fit as its title.
    spec = SlideSpec(layout="bullets", title="How December runs ended. PDF to Slides: 37 runs. V", items=[Item(text="a")])
    assert pdf_layout.drop_captions(spec).title == "How December runs ended"


def test_a_sentence_is_not_a_title_and_a_slide_with_none_continues_the_one_before():
    from pipeline import split
    assert not split._usable_title("4. Generated pictures are read by OCR. A picture with a word")
    assert split._usable_title("3. Linear Regression")
    assert not split._usable_title("A rather long sentence that someone wrote as the title of a slide here")


def test_columns_count_as_the_slide_s_words_for_a_repeated_crop():
    from pipeline.schemas import Column
    crop = Figure(id="s6f1", file="figure_s6f1.png", width=600, height=120, drawn=True, labels=[
        "PDF to Slides", "$0.047 per passed slide", "Video", "$0.025 per minute of video"])
    spec = SlideSpec(layout="two_column", title="Cost", figures=["s6f1"],
                     left=Column(heading="Pipeline Costs", items=[Item(text="PDF to Slides: $0.047 per passed slide"),
                                                                  Item(text="Video: $0.025 per minute of video")]),
                     right=Column(heading="Limits", items=[Item(text="OCR checks words")]))
    assert _suppress_duplicate_figures(spec, _slide(crop), preserve_source_drawings=True) == {"s6f1"}


def test_a_crop_read_as_two_long_lines_is_still_a_repeat():
    # Run 5a81794c7cae slide 15: the cost table was read as two lines, so a rule asking three let it stay.
    crop = Figure(id="s6f1", file="figure_s6f1.png", width=1178, height=111, drawn=True, labels=[
        "PDF to Slides $0.047 per passed slide About 84% is generated pictures",
        "Video $0.025 per minute of video Text model, pictures and voice"])
    from pipeline.schemas import Column
    spec = SlideSpec(layout="two_column", title="Cost", figures=["s6f1"], left=Column(items=[
        Item(text="PDF to Slides: $0.047 per passed slide (About 84% is generated pictures)"),
        Item(text="Video: $0.025 per minute of video (Text model, pictures and voice)")]))
    assert _suppress_duplicate_figures(spec, _slide(crop), preserve_source_drawings=True) == {"s6f1"}


def test_a_figure_slide_with_no_title_continues_the_slide_of_its_page():
    from pipeline import split
    lines = [{"id": "1.1", "text": "Cost of a slide", "level": 0, "bullet": False},
             {"id": "2.1", "text": "Forward step of the network", "level": 0, "bullet": False}]
    figure = Figure(id="s2f2", file="figure_s2f2.png", width=500, height=300, drawn=False)
    planned = [{"title": "Network Steps", "lines": ["2.1"], "figures": [], "picture": ""},
               {"title": "Costs", "lines": ["1.1"], "figures": [], "picture": ""},
               {"title": "", "lines": [], "figures": ["s2f2"], "picture": ""}]
    rows, _ = split.check(planned, lines, "deck.pdf", 90, {"s2f2": (2, figure)})
    titles = {tuple(row["figures"]): row["title"] for row in rows}
    # The slide with page 2's lines, not the last slide (Costs).
    assert titles[("s2f2",)] == "Forward step of the network (cont.)"


def test_a_documents_cover_keeps_its_title_and_its_content_gets_a_slide(pipeline_storage):
    # Run 5a81794c7cae: the plan titled Razan's cover "The Problem: PDFs vs. Teaching" and put the problem's
    # paragraph under it, where the cover showed it nowhere (row 481).
    from pipeline import config, pipeline as pipe
    from pipeline.schemas import Deck, Paragraph, SlideElement

    def page(number: int, title: str, lines: list[str]) -> SlideIR:
        return SlideIR(number=number, title=title, elements=[
            SlideElement(id=f"t{number}", kind="title", text=title),
            SlideElement(id=f"e{number}", kind="text", text="\n".join(lines),
                         paragraphs=[Paragraph(text=line) for line in lines])])

    theme = Theme(primary="#840132", accent="#D3D3D3", text="#222222", background="#FFFFFF")
    source = Deck(id="src000000000", name="doc.pdf", kind="pdf", suggested_theme=theme,
                  slides=[page(1, "PDF to Slides and the Educational Video", ["SlideShift"])])
    cover_lines = ["SlideShift, EECE 503P/798S Agentic Systems, Fall 2026", "Razan Al Moughrabi, with Zahraa Salloum"]
    problem = ["The problem", "A lecture PDF is made to be read, not taught. Pages are dense, figures are small."]
    deck = Deck(id="plan00000000", name="doc.pdf", kind="pdf", suggested_theme=theme, slides=[
        page(1, "The Problem: PDFs vs. Teaching", cover_lines + problem), page(2, "My part", ["Two things a class can use."])])
    for d in (source, deck):
        (config.DECKS_DIR / d.id).mkdir()
        (config.DECKS_DIR / d.id / "deck.json").write_text(d.model_dump_json(), encoding="utf-8")
    run = {"id": "r1", "slides": [1, 2], "knobs": {"input_mode": "text", "repeats": 1}, "progress": {},
           "split": {"source_deck_id": source.id, "became": {"1": [1, 2]}, "pages": [{"slides": [1, 2]}]}}
    (config.RUNS_DIR / "r1").mkdir()
    updated = pipe._opening_slide(run, deck)
    assert run["opening_slide"]["title"] == "PDF to Slides and the Educational Video"
    assert run["slides"] == [1, 2, 3] and run["split"]["became"] == {"1": [1, 2, 3]}
    cover, content, last = updated.slides
    assert cover.source_texts(False) == ["PDF to Slides and the Educational Video", *cover_lines]
    assert content.title == "The Problem: PDFs vs. Teaching"
    assert content.source_texts(False) == ["The Problem: PDFs vs. Teaching", *problem]
    assert last.number == 3 and last.title == "My part"
