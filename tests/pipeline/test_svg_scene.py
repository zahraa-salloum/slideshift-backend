"""A scene the model draws as SVG is cleaned, measured by code and graded by a second model (Razan, 3 December 2026).
The gas exchange demo scored 4.37 from the model that drew it, with a label under two circles; these keep that out."""
from __future__ import annotations

import json

import pytest

from pipeline import svg_scene

THEME = {"primary": "#840132", "accent": "#840132", "text": "#222222", "background": "#FFFFFF"}


def _svg(body: str, groups: int = 2) -> str:
    reveals = "".join(f'<g id="reveal-{n}"><rect x="{n * 100}" y="500" width="50" height="50" fill="#840132"/></g>'
                      for n in range(1, groups + 1))
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">{body}{reveals}</svg>'


def test_only_plain_shapes_survive_and_every_colour_becomes_a_theme_colour():
    raw = "Here you go:\n```xml\n" + _svg(
        '<script>alert(1)</script><style>text{fill:red}</style><image href="http://x/y.png"/>'
        '<a href="javascript:alert(1)"><text>link</text></a>'
        '<rect x="1" y="1" width="9" height="9" fill="#dc2626" onclick="alert(1)" class="c" style="fill:red"/>'
        '<path d="M0 0L9 9" stroke="url(#glow)" fill="none"/>') + "\n```"
    root, changes = svg_scene.clean(raw, THEME)
    text = svg_scene.markup(root)
    for bad in ("script", "style", "image", "href", "onclick", "class=", "url(", "<a"):
        assert bad not in text
    assert 'fill="#840132"' in text and "#dc2626" not in text.lower()
    assert root.get("viewBox") == "0 0 1600 900" and root.get("width") == "1600"
    assert any(c.startswith("colour #dc2626") for c in changes)


def test_text_from_the_model_is_escaped_when_written_back():
    root, _ = svg_scene.clean(_svg("<text>&lt;img src=x onerror=alert(1)&gt;</text>"), THEME)
    assert "<img" not in svg_scene.markup(root) and "&lt;img" in svg_scene.markup(root)


def test_an_entity_declaration_is_refused():
    with pytest.raises(ValueError):
        svg_scene.clean('<!DOCTYPE svg [<!ENTITY x "y">]>' + _svg(""), THEME)


def test_a_marker_is_kept_only_when_the_drawing_defines_it():
    root, changes = svg_scene.clean(_svg(
        '<defs><marker id="head"><path d="M0 0L6 3L0 6z" fill="#222"/></marker></defs>'
        '<line x1="0" y1="0" x2="9" y2="9" stroke="#222" marker-end="url(#head)"/>'
        '<line x1="0" y1="0" x2="9" y2="9" stroke="#222" marker-end="url(#elsewhere)"/>'), THEME)
    assert svg_scene.markup(root).count("marker-end") == 1
    assert "dropped marker-end to a missing marker" in changes


@pytest.mark.parametrize("groups", [1, 5])
def test_a_scene_builds_in_two_to_four_steps(groups):
    with pytest.raises(ValueError, match="reveal"):
        svg_scene.clean(_svg("", groups), THEME)


def test_markup_shows_only_the_reveals_so_far():
    root, _ = svg_scene.clean(_svg("", 3), THEME)
    assert 'id="reveal-2"' in svg_scene.markup(root, 2) and 'id="reveal-3"' not in svg_scene.markup(root, 2)


def test_labels_keep_to_the_lecture_s_words_and_numbers():
    source = "The Na-K pump consumes metabolic energy. Cytoplasmic K+ is 400 mM."
    assert svg_scene.word_check(["Na-K pump", "Metabolic energy", "Inside", "400 mM"], source) == []
    problems = svg_scene.word_check(["ATP hydrolysis drives it", "140 mM"], source)
    assert len(problems) == 2 and "140" in problems[1]


def test_the_review_is_read_and_weighted():
    reply = "```json\n" + json.dumps({"source_accuracy": 5, "visual_explanation": 4, "legibility": 4.5,
                                       "composition": 4, "blockers": [], "problem": ""}) + "\n```"
    assert svg_scene.grade(reply)["score"] == round(5 * .35 + 4 * .25 + 4.5 * .2 + 4 * .2, 2)
    with pytest.raises(ValueError):
        svg_scene.grade(json.dumps({"source_accuracy": 9}))


def _review(score, blockers=()):
    return json.dumps({n: score for n in svg_scene.WEIGHTS} | {"blockers": list(blockers), "problem": "unclear"})


def test_a_high_score_does_not_pass_a_drawing_code_refused(monkeypatch):
    """The second model gave 4.75 with "no problems" to drawings where code found a line through a label (BMEN)."""
    found = iter([{"problems": ['a line crosses "Na+"'], "labels": [], "words": 4},
                  {"problems": [], "labels": [], "words": 4}])
    monkeypatch.setattr(svg_scene, "measure", lambda browser, root: (next(found), b"png"))
    asked = []

    def author(system, user):
        asked.append(json.loads(user))
        return _svg(""), 0.01
    scene = svg_scene.draw("Na+ flows in", "Sodium flows in.", THEME, author,
                           lambda s, u, png: (_review(4.8), 0.001), browser=None)
    first, second = scene.attempts
    assert not first.accepted and second.accepted and scene.chosen is second
    assert asked[1]["what_was_wrong"][0] == 'a line crosses "Na+"' and "your_previous_svg" in asked[1]


def test_a_drawing_that_never_passes_leaves_the_safe_scene(monkeypatch):
    monkeypatch.setattr(svg_scene, "measure", lambda browser, root: ({"problems": [], "labels": [], "words": 4}, b""))
    scene = svg_scene.draw("x", "x", THEME, lambda s, u: (_svg(""), 0),
                           lambda s, u, png: (_review(4.0), 0), browser=None)
    assert scene.chosen is None and len(scene.attempts) == 2


def test_a_reply_cut_short_is_asked_once_more(monkeypatch):
    monkeypatch.setattr(svg_scene, "measure", lambda browser, root: ({"problems": [], "labels": [], "words": 4}, b""))
    replies = iter(['<svg xmlns="http://www.w3.org/2000/svg"><g id="reveal-1">', _svg("")])
    scene = svg_scene.draw("x", "x", THEME, lambda s, u: (next(replies), 0.002),
                           lambda s, u, png: (_review(4.8), 0), browser=None)
    assert scene.chosen is scene.attempts[0] and scene.attempts[0].cost == 0.004


GAS = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900" width="1600" height="900">
<g id="reveal-1"><line x1="300" y1="425" x2="1300" y2="425" stroke="#222" stroke-width="3"/>
<text x="600" y="420" font-size="16">RESPIRATORY MEMBRANE</text>
<circle cx="640" cy="414" r="16" fill="#840132"/></g>
<g id="reveal-2"><circle cx="300" cy="700" r="40" fill="#F3E6EB" stroke="#840132"/>
<text x="300" y="708" font-size="28" text-anchor="middle">+</text>
<text x="900" y="700" font-size="30">Plasma</text><text x="920" y="705" font-size="30">Blood</text></g></svg>"""


def test_the_browser_finds_covered_small_and_overlapping_labels():
    from pipeline.checks.layout import LayoutChecker
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip("no browser")
        root, _ = svg_scene.clean(GAS, THEME)
        found, png = svg_scene.measure(browser, root)
    problems = " | ".join(found["problems"])
    assert '"RESPIRATORY MEMBRANE" is 16 px' in problems
    assert 'crosses "RESPIRATORY MEMBRANE"' in problems        # the line under it and the dot on it
    assert '"Plasma" and "Blood" overlap' in problems
    assert '"+"' not in problems                                # a sign inside its own ion is not covered
    assert png[:4] == b"\x89PNG"
