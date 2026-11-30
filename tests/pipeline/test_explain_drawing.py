"""Explain with an animation: the model's drawing of a slide's concept, checked and laid out by code."""
from pipeline import explain_drawing as d

TREE = {"kind": "tree", "root": "a",
        "nodes": [{"id": "a", "label": "Outlook?"}, {"id": "b", "label": "Humidity?"}, {"id": "c", "label": "Yes", "leaf": True},
                  {"id": "e", "label": "No", "leaf": True}, {"id": "f", "label": "Yes", "leaf": True}],
        "edges": [["a", "b", "Sunny"], ["a", "c", "Overcast"], ["b", "e", "High"], ["b", "f", "Normal"]]}


def test_a_tree_is_drawn_from_the_root_down():
    structure, findings = d.check(TREE, "Decision trees split on attributes")
    assert findings == []
    drawing = d.layout(structure)
    times = {n["label"]: n["at"] for n in drawing["nodes"]}
    assert times["Outlook?"] < times["Humidity?"]                    # the root first
    root = next(n for n in drawing["nodes"] if n["label"] == "Outlook?")
    assert all(n["y"] > root["y"] for n in drawing["nodes"] if n is not root)
    for edge in drawing["edges"]:                                    # an edge appears with the node it leads to
        assert edge["at"] in {n["at"] for n in drawing["nodes"]}
    page = d.html(drawing)
    assert page.count('class="drw-edge build"') == 4 and 'data-role="figure"' in page


def test_a_second_parent_and_numbers_not_on_the_slide_are_refused():
    bad = {**TREE, "nodes": TREE["nodes"] + [{"id": "g", "label": "Gain 0.94"}], "edges": TREE["edges"] + [["c", "b", ""], ["a", "g", ""]]}
    structure, findings = d.check(bad, "Decision trees split on attributes")
    assert any("two parents" in f for f in findings)
    assert any("0.94" in f for f in findings)
    assert all("0.94" not in n["label"] for n in structure["nodes"])


def test_layers_and_unusable_replies():
    structure, _ = d.check({"kind": "layers", "layers": [{"label": "Input", "size": 3}, {"label": "Output", "size": 2}]}, "")
    drawing = d.layout(structure)
    assert len(drawing["edges"]) == 1 and len(drawing["edges"][0]["lines"]) == 6
    assert d.check({"kind": "poem"}, "")[0] is None
    assert d.check({"kind": "tree", "nodes": [{"id": "a", "label": "x"}]}, "")[0] is None


def test_labels_are_escaped():
    tree = {**TREE, "nodes": [{**TREE["nodes"][0], "label": "<b>x</b>"}] + TREE["nodes"][1:]}
    structure, _ = d.check(tree, "")
    assert "<b>" not in d.html(d.layout(structure))
