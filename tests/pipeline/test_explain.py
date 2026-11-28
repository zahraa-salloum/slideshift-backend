"""Explain with an animation (explain.py): the model gives a structure, code checks it, lays it out with no
limit on items, runs searches, and draws it. No test calls a real model or the real renderer."""
import io

import pytest
from PIL import Image

from app.services import editor_figures
from pipeline import animate, edits, explain, export

from .test_edits import finished_run, page

SLIDE = "Depth-First Search. Strategy: expand a deepest node first. Implementation: Fringe is a LIFO stack. S a b c d G"


def _overlaps(boxes):
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            if a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]:
                return (a["id"], b["id"])
    return None


@pytest.mark.parametrize("style", ["cards", "steps", "bullets"])
def test_any_number_of_items_fits_the_frame_without_overlap(style):
    items = [{"title": f"Point number {k}", "body": "a short explanation of this point"} for k in range(12)]
    els, _ = explain.compile_scene({"visual": {"kind": "list", "style": style, "items": items}})
    boxes = [e for e in els if e["kind"] == "box"]
    assert len(boxes) == 12                       # nothing refused or dropped for being too many
    x0, y0, x1, y1 = explain.FULL
    assert all(b["x"] >= x0 - 1 and b["y"] >= y0 - 1 and b["x"] + b["w"] <= x1 + 1 and b["y"] + b["h"] <= y1 + 1 for b in boxes)
    assert _overlaps(boxes) is None
    assert min(b["titleSize"] for b in boxes) >= 18


def test_a_long_word_shrinks_the_title_only():
    items = [{"title": "Action/Decision-making", "body": "Takes steps to change state"}, {"title": "Autonomy", "body": "Operates"}]
    els, _ = explain.compile_scene({"visual": {"kind": "list", "style": "cards", "items": items}})
    box = els[0]
    assert box["bodySize"] >= 18 and "/​" in box["title"]       # it may wrap after the slash


def test_the_search_order_is_computed_by_code():
    adj = {"S": ["d", "e", "p"], "d": ["b", "c"], "e": ["h", "r"], "c": ["a"], "r": ["f"], "f": ["G"], "p": ["q"]}
    dfs = [s["node"] for s in explain.search("dfs", "S", "G", adj, {}, True)]
    bfs = [s["node"] for s in explain.search("bfs", "S", "G", adj, {}, True)]
    assert dfs == ["S", "d", "b", "c", "a", "e", "h", "r", "f", "G"]
    assert bfs == ["S", "d", "e", "p", "b", "c", "h", "r", "q", "a", "f", "G"]
    cost = {("S", "a"): 1.0, ("S", "b"): 5.0, ("a", "G"): 10.0, ("b", "G"): 1.0}
    ucs = explain.search("ucs", "S", "G", {"S": ["a", "b"], "a": ["G"], "b": ["G"]}, cost, False)
    assert [s["node"] for s in ucs] == ["S", "a", "b", "G"] and ucs[-1]["g"] == 6.0


def test_the_checks_refuse_what_is_not_on_the_slide():
    bad = {"visual": {"kind": "tree", "root": "S", "goal": "G", "run": "dfs",
                      "nodes": [{"id": "S", "label": "S"}, {"id": "x", "label": "Arad"}, {"id": "G", "label": "G"}],
                      "edges": [["S", "x"], ["S", "G"], ["x", "G"], ["S", "zz"]]}}
    found = " | ".join(explain.check(bad, SLIDE))
    assert "Arad" in found and "two parents" in found and "both ends must be node ids" in found
    numbers = {"visual": {"kind": "chart", "bars": [{"label": "Fringe", "value": "12"}, {"label": "Stack", "value": "3"}]}}
    assert any("not on the slide" in f for f in explain.check(numbers, SLIDE))
    good = {"visual": {"kind": "list", "style": "cards", "items": [{"title": "Strategy", "body": "expand a deepest node first"},
                                                                   {"title": "Implementation", "body": "Fringe is a LIFO stack"}]}}
    assert explain.check(good, SLIDE) == []


def _gif(frames=3):
    shots = [Image.new("RGB", (64, 36), c) for c in ("white", "#cccccc", "#840031")[:frames]]
    out = io.BytesIO()
    shots[0].save(out, "GIF", save_all=True, append_images=shots[1:], duration=100, loop=0)
    return out.getvalue()


def test_the_lecturer_explains_a_slide_and_chooses_it(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture")

    def fake_render(job):                     # the renderer is Node and a browser: not in the tests
        for still in job.get("stills") or []:
            Image.new("RGB", (64, 36), "white").save(still["out"])
        if job.get("gif"):
            with open(job["gif"]["out"], "wb") as f:
                f.write(_gif())
    monkeypatch.setattr(explain, "render", fake_render)
    before = page(run_id, 2)
    run = edits.add(run_id, {"action": "slide_explain", "slide": 2, "repeat": 1})
    made = next(a for a in run["edits"] if a.get("explain"))
    assert made["image"].endswith(".gif") and made["animated"] and made["visual"] == "list"
    assert page(run_id, 2) == before                                   # nothing moves until it is shown
    figure = next(f for f in editor_figures.figure_state(run)[0] if f.id == made["figure"])
    assert not any(v.explained for v in figure.versions)              # not a picture version: it is the slide
    edits.add(run_id, {"action": "explain_show", "slide": 2, "image": made["image"], "repeat": 1})
    html = page(run_id, 2)
    assert "data:image/gif;base64," in html and 'class="ai-image"' in html     # planned by the model: marked AI
    assert "<li" not in html.split("<body>", 1)[1]                      # the slide's points are in the animation
    edits.undo(run_id, 1)                                               # Discard: the slide as it was
    edits.undo(run_id, 1)
    assert page(run_id, 2) == before


def test_a_lecture_is_refused_for_now(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="lesson", figure="picture")
    with pytest.raises(edits.EditError, match="slides for now"):
        edits.add(run_id, {"action": "slide_explain", "slide": 2, "repeat": 1})


def test_a_pdf_prints_the_last_frame_the_complete_picture():
    import base64
    html = f'<img src="data:image/gif;base64,{base64.b64encode(_gif()).decode()}">'
    png = base64.b64decode(export.still_page(html).split(",", 1)[1].split('"')[0])
    assert Image.open(io.BytesIO(png)).convert("RGB").getpixel((5, 5)) == (0x84, 0x00, 0x31)
    assert animate.is_animation(_gif())


@pytest.mark.parametrize("n", range(2, 8))
def test_ideas_in_order_climb_a_staircase_without_overlap(n):
    items = [{"title": f"Stage {k}", "body": "what changes at this stage of the story"} for k in range(n)]
    els, walk = explain.compile_scene({"visual": {"kind": "list", "style": "steps", "items": items}})
    boxes = [e for e in els if e["kind"] == "box"]
    assert len(boxes) == n and len(walk) == n and any(e["kind"] == "pillar" for e in els)
    assert all(boxes[k + 1]["y"] < boxes[k]["y"] for k in range(n - 1))       # each step higher
    assert _overlaps(boxes) is None and min(b["titleSize"] for b in boxes) >= 22
    x0, y0, x1, y1 = explain.FULL
    assert all(b["y"] >= y0 and b["y"] + b["h"] <= y1 for b in boxes)


@pytest.mark.parametrize("n", range(2, 9))
def test_parts_of_one_idea_go_around_it_without_overlap(n):
    items = [{"title": f"Part {k} needs", "body": "a short sentence about this part"} for k in range(n)]
    els, walk = explain.compile_scene({"title": "The Need for Agents", "visual": {"kind": "map", "center": "Agents", "items": items}})
    boxes = [e for e in els if e["kind"] == "box"]
    assert len(boxes) == n + 1 and len(walk) == n and _overlaps(boxes) is None
    x0, y0, x1, y1 = explain.FULL
    assert all(b["x"] >= x0 - 1 and b["x"] + b["w"] <= x1 + 1 and b["y"] >= y0 - 1 and b["y"] + b["h"] <= y1 + 1 for b in boxes)


def test_cards_of_a_slide_are_drawn_around_its_title():
    items = [{"title": t, "body": "x"} for t in ("Business Needs", "Developer Needs", "User Needs")]
    els, _ = explain.compile_scene({"title": "The Need for Agents", "visual": {"kind": "list", "style": "cards", "items": items}})
    centre = next(e for e in els if e["id"] == "ctr")
    assert centre["title"] == "The Need for Agents" and centre.get("strong")


def test_a_note_that_repeats_the_title_is_refused_and_never_drawn():
    material = "From Static Code to Intelligent Agents Static Code Intelligent Agents"
    spec = {"visual": {"kind": "progression", "items": [{"title": "Static Code"}, {"title": "Intelligent Agents"}]},
            "notes": [{"text": "From Static Code to Intelligent Agents"}]}
    assert any("repeats the slide title" in f for f in explain.check(spec, material, "From Static Code to Intelligent Agents"))
    els, _ = explain.compile_scene({**spec, "title": "From Static Code to Intelligent Agents"})
    assert not any(e["id"].startswith("nt") for e in els)
    assert "map: give its center" in " ".join(explain.check({"visual": {"kind": "map", "items": [{"title": "Static Code"}] * 2}}, material))


def test_a_short_label_may_name_the_point_but_a_body_may_not_add():
    material = "The nucleus is about 10 to the minus 14 m across. Atom is about 10 to the minus 10 m across."
    ok = {"visual": {"kind": "list", "style": "cards", "items": [{"title": "Atom size", "body": "Atom is about 10 m across"},
                                                                  {"title": "Size", "body": "The nucleus is about 14 m across"}]}}
    assert explain.check(ok, material) == []
    bad = {"visual": {"kind": "list", "style": "cards", "items": [{"title": "Atom weight", "body": "Atom is heavy"},
                                                                   {"title": "Size", "body": "Atom size is tiny"}]}}
    found = " | ".join(explain.check(bad, material))
    assert "'Atom weight'" in found and "item 1 body" in found and "item 2 body" in found


def test_a_full_slide_is_never_drawn_as_tiny_boxes():
    class Slide:
        title = "Atoms"

        def source_texts(self, notes):
            return [f"Point {k} about the nucleus" for k in range(20)]
    with pytest.raises(explain.ExplainError, match="too much for one animation"):
        explain.readable_fallback(Slide(), "", ["item 1: 'Atom size' is not on the slide."])
