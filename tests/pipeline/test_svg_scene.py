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

    def author(system, user, pictures=()):
        asked.append(json.loads(user))
        return _svg(""), 0.01
    scene = svg_scene.draw("Na+ flows in", "Sodium flows in.", THEME, author,
                           lambda s, u, png: (_review(4.8), 0.001), browser=None)
    first, second = scene.attempts
    assert not first.accepted and second.accepted and scene.chosen is second
    assert asked[1]["what_was_wrong"][0] == 'a line crosses "Na+"' and "your_previous_svg" in asked[1]


def test_a_drawing_that_never_passes_leaves_the_safe_scene(monkeypatch):
    monkeypatch.setattr(svg_scene, "measure", lambda browser, root: ({"problems": [], "labels": [], "words": 4}, b""))
    scene = svg_scene.draw("x", "x", THEME, lambda s, u, p=(): (_svg(""), 0),
                           lambda s, u, png: (_review(4.0), 0), browser=None)
    assert scene.chosen is None and len(scene.attempts) == 2


def test_a_reply_cut_short_is_asked_once_more(monkeypatch):
    monkeypatch.setattr(svg_scene, "measure", lambda browser, root: ({"problems": [], "labels": [], "words": 4}, b""))
    replies = iter(['<svg xmlns="http://www.w3.org/2000/svg"><g id="reveal-1">', _svg("")])
    scene = svg_scene.draw("x", "x", THEME, lambda s, u, p=(): (next(replies), 0.002),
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


# ------------------------------------------------------------------------------------------------- in the video
def test_a_section_s_reveals_are_spread_over_its_beats():
    from pipeline import video_svg
    assert [video_svg.shown_by(k, 3, 3) for k in (1, 2, 3)] == [(0, 1), (1, 2), (2, 3)]
    assert [video_svg.shown_by(k, 2, 4) for k in (1, 2)] == [(0, 2), (2, 4)]
    assert [video_svg.shown_by(k, 3, 2) for k in (1, 2, 3)] == [(0, 1), (1, 2), (2, 2)]   # the last beat holds the frame
    code = video_svg.scene_code(4, 1, 3, 6.0)
    assert '"svg:4:1"' in code and '"svg:4:3"' in code and '"svg:4:4"' not in code and code.count("show(") == 1


def test_the_video_keeps_a_section_s_own_scene_when_its_drawing_is_refused(monkeypatch):
    from types import SimpleNamespace
    from pipeline import video_svg
    from pipeline.schemas import SlideElement, SlideIR, Theme
    accepted = svg_scene.Attempt(1, svg=svg_scene.markup(svg_scene.clean(_svg("", 2), THEME)[0]),
                                 review={"score": 4.7, "blockers": [], "problem": ""})
    refused = svg_scene.Attempt(1, problems=['a line crosses "K+"'])
    outcomes = {"Na pump": svg_scene.Scene([accepted]), "K leak": svg_scene.Scene([refused, refused])}
    monkeypatch.setattr(svg_scene, "draw_many",
                        lambda jobs, *a, **k: [outcomes[job.source.split(" moves")[0]] for job in jobs])
    slides = [SlideIR(number=n, title="t", elements=[SlideElement(id=f"e{n}", kind="text", text=text)])
              for n, text in ((1, "Na pump moves sodium out"), (2, "K leak moves potassium out"))]
    spec = {"sections": [{"source_slides": [1]}, {"source_slides": [2]}]}
    beats = [{"section": 1, "say": "a"}, {"section": 1, "say": "b"}, {"section": 2, "say": "c"}]
    figures, fallbacks, scenes = {}, {1: "old1", 2: "old2", 3: "old3"}, {}
    out = video_svg.draw_sections(spec, beats, slides, [{"voice": 3}] * 3, figures, fallbacks, scenes, Theme(),
                                  {"include_notes": False}, ask=None, browser=SimpleNamespace(available=True))
    assert fallbacks[3] == "old3" and "svg:1:1" in fallbacks[1] and "svg:1:2" in fallbacks[2]
    assert set(figures) == {"svg:1:1", "svg:1:2"} and figures["svg:1:1"].startswith("data:image/svg+xml;base64,")
    assert out["check"]["status"] == "warn" and "1 of 2" in out["check"]["summary"]
    assert "K+" in out["check"]["findings"][0]["detail"]


def test_biology_redraws_plain_figures_and_keeps_complex_illustrations(monkeypatch):
    """BMEN 610 on the biology route: text slides fell back to a compass or a code window icon (1 of 5). A plain
    figure may be redrawn from its own picture; a complex illustration is kept (Razan, 3 December 2026)."""
    import base64
    import io
    from types import SimpleNamespace
    from PIL import Image, ImageDraw
    from pipeline import video_subject, video_svg
    from pipeline.schemas import SlideElement, SlideIR, Theme
    knobs, changed = video_subject.chapter_knobs({"video_svg_scenes": False}, {"subject": "medicine_biology"})
    assert knobs["video_svg_scenes"] and "video_svg_scenes" in changed and not knobs["video_director"]

    def uri(image):
        out = io.BytesIO(); image.save(out, "PNG")
        return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()
    flat = Image.new("RGB", (400, 200), "white")
    ImageDraw.Draw(flat).rectangle([50, 50, 150, 150], outline="black", width=3)
    shaded = Image.effect_noise((400, 200), 8).convert("RGB")                 # soft tones: a shaded illustration
    assert not video_svg.complex_picture(video_svg.picture_bytes(uri(flat)))
    assert video_svg.complex_picture(video_svg.picture_bytes(uri(shaded)))
    calls = []
    monkeypatch.setattr(svg_scene, "draw_many", lambda jobs, *a, **k: [
        calls.append((job.source, {"pictures": job.pictures, "figure_text": job.figure_text})) or svg_scene.Scene([])
        for job in jobs])
    monkeypatch.setattr(video_svg, "figure_words", lambda pictures: "Na+ K+")
    slides = [SlideIR(number=n, title="t", elements=[SlideElement(id=f"e{n}", kind="text", text=f"slide {n} text here now")])
              for n in (1, 2, 3)]
    spec = {"sections": [{"source_slides": [1], "figures": ["f1"]}, {"source_slides": [2], "figures": ["f2"]},
                         {"source_slides": [3]}]}
    out = video_svg.draw_sections(spec, [{"section": k, "say": "a"} for k in (1, 2, 3)], slides, [{"voice": 3}] * 3,
                                  {"f1": uri(flat), "f2": uri(shaded)}, {}, {}, Theme(), {}, ask=None,
                                  browser=SimpleNamespace(available=True))
    assert [source for source, _ in calls] == ["slide 1 text here now", "slide 3 text here now"]
    assert len(calls[0][1]["pictures"]) == 1 and calls[0][1]["figure_text"] == "Na+ K+" and not calls[1][1]["pictures"]
    assert "1 complex illustration" in out["check"]["summary"]


def test_a_label_under_the_chapter_badge_is_refused_and_stages_never_stack():
    """BMEN run 33dd7d21f830: stacked stage pictures were measured as overlapping, and 15 of 21 drawn beats became a
    page of text; the drawing's title sat under the video's chapter badge."""
    from pipeline import video_svg
    from pipeline.checks.layout import LayoutChecker
    code = video_svg.scene_code(2, 0, 3, 5.0)
    assert code.count("SS_FOCUS") == 1 and code.count("setAttribute('href'") == 2
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip("no browser")
        root, _ = svg_scene.clean(_svg('<text x="60" y="80" font-size="40">Ion Pumps</text>'), THEME)
        found, _ = svg_scene.measure(browser, root)
    assert any("chapter badge" in p for p in found["problems"])



def test_sections_are_drawn_together_and_only_refused_ones_again(monkeypatch):
    """A BMEN chapter took 15 minutes with sections drawn one after another."""
    import threading
    import time
    measured = iter([{"problems": ['a line crosses "Na+"'], "labels": [], "words": 4}] + [
        {"problems": [], "labels": [], "words": 4}] * 5)
    monkeypatch.setattr(svg_scene, "measure", lambda browser, root: (next(measured), b"png"))
    running, peak, lock = [0], [0], threading.Lock()

    def author(system, user, pictures=()):
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        time.sleep(0.05)
        with lock:
            running[0] -= 1
        return _svg(""), 0.01
    jobs = [svg_scene.Job(f"source {k}", "narration") for k in range(4)]
    scenes = svg_scene.draw_many(jobs, THEME, author, lambda s, u, png: (_review(4.8), 0.001), browser=None)
    assert peak[0] > 1                                            # the drawings were asked for at once
    assert [len(scene.attempts) for scene in scenes] == [2, 1, 1, 1] and all(s.chosen for s in scenes)


def test_a_beat_is_drawn_when_the_critic_scored_it_weak_or_it_is_an_icon():
    """Backprop run 1b8f2f13af16: equation cards scored 1 and 2 by the critic were not drawn, as they were not icons."""
    from pipeline import video_svg
    assert video_svg.weak({"scene": "visual equation,label", "visual": "drawn diagram", "quality": 2})
    assert not video_svg.weak({"scene": "semantic feedforward_net", "visual": "drawn diagram", "quality": 4})
    assert video_svg.weak({"scene": "icon and label", "visual": "icon"})                   # biology: no critic score
    assert not video_svg.weak({"scene": "section picture", "visual": "book figure", "quality": 1})
