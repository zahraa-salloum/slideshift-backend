"""The backprop exercise (EECE693) split in 3 parts: the backward pass parts keep the network, and the layer
notation of its derivatives is typeset (runs cf28a551126c and 3b88bf833fbd, 3 December 2026)."""
import re

from pipeline import board_math, network_scene


def claim(kind, statement):
    return {"kind": kind, "statement": statement, "sources": ["s1"], "section": 1}


FORWARD = {
    "c5": claim("relationship", "Z_1^(2) = (Θ_11^(1) * a_1^(1)) + (Θ_12^(1) * a_2^(1)) + a_0^(1)"),
    "c6": claim("calculation", "Z_1^(2) = (0.5 * 0.1) + (0.1 * 0.3) + 0.4 = 0.48"),
    "c7": claim("relationship", "Z_2^(2) = (Θ_21^(1) * a_1^(1)) + (Θ_22^(1) * a_2^(1)) + a_1^(1)"),
    "c8": claim("calculation", "Z_2^(2) = (0.62 * 0.1) + (0.2 * 0.3) - 0.1 = 0.022"),
    "c13": claim("relationship", "Z_1^(3) = (Θ_11^(2) * a_1^(2)) + (Θ_12^(2) * a_2^(2)) + a_0^(2)"),
    "c14": claim("calculation", "Z_1^(3) = (-0.2 * 0.6177) + (0.3 * 0.505) + (1.83 + 0) = 1.85796"),
}
BACKWARD = {
    "c1_2": claim("calculation", "(∂J / ∂a_1^(3)) = a_1^(3) - y = 0.865 - 0.03 = 0.835"),
    "c1_4": claim("calculation", "(∂Z_1^(3) / ∂a_2^(2)) = Θ_12^(2) = 0.3"),
}
LAST = {
    "s1c1": claim("calculation", "Compute the partial derivative as (∂ a₁⁽³⁾)/(∂ z₁⁽³⁾) = 0.116775"),
    "s2c2": claim("calculation", "Compute the numeric result 0.835 * 0.116775 * 0.505 = 0.049241"),
    "s2c4": claim("calculation", "Compute the updated parameter value 0.3 - 0.01(0.049241) = 0.30049"),
}


def test_a_backward_part_alone_has_no_network():
    assert network_scene.recognize({"approved": BACKWARD}) == {}


def test_a_backward_part_keeps_the_network_of_the_earlier_part():
    net = network_scene.recognize({"approved": BACKWARD}, FORWARD)
    assert net["sizes"] == [2, 2, 1]
    assert net["events"]["c1_2"]["action"] == "backward"
    assert {"edge": "L2:2-1"} in net["events"]["c1_4"]["path"]
    assert all(cid.startswith(network_scene.EARLIER) for cid in net["order"][:len(FORWARD)])


def test_a_derivative_given_by_its_value_and_a_worded_update_are_drawn():
    net = network_scene.recognize({"approved": LAST}, {**FORWARD, **BACKWARD})
    assert net["events"]["s1c1"]["action"] == "backward"
    update = net["events"]["s2c4"]
    assert update["action"] == "update" and update["edge"] == "L2:2-1" and update["old"] == 0.3


def test_layer_indices_and_derivatives_are_typeset():
    cases = {
        "(∂J / ∂a_1^(3)) = a_1^(3) - y": r"\frac{∂J}{∂a_{1}^{(3)}} = a_{1}^{(3)} - y",
        "(∂Z_1^(3) / ∂a_2^(2)) = Θ_12^(2) = 0.3": r"\frac{∂Z_{1}^{(3)}}{∂a_{2}^{(2)}} = Θ_{12}^{(2)} = 0.3",
    }
    for plain, latex in cases.items():
        assert board_math.to_latex(plain) == latex
        assert board_math.mathml(plain)
    unicode = board_math.to_latex("(∂ J)/(∂ θ₂₂⁽¹⁾) = 0.00219")
    assert "_{22}^{(1)}" in unicode and "⁽" not in unicode
    assert board_math.to_latex("y = e^(-x)") == "y = e^{-x}"            # a power keeps no brackets
    assert not re.search(r"\^\{\}", board_math.to_latex("Error = (1/2) * (a_1^(3) - y)^2"))


def test_forward_steps_written_as_sentences_still_give_the_network():
    worded = {  # run 7aec2cdef4b6: the formulas were withheld, the steps worded
        "c7": claim("calculation", "The numeric calculation for Z_1^(2) is (0.5 * 0.1) + (0.1 * 0.3) + 0.4 = 0.48."),
        "c9": claim("calculation", "The numeric calculation for Z_2^(2) is (0.62 * 0.1) + (0.2 * 0.3) - 0.1 = 0.022."),
        "c11": claim("calculation", "The numeric calculation for a_1^(2) is 1 / (1 + exp(-0.48)) = 0.6177."),
        "c13": claim("calculation", "The numeric calculation for a_2^(2) is 1 / (1 + exp(-0.022)) = 0.505."),
        "c15": claim("calculation", "The numeric calculation for Z_1^(3) is (-0.2 * 0.6177) + (0.3 * 0.505) + (1.83 + 0) = 1.85796."),
    }
    net = network_scene.recognize({"approved": worded})
    assert net["sizes"] == [2, 2, 1]
    assert net["events"]["c15"]["action"] == "forward" and net["events"]["c15"]["value"] == 1.85796
    assert network_scene._unworded("The numeric evaluation is a_2^(2) = 0.505") == "a_2^(2) = 0.505"


def test_the_network_is_never_redrawn_and_code_maths_in_a_drawing_is_refused():
    from pipeline import svg_scene, video_svg
    assert not video_svg.weak({"scene": "semantic feedforward_net", "quality": 2})
    assert video_svg.weak({"scene": "semantic feedforward_net", "quality": 2, "safe": True})
    found = {"labels": ["Z_1^(2) = 0.48", "1/(1 + e^(-0.48))", "(0.5 * 0.1) + 0.4", "Z₁⁽²⁾ = 0.48", "0.5 × 0.1"]}
    problems = [p for p in svg_scene.code_problems(found, "Z 0.48 0.5 0.1 0.4 1 e") if "maths written as code" in p]
    assert len(problems) == 1 and "Z_1^(2)" in problems[0] and "Z₁⁽²⁾ = 0.48\"" not in problems[0]


def test_maths_is_worked_by_code_and_never_drawn_but_chemistry_is():
    from pipeline import video_svg
    assert video_svg.has_equations("Z_1^(2) = (0.5 * 0.1) + (0.1 * 0.3) + 0.4\nStep 1")
    assert video_svg.has_equations("(∂J / ∂a_1^(3)) = a_1^(3) - y")
    assert not video_svg.has_equations("CO₂ leaves the cell\nNa⁺ moves in through the channel")


def test_a_value_rounded_right_is_not_corrected():
    from pipeline.video_plan import rounded_right
    # The lecture rounds: these are right to the decimals it prints (run ea36e814d2e9 "corrected" them).
    assert rounded_right("0.505", "1 / (1 + exp(-0.022))")
    assert rounded_right("0.25", "0.505 * (1 - 0.505)")
    assert rounded_right("0.199978", "0.2 - (0.01 * 0.00219)")
    # The two real slips of the exercise: the missing square, and the update added instead of subtracted.
    assert not rounded_right("0.4175", "(1/2) * (0.865 - 0.03)^2")
    assert not rounded_right("0.30049", "0.3 - 0.01 * 0.049241")


def test_a_given_has_its_name_and_a_derivative_label_has_no_code():
    net = {"numbers": [0.835, 0.03], "sizes": [2, 2, 1]}
    kept = network_scene.givens_of(net, {"approved": {}}, ["0.835", "y = 0.03", "sigmoid", "x = 9.9"])
    assert kept == ["y = 0.03", "sigmoid"]          # a bare number and an unapproved value are left out
    assert network_scene._pretty("(∂J)/(∂θ_22^(1))") == "∂J/∂θ₂₂⁽¹⁾"
    from pipeline.board_math import readable
    assert readable("What is the new value of \Theta_21^(2)?") == "What is the new value of Θ₂₁⁽²⁾?"
    assert readable("0.2 - (0.01 * 0.00219)") == "0.2 - (0.01 × 0.00219)"
