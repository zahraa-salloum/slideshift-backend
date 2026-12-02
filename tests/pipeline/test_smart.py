"""Diagram layouts (smart.py): the slide's points drawn as a process, cycle, hub, pyramid, timeline or matrix,
each with an icon. The model picks; code draws, keeps every word, and falls back to steps or bullets."""
import re

import pytest

from pipeline import icons, prompts, render, smart
from pipeline.schemas import SlideSpec, Theme

THEME = Theme(primary="#840031", accent="#ff6b6b", background="#ffffff", text="#1a1a1a")


def spec(layout, n, **extra):
    return SlideSpec.model_validate({"layout": layout, "title": "T", "text": extra.pop("text", "Agents"),
                                     "items": [{"text": f"Point {k}", "sub": ["a detail from the slide"]} for k in range(n)],
                                     **extra})


@pytest.mark.parametrize("layout", ["cycle", "hub"])
@pytest.mark.parametrize("n", range(2, 7))
def test_ring_boxes_never_meet_and_stay_in_the_diagram(layout, n):
    if layout == "cycle" and n < 3:
        return
    html = smart.html(spec(layout, n))
    boxes = [(float(x), float(y), float(w), float(h)) for x, y, w, h in
             re.findall(r'class="box[^"]*" style="left:([\d.]+)%;top:(\d+)px;width:([\d.]+)%;max-height:(\d+)px', html)]
    assert len(boxes) == n
    unit = smart.ROOM_W / 100
    rects = [((x - w / 2) * unit, y - h / 2, w * unit, h) for x, y, w, h in boxes]
    core = re.search(r'class="core" style="left:([\d.]+)%;top:(\d+)px;width:([\d.]+)%;height:(\d+)px', html)
    if core:
        x, y, w, h = map(float, core.groups())
        rects.append((x * unit, y, w * unit, h))
    for i, a in enumerate(rects):
        assert a[0] >= -1 and a[1] >= -1 and a[0] + a[2] <= smart.ROOM_W + 1 and a[1] + a[3] <= smart.ROOM_H + 1
        for b in rects[i + 1:]:
            assert not (a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]), (a, b)


def test_every_word_of_the_slide_is_on_the_diagram_and_nothing_else():
    s = SlideSpec.model_validate({"layout": "process", "title": "From code to agents", "items": [
        {"text": "Static Code", "sub": ["executes predefined tasks"], "icon": "code"},
        {"text": "Agents", "sub": ["learn and adapt"], "icon": "robot"}]})
    html = render.render_slide(s, THEME, 2, 9)
    body = re.sub(r"<svg.*?</svg>", "", html.split("<body>", 1)[1], flags=re.S)
    text = re.sub(r"<[^>]+>", " ", body)
    assert all(w in text for w in ("Static Code", "executes predefined tasks", "Agents", "learn and adapt"))
    assert 'aria-hidden="true"' in html and html.count('class="icon"') == 2     # icons are pictures, not text
    assert re.findall(r"\b[1-9]\b", re.sub(r"\d+ / \d+", "", text)) == []       # step numbers are CSS counters


def test_icons_go_on_every_point_or_none():
    named = [SlideSpec.model_validate({"layout": "matrix", "items": [{"text": t, "icon": i} for t, i in
                                                                    (("A", "atom"), ("B", "robot"), ("C", "code"), ("D", "brain"))]})]
    assert all(smart.icon_names(named[0].items))
    some = SlideSpec.model_validate({"layout": "matrix", "items": [{"text": "Atom"}, {"text": "Proton"}, {"text": "x"}, {"text": "y"}]})
    assert smart.icon_names(some.items) == ["", "", "", ""]
    assert icons.pick("not-an-icon-name", "Perceive the environment") == ""      # no leaf from a tag match
    assert icons.pick("", "Robot arms") == "robot" or "robot" in icons.pick("", "Robot arms")


def test_the_counts_and_the_main_idea_are_checked():
    assert any("exactly 4" in p for p in spec("matrix", 3).problems(["matrix"]))
    assert any("main idea" in p for p in spec("hub", 3, text="").problems(["hub"]))
    assert spec("process", 4).problems(["process"]) == []
    assert any("2 to 6" in p for p in spec("process", 7).problems(["process"]))


def test_a_diagram_that_does_not_fit_becomes_steps_or_bullets_with_every_word():
    flat = smart.plain({"layout": "hub", "title": "T", "text": "Agents", "items": [{"text": "A", "sub": ["a"]}]}, ["bullets", "steps"])
    assert flat["layout"] == "bullets" and flat["text"] == "Agents" and flat["items"][0]["sub"] == ["a"]
    assert smart.plain({"layout": "timeline", "items": []}, ["bullets", "steps"])["layout"] == "steps"
    assert smart.plain({"layout": "timeline", "items": []}, ["bullets"])["layout"] == "bullets"


def test_the_model_is_told_to_prefer_diagrams_and_given_icons():
    assert "Diagrams before lists" in prompts.ENHANCEMENT_TEXT["diagrams"]
    assert all(name in prompts.COMPONENT_DOCS for name in smart.DIAGRAMS)

    class Slide:
        number, title = 3, "Atoms and molecules"

        def source_texts(self, notes):
            return ["An atom has a nucleus"]
    block = smart.icon_block([Slide()])
    assert block.strip().startswith("Icons for slide 3:") and "atom" in block


def test_arrowheads_point_along_the_ring():
    html = smart.html(spec("cycle", 4))
    arrows = re.findall(r'<polygon[^>]+points="([^"]+)"', html)
    assert len(arrows) == 4 and "connectors" in html
    for arrow, direction in zip(arrows, ((1, 1), (-1, 1), (-1, -1), (1, -1))):
        tip, first, second = [tuple(map(float, point.split(","))) for point in arrow.split()]
        forward = [target - (a + b) / 2 for target, a, b in zip(tip, first, second)]
        assert all(axis * expected > 0 for axis, expected in zip(forward, direction))



def test_diagram_points_keep_source_bullet_structure():
    from pipeline.checks.structure import check_structure, list_items

    outline = [
        {"text": "Receive sensor readings", "sub": False, "bullet": True},
        {"text": "Read room temperature", "sub": True, "bullet": True},
        {"text": "Compare with target", "sub": False, "bullet": True},
        {"text": "Send a command", "sub": False, "bullet": True},
        {"text": "Wait for the next reading", "sub": False, "bullet": True},
    ]
    for layout in smart.DIAGRAMS:
        slide = SlideSpec(layout=layout, text="Temperature control", items=[
            {"text": outline[0]["text"], "sub": [outline[1]["text"]]},
            *[{"text": entry["text"]} for entry in outline[2:]],
        ])
        html = smart.html(slide)
        assert [depth for _, depth, _ in list_items(html)] == [1, 2, 1, 1, 1], layout
        assert check_structure(html, outline)["status"] == "pass", layout


def test_diagram_prompt_preserves_paragraphs_and_relationships():
    rule = prompts.ENHANCEMENT_TEXT["diagrams"]
    assert "source states the order" in rule
    assert "Keep each source paragraph in one item" in rule


def test_a_hub_and_its_figure_fit_side_by_side():
    from pipeline.checks.colors import check_colors
    from pipeline.checks.layout import LayoutChecker, check_layout

    slide = spec("hub", 4, figures=["s2f1"], text="Agents")
    figures = {"s2f1": {"alt": "", "src": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jQB0AAAAASUVORK5CYII=", "width": 548, "height": 340}}
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        html = render.render_slide(slide, THEME, 2, 9, min_font_px=18, figures=figures)
        data, _, blocked = browser.measure(html, 18)
        check = check_layout(data, blocked)
    assert 'data-figure="s2f1"' in html
    assert check["status"] == "pass", check["findings"]
    palette = check_colors(html, THEME.colors(), tolerance=24, allow_neutrals=False, computed=data["colors"])
    assert palette["status"] == "pass", palette["findings"]



def test_key_point_repair_keeps_the_source_paragraph_and_nested_points():
    from pipeline import knobs, pipeline
    from pipeline.schemas import Paragraph, SlideElement, SlideIR

    lead = "These sensors are installed in different rooms."
    parent = "The room sensor has two parts"
    detail = "The probe reads temperature"
    outline = [
        Paragraph(text=lead, bullet=False),
        Paragraph(text=parent, bullet=True),
        Paragraph(text=detail, bullet=True, level=1),
    ]
    slide = SlideIR(number=2, title="Room sensor", elements=[
        SlideElement(id="title", kind="title", text="Room sensor"),
        SlideElement(id="body", kind="text", text=" ".join(p.text for p in outline), paragraphs=outline),
    ])
    choices = knobs.validate({"components": ["key_point", "callout"], "output_mode": "template"})
    reply = SlideSpec(layout="key_point", title=slide.title, text=lead, items=[parent, detail])
    result = pipeline.evaluate(reply.model_dump_json(), slide, 3, THEME, choices, None, False)
    repair = pipeline.auto_nest(result, slide, 3, THEME, choices, None)
    assert repair and repair["spec"]["layout"] == "callout"
    assert parent in repair["html"] and detail in repair["html"]
    assert not pipeline.worse(repair["checks"], result["checks"])



def test_arrows_require_source_evidence_even_when_the_model_chooses_a_process():
    from pipeline import knobs, pipeline
    from pipeline.schemas import Paragraph, SlideElement, SlideIR

    choices = knobs.validate({"components": ["process", "cards"], "output_mode": "template"})
    cases = [
        ("What can an AI agent do?", ["1. Multiple calls to LLMs", "2. LLMs with the ability to use tools"], "cards"),
        ("Thermostat", ["First the sensor sends a temperature", "Then the controller checks it"], "process"),
        ("Reinforcement learning", ["Trying actions", "Seeing what works", "Trying again"], "process"),
    ]
    for title, points, expected in cases:
        slide = SlideIR(number=2, title=title, elements=[
            SlideElement(id="title", kind="title", text=title),
            SlideElement(id="body", kind="text", text=" ".join(points),
                         paragraphs=[Paragraph(text=point, bullet=True) for point in points]),
        ])
        labels = [re.sub(r'^\d+[.] ', '', point) for point in points]
        reply = SlideSpec(layout="process", title=title, items=labels)
        result = pipeline.evaluate(reply.model_dump_json(), slide, 3, THEME, choices, None, False)
        assert result["spec"]["layout"] == expected
        assert all(point in result["html"] for point in points)
