"""Failures found in creative run 0babba94edc4 (Chapter 1 - Creative, 20 November 2026).

1. Slide 1, the cover, had an AI picture place. The lecturer chose a picture and removed its
   background, the slide was checked again, and "Valid output" failed: the title layout can not
   show figures. The cover drew no picture either, so covers get none (row 247).
2. Slide 25 is a table and two one line bullets. The table layout has no list, so the bullets were
   shown as text, and "Structure kept" failed with "1 list lost".
3. Slide 24 is a title and a table only. "Structure kept" was skipped with "This deck was uploaded
   before bullet levels were recorded", which was not true.
"""
import json

from pipeline import knobs as knob_defs
from pipeline.checks.structure import check_structure
from pipeline.pipeline import evaluate
from pipeline.schemas import Figure, Paragraph, SlideElement, SlideIR, Theme, outline_of

THEME = Theme()


def test_a_cover_gets_no_ai_picture_place_and_a_content_slide_keeps_it():
    """Row 247: the lecturer chose a picture for the cover, but the cover layout draws no figures."""
    slide = SlideIR(number=1, title="CENG:400", figures=[Figure(id="s1a1", file="ai/s1a1.png", width=800,
                                                                height=800, slot=True)],
                    elements=[SlideElement(id="e1", kind="text", text="Chapter 1",
                                           paragraphs=[Paragraph(text="Chapter 1")])])
    knobs = knob_defs.defaults()
    cover = evaluate('{"layout": "title", "title": "CENG:400", "subtitle": "Chapter 1"}', slide, 1, THEME, knobs,
                     None, False)
    assert cover["spec"]["figures"] == []
    assert next(c for c in cover["checks"] if c["name"] == "format")["status"] == "pass"
    content = evaluate('{"layout": "bullets", "title": "CENG:400", "items": ["Chapter 1"]}', slide, 1, THEME,
                       knobs, None, False)
    assert content["spec"]["figures"] == ["s1a1"]


def test_the_cover_is_planned_without_a_picture():
    from pipeline import creative
    lines = [{"id": "1.1", "text": "Chapter 1"}, {"id": "2.1", "text": "Binary numbers"}]
    reply = json.dumps({"slides": [{"title": "CENG:400", "lines": ["1.1"], "picture": "a computer"},
                                   {"title": "Binary", "lines": ["2.1"], "picture": "ones and zeros"}]})
    plan, notes = creative.parse_plan(reply, lines, {}, budget=1, own_pictures=True)
    assert [row["picture"] for row in plan] == ["", "ones and zeros"]
    assert any("it is the cover" in note for note in notes)


TABLE_PAGE = ('<div class="slide"><h1>Example 2</h1><p>Suppose we have two implementations.</p>'
              "<table><tr><th>Metrics</th></tr><tr><td>CPI</td></tr></table>"
              "<p>Each computer will run the same number of instructions.</p></div>")
BULLETS = [{"text": "Suppose we have two implementations.", "sub": False, "bullet": True},
           {"text": "Each computer will run the same number of instructions.", "sub": False, "bullet": True}]


def test_bullets_shown_as_text_beside_their_table_are_kept():
    assert check_structure(TABLE_PAGE, BULLETS, tables=1)["status"] == "pass"
    # Without the table on the page the bullets must still be a list.
    no_table = TABLE_PAGE.replace("<table>", "<div>").replace("</table>", "</div>")
    found = check_structure(no_table, BULLETS, tables=0)
    assert [f["kind"] for f in found["findings"]] == ["list_lost"]


def test_a_title_and_table_slide_has_an_empty_outline_not_an_old_upload():
    elements = [{"kind": "title", "text": "Performance Metrics Table"},
                {"kind": "table", "text": "Metrics | Computer A\nCPI | 2.0"}]
    assert outline_of(elements) == []
    old_upload = [{"kind": "title", "text": "Goals"}, {"kind": "text", "text": "Learn the basics"}]
    assert outline_of(old_upload) is None


def test_slides_define_the_colour_tints_templates_use():
    """Row 250: the vanguard cover coloured its subtitle with --muted, which slides did not define, so the
    subtitle took the background colour and could not be seen."""
    from pipeline.render import render_slide
    from pipeline.schemas import SlideSpec
    from pipeline.template_check import lint
    html = render_slide(SlideSpec(layout="title", title="CENG:400", subtitle="Chapter 1"), THEME, 1, 2)
    assert "--muted:" in html and "--surface:" in html
    assert any("--made-up" in p for p in lint(".cover .subtitle{color:var(--made-up)}", "slides"))
    assert not [p for p in lint(".cover .subtitle{color:var(--muted)}", "slides") if "variable" in p]


# ------------------------------------------------------------------ row 251
def test_cards_and_key_point_are_lists_with_their_levels():
    """Creative run 0babba94edc4: 20 of 25 slides were bullets. Cards and key point show the same
    points in other ways, and stay lists, so Structure kept still compares their levels."""
    from pipeline.checks.structure import list_items
    from pipeline.render import render_slide
    from pipeline.schemas import SlideSpec
    cards = SlideSpec(layout="cards", title="Classes of computers",
                      items=["Desktop", {"text": "Servers", "sub": ["Network based"]}, "Embedded"])
    html = render_slide(cards, THEME, 3, 25)
    assert '<ul class="cards three">' in html
    assert [(depth, " ".join(words)) for words, depth, _ in list_items(html)] == [
        (1, "desktop"), (1, "servers"), (2, "network based"), (1, "embedded")]
    key = SlideSpec(layout="key_point", title="Binary", text="Digital hardware understands voltages",
                    items=["Ex. 0v or 5v", "We call a 0 or a 1 a bit"])
    levels = [depth for _, depth, _ in list_items(render_slide(key, THEME, 6, 25))]
    assert levels == [1, 2, 2]


def test_cards_and_key_point_have_their_rules():
    from pipeline.schemas import SlideSpec
    assert any("2 to 6" in p for p in SlideSpec(layout="cards", title="t", items=["one"]).problems(["cards"]))
    deep = SlideSpec(layout="key_point", title="t", text="main", items=[{"text": "a", "sub": ["b"]}])
    assert any("one level" in p for p in deep.problems(["key_point"]))
    assert not SlideSpec(layout="key_point", title="t", text="main", items=["a"]).problems(["key_point"])


def test_creative_runs_ask_for_varied_layouts_and_old_courses_get_the_new_ones():
    from app.schemas.course import CREATIVE_LAYOUTS, DEFAULT_LAYOUTS
    from app.services.run_settings import creative_layouts
    from pipeline import prompts
    assert "at most two slides in a row" in prompts.ENHANCEMENT_TEXT["varied"]
    assert creative_layouts(list(DEFAULT_LAYOUTS)) == list(CREATIVE_LAYOUTS)
    assert creative_layouts(["title", "bullets"]) == ["title", "bullets"]
