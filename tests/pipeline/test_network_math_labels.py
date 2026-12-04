"""The network scene's Given box, goal and backward step names are typeset as maths and kept inside their box
(Razan, backprop part 3, 4 December 2026: "(∂ J)/(∂ a₁⁽²⁾) = 0.835" was plain text running outside the box)."""
from __future__ import annotations

from pathlib import Path

from pipeline import semantic_scenes


def test_a_derivative_given_is_typeset_as_a_fraction():
    mml = semantic_scenes.typeset("(∂ J)/(∂ a₁⁽²⁾) = 0.835")
    assert "<mfrac>" in mml and "<msubsup>" in mml


def test_a_goal_and_a_step_name_are_typeset():
    assert "<msubsup>" in semantic_scenes.typeset("Θ₂₁⁽²⁾")
    assert "<mfrac>" in semantic_scenes.typeset("∂J/∂Θ₂₁⁽²⁾")


def test_a_given_in_words_stays_text():
    """"activation = sigmoid" would be typeset as a row of italic letters."""
    assert semantic_scenes.typeset("activation = sigmoid") == ""
    assert semantic_scenes.typeset("actual output = 0.03") == ""


def test_the_renderer_receives_the_maths_and_fits_it_to_the_box():
    js = (Path(semantic_scenes.__file__).parent / "video_assets" / "papermorph" / "semantic.js").read_text(
        encoding="utf-8")
    assert "givens_math" in js and "goal_math" in js and "name_math" in js
    assert "fitLine" in js and "box.setAttribute('height'" in js
