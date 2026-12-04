"""A presentation is shown, not read: every content slide without a figure of its own gets a big visual, and the
text the slide leaves out goes to the speaker notes (defense PDF, Razan, 3 December 2026). The PDF's own figures
are kept: replacing them swapped real figures for generic AI pictures (run 6791877c8e82, Razan, 4 December 2026)."""
from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont

from pipeline import commons_images, config, images as image_gen, render, visual_progress as vp
from pipeline.checks.text_source import off_page
from pipeline.llm import LLMResult
from pipeline.schemas import Deck, Figure, SlideElement, SlideIR, SlideSpec, Theme


def _png(words: list[str]) -> bytes:
    image = Image.new("RGB", (1200, 80 + 70 * len(words)), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=40)
    for k, word in enumerate(words):
        draw.text((40, 40 + k * 70), word, fill="black", font=font)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _slide(number: int, title: str, lines: list[str], figures: list[Figure] | None = None) -> SlideIR:
    return SlideIR(number=number, title=title, figures=figures or [],
                   elements=[SlideElement(id=f"s{number}e1", kind="title", text=title)]
                   + [SlideElement(id=f"s{number}e{k + 2}", kind="text", text=line) for k, line in enumerate(lines)])


COVER = _slide(1, "SlideShift", ["Final project defense", "Zahraa Salloum and Razan Al Moughrabi",
                                 "EECE 503P / 798S Agentic Systems", "American University of Beirut, Fall 2026"])
WORKFLOW = _slide(2, "Interactive Lecture",
                  ["Selected material becomes responsive lesson screens", "Components include examples and diagrams",
                   "Rendering checks phone, tablet and desktop"],
                  [Figure(id="s2f1", file="figure_s2f1.png", width=400, height=200)])


def _run(monkeypatch, tmp_path, presentation: bool):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    deck = Deck(id="d1", name="defense.pdf", kind="pdf",
                slides=[COVER.model_copy(deep=True), WORKFLOW.model_copy(deep=True)])
    (tmp_path / "d1").mkdir()
    (tmp_path / "d1" / "figure_s2f1.png").write_bytes(_png(["old"]))
    prompts = []

    def fake_generate(provider, model, prompt, png):
        prompts.append(prompt)
        labels = [part.strip('" ') for part in prompt.split("spelled exactly, each once:")[1].split(".")[0].split(";")]
        return image_gen.ImageResult(png=_png(labels), width=900, height=800, latency=0, cost=0.034)

    monkeypatch.setattr(image_gen, "generate", fake_generate)
    monkeypatch.setattr(commons_images, "lookup_many", lambda phrase: (_ for _ in ()).throw(AssertionError(phrase)))
    out, report = vp.enrich(deck, Theme(), lambda s, u, c: LLMResult(text='{"schema_version": 1, "visuals": []}'),
                            {"type": "fake"}, "image-model", teaching_slides=[1, 2], pedagogy={"subject": "computer_science"},
                            presentation=presentation)
    return out, report, prompts


def test_a_presentation_keeps_the_pdf_figure_and_the_cover_is_left_alone(monkeypatch, tmp_path):
    out, report, prompts = _run(monkeypatch, tmp_path, presentation=True)
    slides = {slide.number: slide for slide in out.slides}
    assert report["removed_source_figures"] == {}
    assert [f.id for f in slides[2].figures] == ["s2f1"]            # the PDF's own figure stays
    assert not slides[1].figures                                   # the cover keeps its own layout
    assert not prompts                                             # no new picture over a slide with a figure


def test_a_presentation_slide_without_a_figure_gets_a_teaching_visual(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    bare = WORKFLOW.model_copy(update={"figures": []}, deep=True)
    deck = Deck(id="d1", name="defense.pdf", kind="pdf", slides=[COVER.model_copy(deep=True), bare])
    (tmp_path / "d1").mkdir()
    prompts = []

    def fake_generate(provider, model, prompt, png):
        prompts.append(prompt)
        labels = [part.strip('" ') for part in prompt.split("spelled exactly, each once:")[1].split(".")[0].split(";")]
        return image_gen.ImageResult(png=_png(labels), width=900, height=800, latency=0, cost=0.034)

    monkeypatch.setattr(image_gen, "generate", fake_generate)
    monkeypatch.setattr(commons_images, "lookup_many", lambda phrase: (_ for _ in ()).throw(AssertionError(phrase)))
    out, report = vp.enrich(deck, Theme(), lambda s, u, c: LLMResult(text='{"schema_version": 1, "visuals": []}'),
                            {"type": "fake"}, "image-model", teaching_slides=[1, 2], pedagogy={"subject": "computer_science"},
                            presentation=True)
    slides = {slide.number: slide for slide in out.slides}
    assert [f.vision_place for f in slides[2].figures] == ["hero"]
    assert {row["slide"] for row in report["slides"]} == {2}
    assert "teaching diagram" in prompts[0] and "not decoration" in prompts[0]
    assert out.id != "d1" and (tmp_path / out.id / "deck.json").exists()   # the source deck is untouched


def test_a_lecture_keeps_the_pdf_picture(monkeypatch, tmp_path):
    out, report, _ = _run(monkeypatch, tmp_path, presentation=False)
    assert "removed_source_figures" not in report
    assert [f.id for f in out.slides[1].figures] == ["s2f1"]


def test_a_hero_picture_takes_three_fifths_of_the_slide():
    spec = SlideSpec(layout="bullets", title="Interactive Lecture", text="Selected material becomes lesson screens",
                     figures=["s2p1"])
    figures = {"s2p1": {"src": "data:image/png;base64,AA==", "alt": "x", "width": 1200, "height": 300,
                        "vision_place": "hero", "drawn": True}}
    assert render.picture_place(spec, figures, 2) == "left"
    html, _ = render._body(spec, figures, number=2)
    assert 'class="withfig left hero"' in html
    assert ".withfig.hero{grid-template-columns:minmax(0,2fr) minmax(0,3fr)" in render.CSS


def test_text_left_off_the_slide_goes_to_the_notes_word_for_word():
    page = "<h1>Interactive Lecture</h1><ul><li>Selected material becomes responsive lesson screens</li></ul>"
    assert off_page(page, WORKFLOW.source_texts(False)) == [
        "Components include examples and diagrams", "Rendering checks phone, tablet and desktop"]


def test_the_document_s_own_cover_is_drawn_as_a_cover_in_its_own_words():
    from pipeline import identity
    cover = _slide(1, "SlideShift", ["FINAL PROJECT DEFENSE",
                                     "An agentic workspace for transforming university teaching material",
                                     "Zahraa Salloum and Razan Al Moughrabi", "EECE 503P / 798S Agentic Systems",
                                     "Dr. Ammar Mohanna", "American University of Beirut", "Fall 2026",
                                     "The project in one sentence",
                                     "interactive lectures, and narrated educational videos that a lecturer can inspect and revise."])
    parts = identity.cover_parts(cover)
    assert parts["title"] == "SlideShift" and parts["header"] == "FINAL PROJECT DEFENSE"
    assert parts["subtitle"].splitlines() == [
        "An agentic workspace for transforming university teaching material",
        "Zahraa Salloum and Razan Al Moughrabi",
        "EECE 503P / 798S Agentic Systems · Dr. Ammar Mohanna",
        "American University of Beirut · Fall 2026"]
    assert not identity._PEOPLE.search("a lecturer can inspect")      # "lecturer can" is not a person


def test_a_source_figure_that_shows_the_slide_s_words_stands_alone():
    picture = Figure(id="s2f1", file="f.png", width=1200, height=600, drawn=True, vision_place="hero",
                     picture_words=["select", "material", "plan", "screens", "render", "deliver", "lesson"])
    slide = _slide(2, "Interactive Lecture", ["Select material", "Plan screens", "Render and deliver the lesson"],
                   [picture])
    told = SlideSpec(layout="bullets", title="Interactive Lecture", figures=["s2f1"],
                     items=[{"text": "Select material"}, {"text": "Plan screens"}, {"text": "Render and deliver the lesson"}])
    alone = vp.picture_only(told, slide)
    assert alone.layout == "figure" and alone.emptied and not alone.items and alone.figures == ["s2f1"]
    figures = {"s2f1": {"src": "data:image/png;base64,AA==", "alt": "x", "width": 1200, "height": 600,
                        "vision_place": "hero", "drawn": True}}
    assert render.picture_place(alone, figures, 2) == "below"
    more = told.model_copy(update={"items": [*told.items, {"text": "Students navigate at their own pace on phones"}]})
    assert vp.picture_only(more, slide).layout == "bullets"           # the picture does not hold these words


def test_a_new_ai_picture_never_takes_the_slide_s_words():
    """A new picture's labels are copied from the slide, so it always "shows" them (run 6791877c8e82)."""
    picture = Figure(id="s2p1", file="f.png", width=1200, height=600, drawn=True, vision_place="hero",
                     picture_words=["select", "material", "plan", "screens", "render", "deliver", "lesson"])
    slide = _slide(2, "Interactive Lecture", ["Select material", "Plan screens", "Render and deliver the lesson"],
                   [picture])
    told = SlideSpec(layout="bullets", title="Interactive Lecture", figures=["s2p1"],
                     items=[{"text": "Select material"}, {"text": "Plan screens"}, {"text": "Render and deliver the lesson"}])
    assert vp.picture_only(told, slide).layout == "bullets"


def test_a_title_written_over_two_lines_in_the_picture_is_refused(monkeypatch):
    from pipeline import ocr
    monkeypatch.setattr(ocr, "read_bytes", lambda png: ["Worked example", "Interactive", "Lecture", "Editor", "Preview"])
    problem = vp.infographic_problem(b"", ["Worked example", "Editor", "Preview"],
                                     ["Interactive Lecture", "Worked example", "Editor", "Preview"])
    assert problem == "the picture writes the slide title"


def test_a_block_left_off_a_presentation_slide_is_moved_to_the_notes_not_lost():
    from pipeline.checks import _moved_to_notes
    from pipeline.checks.text_source import check_text
    page = "<h1>Interactive Lecture</h1><ul><li>Selected material becomes responsive lesson screens</li></ul>"
    checks = check_text(page, WORKFLOW.source_texts(False), 0.45, [])
    _moved_to_notes(checks, page, WORKFLOW.source_texts(False))
    lost = next(c for c in checks if c["name"] == "lost_text")
    assert lost["status"] == "pass" and lost["moved_to_notes"] == 2 and "speaker notes" in lost["summary"]

    shown = ["Selected material becomes responsive lesson screens in 25 minutes"]
    numbers = check_text(page, shown, 0.45, [])
    _moved_to_notes(numbers, page, shown)
    assert next(c for c in numbers if c["name"] == "lost_text")["status"] == "fail"   # dropped from a shown line

    left_off = [*WORKFLOW.source_texts(False), "Rendering took 658 and 408 seconds"]
    moved = check_text(page, left_off, 0.45, [])
    _moved_to_notes(moved, page, left_off)
    assert next(c for c in moved if c["name"] == "lost_text")["status"] == "pass"     # in the notes with its block


def test_with_speaker_notes_off_text_left_off_the_slide_is_still_lost(monkeypatch):
    from pipeline import checks as checks_module
    called = []
    monkeypatch.setattr(checks_module, "_moved_to_notes", lambda c: called.append(c))
    knobs = {"ui_text": "", "text_match": 0.45, "color_tolerance": 6, "allow_neutrals": True, "enhancement": "pdf_enhance",
             "_presentation": True, "speaker_notes": False, "output_mode": "template", "min_font_px": 14}
    checks_module.run_checks("<h1>x</h1>", ["Selected material"], {"primary": "#8B0D32", "accent": "#8B0D32",
                             "text": "#222222", "background": "#FFFFFF"}, knobs, None)
    assert not called



def test_a_chart_of_equal_bars_is_refused():
    chart = {"title": "Runs finished", "unit": "runs", "categories": ["PDF to Slides", "Raw HTML baseline"],
             "series": [{"name": "Finished", "values": [5.0, 5.0]}]}
    assert vp.chart_problem(chart, ["Runs finished 5 of 5 5 of 5", "PDF to Slides", "Raw HTML baseline"]) \
        == "every value is the same: nothing to compare"


def test_a_chapter_of_short_bullets_is_split_so_every_item_can_be_explained():
    """145 December sections were narrated at 12.6 words an item: a page of short bullets counted only its words."""
    from pipeline import chapters
    bullets = [f"Point {k} about the topic" for k in range(10)]               # 10 items, 5 words each
    deck = Deck(id="c", name="book.pdf", kind="pdf", slides=[_slide(n, f"Page {n}", bullets) for n in range(1, 7)])
    assert chapters.page_words(deck)[1] == 10 * chapters.ITEM_WORDS
    parts = chapters.fit([{"number": 1, "title": "Atoms", "first": 1, "last": 6}], deck, minutes=6)
    assert len(parts) == 2 and all(part["split"] for part in parts)            # 1320 words of narration, 900 a video
    prose = Deck(id="p", name="book.pdf", kind="pdf",
                 slides=[_slide(n, f"Page {n}", [" ".join(["word"] * 60)]) for n in range(1, 7)])
    assert len(chapters.fit([{"number": 1, "title": "Atoms", "first": 1, "last": 6}], prose, minutes=6)) == 1
