"""Explain with an animation as a new slide built from scratch (explain_scene.py, render.py, pptx_export.py): the
model picks the illustration and places the slide's lines, code checks every line is kept once, draws it with
each shape at its time, and PowerPoint gets the same times as entrance animations."""
from pipeline import explain_scene, pptx_export, render
from pipeline.schemas import SlideSpec, Theme

THEME = Theme(primary="#0e6e85", accent="#5aa6b5", background="#ffffff", text="#1a1a1a")
LINES = [{"n": 1, "text": "GenAI: A class of deep learning algorithms"}, {"n": 2, "text": "DL: A sub-division of ML"},
         {"n": 3, "text": "ML: A division of artificial intelligence"}, {"n": 4, "text": "AI: Any program"}]


def test_every_line_is_kept_once_and_labels_are_the_lines_words():
    plan, findings = explain_scene.check_plan({"illustration": "nested", "shapes": [
        {"label": "AI", "lines": [4]}, {"label": "Machine learning", "lines": [3]}, {"label": "DL", "lines": [2, 2]}]}, LINES)
    assert [s["lines"] for s in plan["shapes"]] == [[4], [3], [2], [1]]          # line 1 left out: added back
    assert plan["shapes"][1]["label"] == "ML"                                  # not its words: the line's own name
    assert any("left out" in f for f in findings) and plan["illustration"] == "nested"
    assert explain_scene.check_plan({"illustration": "matrix", "shapes": [{"label": "AI", "lines": [4]}]}, LINES[3:])[0]["illustration"] == "list"


def test_a_nested_illustration_builds_ring_by_ring():
    plan = {"illustration": "nested", "figure": "", "shapes": [
        {"label": "AI", "text": "AI: Any program", "rest": "Any program", "at": 1.0},
        {"label": "ML", "text": "ML: A division", "rest": "A division", "at": 2.6}], "parts": []}
    spec = SlideSpec.model_validate({"layout": "explained", "title": "Types of AI", "items": explain_scene.items_of(plan),
                                     "builds": plan})
    html = render.render_slide(spec, THEME, 6, 9)
    assert html.count('class="nest-ring build') == 2 and 'data-at="2.60"' in html and "Any program" in html
    assert "navigator.webdriver" in html and "@media print" in html


def test_powerpoint_gets_the_same_times_as_automatic_entrance_animations():
    from pptx import Presentation
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    a = slide.shapes.add_textbox(0, 0, 100, 100)
    b = slide.shapes.add_textbox(0, 0, 100, 100)
    pptx_export.animate(slide, [(b.shape_id, 2.6), (a.shape_id, 1.0)])
    xml = slide._element.xml
    assert xml.count('presetClass="entr"') == 2 and 'evt="onBegin"' in xml           # starts with the slide, no click
    assert xml.index(f'spid="{a.shape_id}"') < xml.index(f'spid="{b.shape_id}"') and 'delay="2600"' in xml
    assert pptx_export.build_time([10, 10, 20, 20], [{"box": [0, 0, 100, 100], "at": 1.0}, {"box": [5, 5, 40, 40], "at": 2.6}]) == 2.6
