"""Contained generation fixes before phase 2 of VIDEO_QUALITY_PLAN (rows R95 to R99)."""
from pipeline import video, video_plan as vp


def _claim(cid="s6c3", statement="Θ_21^(2) = 0.3 - 0.01(0.049241) = 0.30049"):
    return vp.Claim(id=cid, statement=statement, kind="calculation", sources=["p5e1"])


SOURCE = {"p5e1": {"text": "Θ₁₃⁽²⁾ = Θ₁₃⁽²⁾ - α (∂ J)/(∂ Θ₁₃⁽²⁾) = 0.3 - 0.01(0.049241) = 0.30049", "labels": []}}


def test_a_detected_worksheet_error_becomes_a_correction_not_a_deletion():
    """Backpropagation sheet: 0.3 − 0.01 × 0.049241 is printed as 0.30049. The review recomputes 0.299508; the
    claim is kept as a correction the video must state (row R95)."""
    verdict = vp.Verdict(id="s6c3", verdict="source_conflict", printed="0.30049",
                         reason="The worksheet adds instead of subtracting.",
                         calculation=vp.Calculation(expression="0.3 - 0.01 * 0.049241", result="0.299508"))
    accepted, problem = vp.check_claim(_claim(), 6, SOURCE, verdict)
    assert problem == "" and accepted["correction"] == {
        "printed": "0.30049", "correct": "0.299508", "expression": "0.3 - 0.01 * 0.049241",
        "reason": "The worksheet adds instead of subtracting."}


def test_a_wrong_correction_is_still_withheld():
    verdict = vp.Verdict(id="s6c3", verdict="source_conflict", printed="0.30049", reason="Recomputed.",
                         calculation=vp.Calculation(expression="0.3 - 0.01 * 0.049241", result="0.31"))
    accepted, problem = vp.check_claim(_claim(), 6, SOURCE, verdict)
    assert accepted is None and "does not follow" in problem


def test_a_correction_may_not_bring_numbers_from_nowhere():
    verdict = vp.Verdict(id="s6c3", verdict="source_conflict", printed="0.30049", reason="Recomputed.",
                         calculation=vp.Calculation(expression="0.3 - 0.02 * 0.049241", result="0.299015"))
    accepted, problem = vp.check_claim(_claim(), 6, SOURCE, verdict)
    assert accepted is None and "absent from the chapter" in problem


def test_sigmoid_and_exponential_steps_can_be_checked():
    """σ(0.48) = 0.6177 was withheld as 'could not be independently evaluated' (row R96)."""
    assert round(vp._value("σ(0.48)"), 4) == 0.6177
    assert round(vp._value("1 / (1 + e^(-0.022))"), 4) == 0.5055
    assert round(vp._value("(1/2) * (0.865 - 0.03)^2"), 4) == 0.3486
    assert vp._value("__import__('os')") is None and vp._value("x + 1") is None


def test_a_generated_picture_still_scoring_below_three_shows_the_source_instead():
    """Four backpropagation beats kept AI pictures of the wrong network after scoring 1 or 2 of 5 (row R97)."""
    scenes = {3: {"visual": "AI image", "quality": 2}, 4: {"visual": "book figure", "quality": 1},
              5: {"visual": "AI image", "quality": 3}}
    fallbacks = {3: "picture code", 4: "figure code", 5: "picture code"}
    record = {"ai_images": [{"beat": 3}, {"beat": 5}]}
    replaced = video.floor_pictures([3, 4, 5], scenes, fallbacks, {3: "safe3", 4: "safe4", 5: "safe5"}, record)
    assert replaced == {3} and fallbacks[3] == "safe3" and scenes[3]["low_score_replaced"]
    assert fallbacks[4] == "figure code" and fallbacks[5] == "picture code"     # a book figure, or a passing score
    assert record["ai_images"] == [{"beat": 5}]


def test_credit_lines_are_never_narrated():
    """CNN chapter 3 was one beat reading 'Figure copyright Alex Krizhevsky…' (row R99)."""
    reply = ('{"beats": [{"section": 1, "say": "Welcome to classic CNN architectures. Figure copyright Alex Krizhevsky, '
             'Ilya Sutskever, and Geoffrey Hinton, 2012."}, {"section": 1, "say": "Image courtesy of Stanford."},'
             ' {"section": 1, "say": "AlexNet stacks five convolution layers."}]}')
    beats, problems = video.parse_script(reply, 1)
    assert not problems and [b["say"] for b in beats] == ["Welcome to classic CNN architectures.",
                                                         "AlexNet stacks five convolution layers."]


def test_credit_lines_do_not_reach_the_source_review():
    assert vp.without_credits("AlexNet has 8 layers.\nFigure copyright A. Krizhevsky, 2012.") == "AlexNet has 8 layers."


def test_an_indexed_formula_printed_in_the_source_is_found():
    """Every indexed formula of the backpropagation sheet (Θ_11^(1), Z_1^(3)) was withheld as 'not in matching
    form' although the sheet prints it as written (row R101)."""
    line = "Step 1: Compute Z_1^(2) | Z_1^(2) = (Θ_11^(1) * a_1^(1)) + (Θ_12^(1) * a_2^(1)) + a_0^(1) | = 0.48"
    assert vp.source_relationship("Z_1^(2) = (Θ_11^(1) * a_1^(1)) + (Θ_12^(1) * a_2^(1)) + a_0^(1)", [line])
    assert vp.source_relationship("Z₁⁽²⁾ = (Θ₁₁⁽¹⁾ * a₁⁽¹⁾) + (Θ₁₂⁽¹⁾ * a₂⁽¹⁾) + a₀⁽¹⁾", [line])
    assert not vp.source_relationship("Z_1^(2) = (Θ_11^(1) * a_2^(1)) + a_0^(1)", [line])


def test_a_correction_written_with_a_decimal_matches_the_printed_fraction():
    """The sheet writes (1/2); Gemini recomputed with 0.5. Same value, so the correction stands (row R95)."""
    source = {"p3e1": {"text": "Error = (1/2) (a_1^(3) - y)^2 = (1/2) (0.865 - 0.03) = 0.4175", "labels": []}}
    claim = vp.Claim(id="c5_6", statement="The error evaluates to 0.4175 using (1 / 2) (0.865 − 0.03)^2.",
                     kind="calculation", sources=["p3e1"])
    verdict = vp.Verdict(id="c5_6", verdict="source_conflict", reason="The square is missing.",
                         calculation=vp.Calculation(expression="0.5 * (0.865 - 0.03)^2", result="0.3486"))
    accepted, problem = vp.check_claim(claim, 5, source, verdict)
    assert problem == "" and accepted["correction"]["printed"] == "0.4175" and accepted["correction"]["correct"] == "0.3486"


def test_a_correction_that_swaps_an_input_waits_for_the_lecturer():
    """A rerun recomputed the weight with a_1^(2) = 0.6177 instead of the printed a_2^(2) = 0.505: a reading of
    the notation, not an arithmetic slip. Two runs gave two different 'corrections'."""
    source = {"p2e1": {"text": "a_1^(2) = 0.6177 a_2^(2) = 0.505", "labels": []},
              "p5e1": {"text": "= 0.835 * 0.116775 * 0.505 = 0.049241 ... = 0.3 - 0.01(0.049241) = 0.30049", "labels": []}}
    claim = vp.Claim(id="c9_2", statement="Updated Θ_21^(2) evaluates to 0.30049.", kind="calculation", sources=["p5e1"])
    verdict = vp.Verdict(id="c9_2", verdict="source_conflict", reason="Wrong derivative.",
                         calculation=vp.Calculation(expression="0.3 - 0.01 * (0.835 * 0.116775 * 0.6177)", result="0.299398"))
    accepted, problem = vp.check_claim(claim, 9, source, verdict)
    assert accepted is None and "lecturer must review" in problem


def test_a_formula_that_shortens_a_printed_chain_is_found():
    """The sheet prints '(∂J / ∂a_1^(3)) = (∂ / ∂a_1^(3)) ((1/2)(a_1^(3) − y)^2) = a_1^(3) − y' over several lines
    under a step heading; the claim '∂J / ∂a_1^(3) = a_1^(3) − y' is that chain's first and last parts."""
    text = ("Step 1: Compute (∂J / ∂a_1^(3))\n(∂J / ∂a_1^(3)) = (∂ / ∂a_1^(3)) ((1 / 2) (a_1^(3) − y)^2)\n"
            "= a_1^(3) − y\n= 0.865 − 0.03\n= 0.835\nStep 2: Compute (∂a_1^(3) / ∂Z_1^(3))")
    assert vp.source_relationship("∂J / ∂a_1^(3) = a_1^(3) − y", [text])
    assert vp.source_relationship("Θ_22^(1) = Θ_22^(1) − α (∂J / ∂θ_22^(1))", ["θ₂₂⁽¹⁾ = θ₂₂⁽¹⁾ − α (∂ J)/(∂ θ₂₂⁽¹⁾)"])
    assert not vp.source_relationship("∂J / ∂a_1^(3) = a_1^(3) + y", [text])


def test_a_result_cut_after_its_last_digit_is_accepted():
    """Gemini wrote σ(0.022) = 0.5054997 (the value is 0.50549978…): truncated, not rounded, and still right."""
    calc = vp.Calculation(expression="1 / (1 + exp(-0.022))", result="0.5054997")
    assert vp._arithmetic_problem(calc, ["0.022"]) == ""
    assert vp._arithmetic_problem(vp.Calculation(expression="1 / (1 + exp(-0.022))", result="0.5052"), ["0.022"])


def test_a_reordered_formula_is_equal_by_sympy_and_a_changed_one_is_not():
    """Phase 3: paraphrased formulas are compared as maths (math_semantics, shared with the slides' academic
    verification), after the left sides match as written."""
    src = ["Z_1^(2) = (Θ_11^(1) * a_1^(1)) + (Θ_12^(1) * a_2^(1)) + a_0^(1) = 0.48"]
    assert vp.source_relationship("Z_1^(2) = Θ_12^(1) a_2^(1) + Θ_11^(1) a_1^(1) + a_0^(1)", src)
    assert not vp.source_relationship("Z_1^(2) = Θ_12^(1) a_2^(1) + 2 Θ_11^(1) a_1^(1) + a_0^(1)", src)
    assert not vp.source_relationship("Y = Θ_12^(1) a_2^(1) + Θ_11^(1) a_1^(1) + a_0^(1)", src)


def test_a_formula_with_more_symbols_than_letters_never_stops_the_chapter():
    """Atoms deck (runs 81aa8d2729b0, 8b09af228f2a): the formula comparison ran out of letters and the plan failed."""
    from pipeline import video_plan as vp
    names = [f"{c}_{i}" for c in "ABCDEFGH" for i in range(1, 4)]
    statement = "E = " + " + ".join(names)
    cited = ["E = " + " + ".join(reversed(names)) + " | " + " + ".join(names) + " = Q"]
    assert vp.equivalent_relationship(statement, cited) is False


def test_a_claim_whose_check_crashes_is_held_and_the_rest_continue(monkeypatch):
    """One claim's check raising must hold that claim, not fail the plan stage of the chapter."""
    import json

    from pipeline import video_plan as vp

    class Result:
        input_tokens = output_tokens = 0
        latency = 0.0

        def __init__(self, text):
            self.text = text
    understanding = {"subject": "Atoms", "level": "university", "topics": [
        {"section": 1, "objective": "Atoms", "claims": [
            {"id": "c1", "statement": "An atom has a nucleus.", "kind": "fact", "sources": ["p1e1"]},
            {"id": "c2", "statement": "Electrons occupy orbitals.", "kind": "fact", "sources": ["p1e1"]}]}]}

    def ask(system, user, knobs):
        if knobs["mode"] == "video_understanding":
            return Result(json.dumps(understanding))
        return Result(json.dumps({"claims": [{"id": i, "verdict": "verified", "reason": "Printed."} for i in ("c1", "c2")]}))

    class Element:
        kind, from_picture = "text", False

        def __init__(self, text):
            self.text = text

    class Slide:
        number, title, figures, notes = 1, "", [], ""
        elements = [Element("An atom has a nucleus. Electrons occupy orbitals.")]
    real = vp.check_claim

    def flaky(claim, *args):
        if claim.id == "c2":
            raise IndexError("list index out of range")
        return real(claim, *args)
    monkeypatch.setattr(vp, "check_claim", flaky)
    out = vp.analyze("Atoms", {"sections": [{"heading": "Atoms", "source_slides": [1]}]}, [Slide()], False, ask)
    assert set(out["approved"]) == {"c1"} and [b["id"] for b in out["blocked"]] == ["c2"]
    assert "could not run" in out["findings"][-1]["detail"]
