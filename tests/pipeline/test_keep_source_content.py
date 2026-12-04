"""PDF to Slides keeps the source's content (Razan, 4 December 2026, run 6791877c8e82): an equation or a table
row is never left out or "moved to the notes", a new picture never takes a slide's points in "Keep my content,
add visuals", a presentation keeps its own figures, and "Add teaching aids" asks for teaching."""
from __future__ import annotations

import inspect
from types import SimpleNamespace

from pipeline import knobs as knob_list
from pipeline import pdf_layout, pipeline, visual_progress
from pipeline.checks import run_checks
from pipeline.checks.text_source import is_protected
from pipeline.schemas import Figure, Item, SlideElement, SlideIR, SlideSpec

COLORS = {"primary": "#000000", "accent": "#111111", "text": "#000000", "background": "#ffffff"}
PDF = {**knob_list.defaults(), "enhancement": "pdf_enhance", "output_mode": "template"}


def test_equations_and_table_rows_are_protected_and_prose_is_not():
    assert is_protected("z = 0.5 × 0.1 + 0.1 × 0.3 + 0.4 = 0.48")
    assert is_protected("Supported by the source | 418")
    assert is_protected("∂J/∂a = 0.835")
    assert not is_protected("A lecture PDF is made to be read, not taught.")


def _lost(knobs, source):
    html = "<html><body><h1>Forward step</h1><p>The hidden unit adds its inputs.</p></body></html>"
    results, _ = run_checks(html, ["The hidden unit adds its inputs.", source], COLORS, knobs, None)
    return next(r for r in results if r["name"] == "lost_text")


def test_a_lost_equation_fails_in_pdf_to_slides_and_a_lost_sentence_only_warns():
    assert _lost(PDF, "z = 0.5 × 0.1 + 0.1 × 0.3 + 0.4 = 0.48")["status"] == "fail"
    assert _lost(PDF, "Every frame is checked in a real browser before the video is made.")["status"] == "warn"


def test_a_lost_table_row_is_not_moved_to_the_notes_in_a_presentation():
    lost = _lost({**PDF, "_presentation": True}, "Supported by the source | 418")
    assert lost["status"] == "fail" and any(f.get("protected") for f in lost["findings"])


def _picture_slide(figure_id, words):
    figure = Figure(id=figure_id, file=f"figure_{figure_id}.png", width=800, height=400, picture_words=words)
    return SlideIR(number=3, title="Pipeline", figures=[figure],
                   elements=[SlideElement(id="e1", kind="text", text="Read the PDF")])


def test_a_picture_never_takes_points_that_hold_an_equation():
    slide = _picture_slide("s3p1", ["read", "pdf", "plan", "teaching", "write", "slides"])
    spec = SlideSpec(layout="bullets", title="Pipeline", figures=["s3p1"],
                     items=[Item(text="Read the PDF"), Item(text="Plan the teaching"), Item(text="z = 0.48")])
    assert pdf_layout.picture_tells(spec, slide).items == spec.items


def test_a_new_picture_never_empties_a_presentation_slide():
    slide = _picture_slide("s3p1", ["read", "pdf", "plan", "teaching", "write", "slides"])
    spec = SlideSpec(layout="bullets", title="Pipeline", figures=["s3p1"],
                     items=[Item(text="Read the PDF"), Item(text="Plan the teaching"), Item(text="Write slides")])
    assert visual_progress.picture_only(spec, slide).items == spec.items


def test_keep_my_content_is_read_from_the_settings():
    keep = {**PDF, "generation_config": {"academic": {"verification_level": "source_only"},
                                         "visualization": {"visual_mode": "smart_auto"}}}
    aids = {**PDF, "generation_config": {"academic": {"verification_level": "smart_academic"}}}
    assert pipeline.keep_content(keep) and not pipeline.keep_content(aids)


def test_the_keep_my_content_guidance_replaces_the_four_points_rule():
    """The replacement only works while the presentation guidance still holds the sentence it replaces."""
    source = inspect.getsource(pipeline)
    rule = ("show the slide's main message and at most four short points of about ten words, in the authors' "
            "words, and leave out the rest (code moves it to the speaker notes, word for word; never mention the "
            "notes on the slide). Always keep every equation, calculation and table of the page on its slide.")
    guidance = next(line for line in source.splitlines() if line.strip().startswith('guidance = "This document'))
    assert rule in guidance


def test_a_presentation_keeps_its_own_figures():
    assert 'report["removed_source_figures"] = {}' in inspect.getsource(visual_progress.enrich)


def test_a_crowded_presentation_page_gets_its_figures_on_a_slide_of_their_own():
    """Run 0a89555df3b7: the 9 step pipeline and its diagram overflowed one slide, and two charts under a table
    were cut off. A page with little text keeps its figure beside it."""
    from pipeline import split
    from pipeline.schemas import Deck
    fig = lambda n: Figure(id=f"s{n}f1", file=f"figure_s{n}f1.png", width=800, height=400)
    long_page = SlideIR(number=1, title="The PDF to Slides pipeline", figures=[fig(1)], elements=[
        SlideElement(id=f"s1e{k}", kind="text", text=f"Step {k}: the model reads the page and plans what each slide "
                                                     f"teaches, then code builds and checks it.") for k in range(6)])
    table_page = SlideIR(number=2, title="What the review found", figures=[fig(2)], elements=[
        SlideElement(id="s2e1", kind="table", text="Status | Items\nSupported | 418\nOutdated | 3")])
    short_page = SlideIR(number=3, title="A forward step", figures=[fig(3)], elements=[
        SlideElement(id="s3e1", kind="text", text="Figure 4. A forward step.")])
    deck = Deck(id="d", name="defense.pdf", kind="pdf", slides=[long_page, table_page, short_page])
    plans = split.figures_apart(deck, [1, 2, 3], set())
    assert set(plans) == {1, 2}
    assert [bool(row["lines"]) for row in plans[1]] == [True, False]
    assert plans[1][1]["figures"] == ["s1f1"] and not plans[1][0]["figures"]
    new, record = split.split(deck, [1, 2, 3], 150, None, pedagogy={"archetype": "project_presentation"},
                              keep_figures_apart=True)
    assert [len(s.figures) for s in new.slides] == [0, 1, 0, 1, 1]
    assert split.split(deck, [1, 2, 3], 150, None, pedagogy={"archetype": "project_presentation"})[0] is None


def test_a_new_picture_gets_the_slide_s_own_sentence_under_it_and_a_wide_strip_is_refused():
    from pipeline.figures import figure_html
    from pipeline.schemas import Deck
    from types import SimpleNamespace as NS
    picture = Figure(id="s2p1", file="f.png", width=800, height=800, drawn=True,
                     picture_words=["source", "review", "claims", "numbers"])
    slide = SlideIR(number=2, title="How the video works", figures=[picture], elements=[
        SlideElement(id="e1", kind="text", text="The lecturer chooses chapters and a length."),
        SlideElement(id="e2", kind="text", text="A source review approves the claims and numbers the video may use.")])
    deck = Deck(id="d", name="x.pdf", kind="pdf", slides=[slide])
    visual_progress.explain_pictures(deck)
    assert picture.explain == "A source review approves the claims and numbers the video may use."
    html = figure_html(["s2p1"], {"s2p1": {"src": "data:,", "alt": "x", "width": 8, "height": 8,
                                          "explain": picture.explain}})
    assert 'class="fig-explain"' in html and "source review approves" in html
    assert visual_progress.too_wide(NS(width=1200, height=300))
    assert not visual_progress.too_wide(NS(width=1024, height=1024))
