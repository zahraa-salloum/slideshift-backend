"""Run e73dd14f7b4e (EENG798S C2 - Large Language Models, 143 slides, slides mode): 15 failed.

Row 349: slide 8 says "millions- even billions- of". The source side joins "word- word" as a word a
PDF broke over two lines, so it read "millionseven billionsof", and the slide lost text though the page
said "millions, even billions, of".
"""
from pipeline.checks.lesson_text import check_lesson_text
from pipeline.checks.text_source import check_text
from pipeline.schemas import mend_broken_words

SOURCE = [mend_broken_words("until you get millions- even billions- of training parameters")]


def test_a_dash_the_author_wrote_is_not_a_lost_word():
    assert SOURCE == ["until you get millionseven billionsof training parameters"]
    _, lost = check_text("<p>until you get millions, even billions, of training parameters</p>", SOURCE, 0.9, [])
    assert lost["status"] == "pass", lost["findings"]
    _, lost, _ = check_lesson_text(
        '<section class="sec"><p>until you get millions, even billions, of training parameters</p></section>',
        SOURCE, 0.9, [], 12)
    assert lost["status"] == "pass", lost["findings"]


def test_a_word_the_page_does_not_show_is_still_lost():
    _, lost = check_text("<p>until you get training parameters</p>", SOURCE, 0.9, [])
    assert lost["status"] == "fail"


def test_a_diagram_that_covers_text_or_shrinks_too_small_is_trouble():
    from pipeline.checks import diagram_trouble

    covers = {"findings": [{"kind": "overlap", "detail": 'p.caption.under "How do"  overlaps  svg.dg-wide "User"'}]}
    small = {"findings": [{"kind": "small_text", "detail": 'Text too small: text.dg-node "User Prompt" at 12.4px'}]}
    other = {"findings": [{"kind": "overlap", "detail": 'p.caption "A"  overlaps  img "B"'}]}
    assert diagram_trouble(covers) and diagram_trouble(small) and not diagram_trouble(other)


def test_slide_90_shows_the_picture_when_its_diagram_does_not_fit():
    """Row 350: slide 90 put a flow 266 px tall in a 174 px space below two columns; it covered the line
    above it. A rebuilt diagram that covers text or shrinks below the smallest font shows its picture."""
    import pytest

    from pipeline import config, edits, pipeline
    from pipeline.checks import LayoutChecker

    if not (config.RUNS_DIR / "e73dd14f7b4e" / "run.json").exists():
        pytest.skip("run e73dd14f7b4e is not on this machine")
    run = pipeline.get_run("e73dd14f7b4e")
    _, slides, theme, figures = edits._context(run)
    slide = next(s for s in slides if s.number == 90)
    # The slide as the run left it (its first version, kept when it is edited): fitted, with the diagram
    # over the line above it and nothing off the slide.
    entry = next(e for e in run["results"] if e["slide"] == 90)
    outcome = {**entry, **(entry.get("original") or {})}
    layout = next(c for c in outcome["checks"] if c["name"] == "layout")
    assert [f["kind"] for f in layout["findings"]] == ["overlap"]
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip("no browser")
        fallback = pipeline.picture_fallback(outcome, slide, 143, theme, run["knobs"], browser, figures)
    assert fallback is not None
    fixed, figure_ids = fallback
    assert figure_ids == ["s90f1"]
    assert next(c for c in fixed["checks"] if c["name"] == "layout")["status"] == "pass"
    assert 'class="fig diagram"' not in fixed["html"]


def test_the_slide_prompt_keeps_a_figures_text_in_the_figure():
    """Row 351: slide 50 is a picture of a table. The model typed the table out and kept the picture
    small under it; the typed text could not be checked and failed No added text."""
    from pipeline import pipeline

    from .test_instruction_style import DECK, THEME, knobs

    for style in ("negative", "positive"):
        system, _, _ = pipeline.build_prompt(DECK, [DECK.slides[1]], THEME, knobs(instruction_style=style,
                                                                                    output_mode="template"))
        assert "Text that appears only inside a figure" in system and "stays in that figure" in system


def test_a_crop_reaches_the_picture_of_a_diagram_with_no_room(tmp_path, monkeypatch):
    """Row 353: slide 7's figure was rebuilt as a flow with no room on the slide, so the page showed its
    picture. The lecturer cropped the picture three times and the page kept the whole picture: crops
    were skipped for any figure with a diagram."""
    import pymupdf

    from pipeline import config, edits

    from .test_edits import DECK, RECORD, finished_run, page

    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure={**RECORD, "no_room": True})
    picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 400, 200), False)
    picture.set_rect(picture.irect, (30, 120, 200))
    (config.DECKS_DIR / DECK.id / "figures" / "s2f1.png").write_bytes(picture.tobytes("png"))
    edits.add(run_id, {"action": "figure_crop", "figure": "s2f1", "version": "original", "box": [0, 0, 0.5, 1],
                       "repeat": 1})
    html = page(run_id, 2)
    assert 'data-figure="s2f1"' in html and 'class="fig diagram"' not in html
    assert 'width="200" height="200"' in html


def test_the_lecture_prompt_keeps_a_figures_text_in_the_figure():
    """Row 354: in lecture f80fdf29bc26 (C1 GenAI), slides that are a title and a picture of text (13, 31)
    became cards and steps typed from the picture, beside the picture; 100 pieces failed No added text."""
    from pipeline import pipeline

    from .test_instruction_style import knobs

    for style in ("negative", "positive"):
        values = knobs(instruction_style=style, output_mode="lesson")
        system = pipeline.system_text(values, "system_lesson")
        assert "Text that appears only inside a figure" in system and "stays in that figure" in system
