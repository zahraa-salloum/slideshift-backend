"""Phase 5 gate: the backpropagation video shows its own 2-2-1 network, and wrong directions and orders are rejected."""
import copy
import json
from pathlib import Path

from pipeline import network_scene as ns, semantic_scenes

DATA = json.loads((Path(__file__).parent / "fixtures" / "backprop_review.json").read_text(encoding="utf-8"))


def _net():
    return ns.recognize(DATA)


def _scenes(net):
    return [s for b in DATA["beats"] if (s := ns.plan(net, b, {}, DATA, lambda pattern, clip: None))]


def test_the_network_is_rebuilt_from_the_sheets_formulas_and_values():
    net = _net()
    assert net["sizes"] == [2, 2, 1]
    assert net["weights"] == {"L1:1-1": 0.5, "L1:2-1": 0.1, "L1:1-2": 0.62, "L1:2-2": 0.2, "L2:1-1": -0.2, "L2:2-1": 0.3}
    assert net["values"]["L2N1"] == 0.48 and net["values"]["L2N1a"] == 0.6177 and net["values"]["L2N2a"] == 0.505
    # the two sheet errors are drawn with their recomputed values, and the printed ones are kept for the note
    assert net["values"]["error"] == 0.3486125 and net["updates"]["L2:2-1"] == 0.29950759
    assert net["printed"] == {"c6_2": "0.4175", "c8_2": "0.30049"}
    # Θ21⁽²⁾ would enter a second output node that does not exist; the derivative names the real weight
    assert any(f["kind"] == "notation" and "L2:2-1" in f["detail"] for f in net["findings"])


def test_every_beat_of_the_backprop_video_shows_the_network_and_passes_the_five_checks():
    net = _net()
    scenes = _scenes(net)
    assert len(scenes) == len(DATA["beats"]) == 8
    assert ns.validate(net, scenes) == [[] for _ in scenes]
    actions = [e["action"] for s in scenes for e in s["events"]]
    assert actions.index("forward") < actions.index("error") < actions.index("backward") < actions.index("update")
    assert semantic_scenes.source_system({}, DATA)["system"] == ns.NETWORK
    code = semantic_scenes.render("Forward pass", scenes[3])
    assert "SS_SEMANTIC" in code and '"feedforward_net"' in code


def _problems(mutate):
    net = _net()
    scenes = copy.deepcopy(_scenes(net))
    mutate(scenes)
    return [p for ps in ns.validate(net, scenes) for p in ps]


def _first(scenes, action):
    return next(e for s in scenes for e in s["events"] if e["action"] == action and e.get("value") is not None
                or e["action"] == action == "backward")


def test_a_gradient_drawn_forward_is_rejected():
    def reverse(scenes):
        event = next(e for s in scenes for e in s["events"] if e["action"] == "backward" and len(e["path"]) == 3)
        event["path"].reverse()                         # hidden node -> weight -> output: a gradient moving forward
    assert any(p.startswith("direction") for p in _problems(reverse))


def test_a_forward_weight_into_the_wrong_node_is_rejected():
    def wrong(scenes):
        _first(scenes, "forward")["edges"] = ["L1:1-2", "L1:2-2"]   # weights of the other hidden node
    assert any(p.startswith("direction") for p in _problems(wrong))


def test_backward_before_the_error_is_rejected():
    def early(scenes):
        backward = next(s for s in scenes if any(e["action"] == "backward" for e in s["events"]))
        scenes.remove(backward)
        scenes.insert(3, backward)                      # gradients before the forward pass and the error
    assert any(p.startswith("order") for p in _problems(early))


def test_the_output_before_the_hidden_layer_is_rejected():
    def early(scenes):
        output = next(s for s in scenes if any(e.get("node") == "L3N1" and e["action"] == "forward" for e in s["events"]))
        scenes.remove(output)
        scenes.insert(0, output)
    assert any(p.startswith("order") for p in _problems(early))


def test_an_invented_number_a_missing_node_and_a_wrong_sum_are_rejected():
    def invent(scenes):
        _first(scenes, "update")["value"] = 0.7777
    def missing(scenes):
        _first(scenes, "forward")["node"] = "L2N3"
    def wrong_sum(scenes):
        event = _first(scenes, "forward")
        event["value"] = 0.5                            # an approved number, but not what the weights give
    assert any(p.startswith("labels") for p in _problems(invent))
    assert any(p.startswith("structure") for p in _problems(missing))
    assert any(p.startswith("values") for p in _problems(wrong_sum))


def test_text_that_is_not_a_network_is_not_drawn_as_one():
    review = {"approved": {"c1": {"statement": "Pooling reduces the spatial size.", "kind": "fact", "sources": ["p1e1"]},
                           "c2": {"statement": "Z = 0.3 * 0.5 + 0.33 = 0.48", "kind": "calculation", "sources": ["p1e1"]}}}
    assert ns.recognize(review) == {}


def test_a_plan_that_states_only_worked_calculations_gives_the_same_network():
    """Run ccfa49633080 stated 'Z_1^(2) = (0.5 * 0.1) + (0.1 * 0.3) + 0.4 = 0.48' and no formula with Θ."""
    review = json.loads((Path(__file__).parent / "fixtures" / "backprop_review_calculations.json").read_text(encoding="utf-8"))
    net = ns.recognize(review)
    assert net["sizes"] == [2, 2, 1] and net["weights"] == _net()["weights"]
    assert net["updates"] == {"L1:2-2": 0.199978, "L2:2-1": 0.29950759}
    # 'Θ13(2) = 0.3 - ...' names no weight of the network; the gradient worked out before it does
    assert any("Θ13(2)" in f["detail"] for f in net["findings"])


def test_products_that_are_not_the_nodes_values_are_not_drawn_as_a_network():
    review = json.loads((Path(__file__).parent / "fixtures" / "backprop_review_calculations.json").read_text(encoding="utf-8"))
    claim = review["approved"]["c7"]                    # Z_1^(3) = (-0.2 * 0.6177) + (0.3 * 0.505) + 1.83
    claim["statement"] = claim["statement"].replace("0.6177", "0.7")
    assert ns.recognize(review) == {}


def test_escaped_letters_and_a_missing_output_formula_still_give_the_network():
    """Run d107ecb8c28a: Greek letters arrived as escape codes written as text (row R118), and the output's formula
    Z_1^(3) was not approved. The network is the same, and every beat is drawn: a node no beat computes is a given."""
    review = json.loads((Path(__file__).parent / "fixtures" / "backprop_review_escaped.json").read_text(encoding="utf-8"))
    net = ns.recognize(review)
    assert net["sizes"] == [2, 2, 1] and net["updates"] == {"L1:2-2": 0.199978, "L2:2-1": 0.29950759}
    assert any(f["kind"] == "structure" and "Layer 3" in f["detail"] for f in net["findings"])
    scenes = [s for b in review["beats"] if (s := ns.plan(net, b, {}, review, lambda pattern, clip: None))]
    # The output is computed by no beat, so the source's value is a given and the error scene is drawn.
    assert ns.validate(net, scenes) == [[] for _ in scenes]


def test_escape_codes_written_as_text_are_decoded():
    from pipeline import replies
    code = chr(92) + "u0398"
    assert replies.unescape_literal({"title": f"Update {code}_21^(2)", "n": [f"{code}"], "k": 1}) == \
        {"title": "Update Θ_21^(2)", "n": ["Θ"], "k": 1}


def test_a_step_the_script_skipped_is_a_given_but_a_step_taught_later_is_out_of_order():
    """Run 5aac0ee26077 never taught hidden node 2, and its later beats were refused, so the video showed plain text."""
    net = _net()
    scenes = _scenes(net)
    skipped = [dict(s, events=[e for e in s["events"] if e.get("node") not in ("L2N2",)]) for s in scenes]
    assert all(not p for p in ns.validate(net, skipped))
    moved = copy.deepcopy(scenes)
    output = next(s for s in moved if any(e.get("node") == "L3N1" and e["action"] == "forward" for e in s["events"]))
    moved.remove(output)
    moved.insert(0, output)
    assert any(p.startswith("order") for ps in ns.validate(net, moved) for p in ps)


def test_the_renderers_own_words_are_not_invented_text_but_their_numbers_are_checked():
    """Run 5aac0ee26077: 'Forward pass: weighted sum into this node' was judged added text, and the network beat was
    replaced by plain book lines."""
    from pipeline.checks import animation

    def found(role, text):
        probe = {"defined": ["m1"], "frames": [{"beat": 0, "t": 1.0, "objects": [
            {"kind": "text", "textual": True, "text": text, "role": role, "box": [0, 0, 10, 10], "colors": []}]}]}
        return {f["kind"] for f in animation.check_frames(probe, {0}, ["Z = (0.5 * 0.1) + 0.4 = 0.48"], 0.8, set(),
                                                           coded=set())[0]}
    assert "added_text" not in found("ui", "Forward pass: weighted sum into this node = 0.48")
    assert "added_text" in found("", "Forward pass: weighted sum into this node = 0.48")
    assert "number" in found("ui", "Forward pass: weighted sum into this node = 0.77")


def test_symbols_spelled_as_words_and_a_sentence_full_stop_give_the_same_network():
    """Run 8c86f68bca6f wrote 'Compute Z_1^(2) = (Theta_11^(1) * a_1^(1)) + ... = 0.48.' and 'partial J / partial a'."""
    review = json.loads((Path(__file__).parent / "fixtures" / "backprop_review_spelled.json").read_text(encoding="utf-8"))
    net = ns.recognize(review)
    assert net["sizes"] == [2, 2, 1] and net["weights"] == _net()["weights"]
    assert net["values"]["L2N1"] == 0.48 and net["values"]["error"] == 0.3486125
    assert ns.normal("partial J / partial Theta_21^(2), alpha") == "∂ J / ∂ Θ21(2), α"


def test_a_worked_step_labelled_as_a_relationship_still_gives_the_weights():
    """Run 32984bad8051 labelled 'Z_1^(2) = ... = (0.5 * 0.1) + (0.1 * 0.3) + 0.4 = 0.48' a relationship."""
    review = json.loads((Path(__file__).parent / "fixtures" / "backprop_review_labelled.json").read_text(encoding="utf-8"))
    net = ns.recognize(review)
    assert net["weights"] == _net()["weights"] and net["values"]["L1N1"] == 0.1 and net["values"]["L2N1"] == 0.48


def test_an_update_drawn_on_a_weight_with_another_value_is_rejected():
    """Run e0ede4d084e0 put 'Θ13(2) = 0.3 - ...' on weight L1:2-2, whose value is 0.2."""
    def wrong(scenes):
        _first(scenes, "update")["edge"] = "L1:2-1"           # weight 0.1, the update starts from 0.2
    assert any(p.startswith("values: weight") for p in _problems(wrong))


def test_the_weight_the_sheet_misnames_carries_both_names():
    """The sheet updates 'Θ21(2)'; by its own formula Z1(3) = Θ11(2) a1(2) + Θ12(2) a2(2) that weight is Θ12(2)."""
    net = _net()
    assert net["sheet_names"] == {"L2:2-1": "Θ21(2)"}
    scene = next(s for s in _scenes(net) if any(e["action"] == "update" and e["edge"] == "L2:2-1" for e in s["events"]))
    assert scene["sheet_names"]["L2:2-1"] == "Θ21(2)"
    assert "sheet_names" in semantic_scenes.render("Update", scene)
