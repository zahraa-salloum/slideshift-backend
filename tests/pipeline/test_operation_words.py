"""Row R116: a worked exercise read as bare equations failed every beat; code now names each step's operation."""
import json
from pathlib import Path

import pytest

from pipeline import operation_words as ow
from pipeline.checks import math_narration as mn

SCRIPT = json.loads((Path(__file__).parent / "fixtures" / "bare_equation_script.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("say, kind", [
    ("Substituting the values, [[a]]Z_1^(2) = (0.5 * 0.1) + (0.1 * 0.3) + 0.4 = 0.48.", "weighted_sum"),
    ("This yields [[a]]a₁⁽²⁾ = 1 / (1 + e^(-0.48)) = 0.6177.", "sigmoid"),
    ("Then [[a]](∂a_2^(2) / ∂Z_2^(2)) = (0.505) * (1 − 0.505) = 0.25.", "sigmoid_slope"),
    ("We have [[a]](∂Z_1^(3) / ∂a_2^(2)) = 0.3.", "partial"),
    ("Finally, we update the weight: [[a]]θ_22^(1) = 0.2 − (0.01 * 0.00219) = 0.199978.", "update"),
    ("We then compute [[a]]Error = (1/2) * (0.865 − 0.03)^2.", "error"),
    ("The distance is d = 12.", "generic"),
    ("The network has two hidden units.", ""),
])
def test_each_step_is_named_by_its_operation(say, kind):
    assert ow.operation(say) == kind


def test_the_failed_rerun_script_passes_once_its_bare_equations_are_explained():
    beats = [dict(b) for b in SCRIPT]
    failing_before = [n for n, b in enumerate(beats, 1) if mn.check(b["say"], [], explain=True)]
    changed = ow.explain_bare_equations(beats, mn.equation_dump)
    failing_after = [n for n, b in enumerate(beats, 1)
                     if mn.check(b["say"], [], explain=not mn.explains(b["explain"])) or mn.check(b["explain"], [], explain=True)]
    assert len(failing_before) == 16 and changed == failing_before and failing_after == []
    added = [beats[n - 1]["explain"] for n in changed]
    assert all(not any(ch.isdigit() for ch in text) for text in added)        # no numbers can be invented
    assert all(beats[n - 1]["explained_by"] == "code" for n in changed)


def test_a_beat_with_its_own_explanation_is_left_alone():
    beats = [{"section": 1, "say": "This yields a = 1 / (1 + e^(-0.48)) = 0.6177.", "explain": "The model's own words."}]
    assert ow.explain_bare_equations(beats, mn.equation_dump) == [] and beats[0]["explain"] == "The model's own words."
