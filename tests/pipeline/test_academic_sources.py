"""Academic review: equations read cleanly, figure descriptions, AI explanations, figure rows, and a
source-only review that uses nothing beyond the file (BMEN 610 Lecture 4, run 55171c01d9d5)."""
from __future__ import annotations

from types import SimpleNamespace

from pipeline import academic_sources
from pipeline.academic_verify import run_academic_verification
from pipeline.generation_config import GenerationConfig, ProposedPlan, resolve_config

GOLDMAN = "V_m = KT/q ln ((P_K[K⁺]_o + P_Na[Na⁺]_o + P_Cl[Cl⁻]_i)/(P_K[K⁺]_i + P_Na[Na⁺]_i + P_Cl[Cl⁻]_o))"
# The page's text layer, in the textbook's symbol font.
GARBLED = ["Membrane Potential", "q ^{ln} ^P^K^½^K^þ^%_o^þ^P^{Na}^½^{Na}^þ^%_o", "Vm ¼ ^{KT}"]


def _figure(fid, caption="", labels=(), name=""):
    return SimpleNamespace(id=fid, vision_caption=caption, labels=list(labels), vision_name=name,
                           drawn=False, logo=False, cover=False)


def _deck(texts, figures=()):
    return SimpleNamespace(slides=[SimpleNamespace(number=1, source_texts=lambda _f=False: texts,
                                                   figures=list(figures))])


def _result(items, figures=()):
    return [{"slide": 1, "spec": {"layout": "bullets", "title": "Membrane Potential", "items": items,
                                  "figures": list(figures)}}]


IR = {"mathematical_expressions": [{"expression": GOLDMAN[:90], "source_page": 1, "provenance": "source_text"}]}


def test_an_equation_in_a_symbol_font_is_matched_to_the_page_as_read_cleanly():
    record = run_academic_verification(_deck(GARBLED), _result([GOLDMAN]), {"verification_level": "source_only"},
                                       document_ir=IR)
    equation = next(i for i in record["items"] if i["item_type"] == "equation")
    assert equation["verification_status"] == "source_supported", equation["reason"]


def test_without_the_clean_reading_the_equation_stays_unverified():
    record = run_academic_verification(_deck(GARBLED), _result([GOLDMAN]), {"verification_level": "source_only"})
    equation = next(i for i in record["items"] if i["item_type"] == "equation")
    assert equation["verification_status"] == "unverified"


def test_a_line_describing_a_figure_from_the_file_is_not_unverified():
    figure = _figure("s1f1", labels=["RNa", "RK", "ENa", "EK"])
    line = "Equivalent circuit model of the Na-K pump showing RNa, RK and the Nernst sources ENa and EK."
    record = run_academic_verification(_deck(["Na-K active pump", "Outside", "Inside"], [figure]),
                                       _result([line], ["s1f1"]), {"verification_level": "source_only"})
    claim = next(i for i in record["items"] if i["item_type"] == "claim")
    assert claim["verification_status"] == "source_figure"
    assert record["summary"]["unverified_claims"] == 0


def test_the_ai_s_own_explanation_is_named_and_not_counted_as_a_gap():
    line = "Calculates the overall steady state membrane potential with several permeable ion species together."
    record = run_academic_verification(_deck(["Membrane Potential", "Vm"]), _result([line]),
                                       {"verification_level": "source_only"})
    claim = next(i for i in record["items"] if i["item_type"] == "claim")
    assert claim["verification_status"] == "ai_explanation"
    assert record["summary"]["ai_explanations"] == 1 and record["summary"]["unverified_claims"] == 0
    assert record["summary"]["total_claims_evaluated"] == 0


def test_every_figure_gets_a_row_with_where_it_came_from():
    figures = [_figure("s1f1"), _figure("s1p1", caption="AI image"), _figure("s1p2", caption="Image: Wikimedia Commons"),
               _figure("s1v1")]
    record = run_academic_verification(_deck(["Membrane Potential"], figures),
                                       _result(["Short line."], [f.id for f in figures]),
                                       {"verification_level": "smart_academic", "external_evidence_retrieval": False})
    rows = {i["current_generated"]: i["verification_status"] for i in record["items"] if i["item_type"] == "figure"}
    assert rows == {"s1f1": "source_supported", "s1p1": "figure_checked", "s1p2": "figure_checked",
                    "s1v1": "figure_checked"}
    assert record["summary"]["figures_listed"] == 4 and record["summary"]["figures_from_source"] == 1


def test_source_only_uses_nothing_beyond_the_file():
    """Built-in knowledge (the boiling point rule, the constants table) and the scientific audit's model
    findings are outside checks: source only leaves them out and makes no search."""
    lines = ["At 1 atm, water boils at 85 °C under standard conditions.", "g = 12.5 m/s^2 on the surface of the Earth."]
    audit = {"findings": [{"provenance": "source_issue", "suggested_note": "Fix it", "page": 1,
                           "source_excerpt": "Volta", "summary": "Misspelling"}]}
    record = run_academic_verification(_deck(lines), _result(lines), {"verification_level": "source_only"},
                                       audit=audit)
    assert record["evidence_retrieval_status"] == "skipped_source_only"
    assert record["external_queries_executed"] == 0
    assert not any(i["references"] for i in record["items"])
    assert not any(i["verification_status"] in ("potential_error", "outdated") for i in record["items"])


def test_visuals_off_clears_the_categories_whatever_the_verification_level():
    plan = ProposedPlan(detected_subject="physics", subject_label="Physics", document_archetype="lecture",
                        recommended_mode="academic_lecture", recommended_mode_label="Academic Lecture",
                        suggested_audience="undergraduate", suggested_detail="balanced", estimated_slide_count=1,
                        proposed_teaching_sequence=[], visualization_opportunities=[], recommended_visual_types=[])
    config = GenerationConfig.model_validate({"visualization": {"visual_mode": "none"},
                                              "academic": {"verification_level": "source_only"}})
    resolved = resolve_config(config, plan)
    assert resolved.effective_config.visualization.allowed_categories == []


def test_a_truncated_source_equation_still_matches_but_a_different_one_does_not():
    assert academic_sources.matching_equation(GOLDMAN, [GOLDMAN[:60]])
    assert academic_sources.matching_equation("E_K = KT/q ln ([K⁺]_o)/([K⁺]_i) (12.15)",
                                              ["E_K = kT/q ln([K+]_o)/([K+]_i)"])
    assert not academic_sources.matching_equation("E_Na = KT/q ln ([Na⁺]_o)/([Na⁺]_i)",
                                                  ["E_K = KT/q ln ([K⁺]_o)/([K⁺]_i)"])


def test_an_equation_the_same_as_the_source_but_not_parseable_is_still_from_the_file():
    """Slide 13: a chain of equals (E_K = ... = E_Cl = ...) is the page's text, but SymPy can not read it."""
    chain = "E_K = KT/q ln ([K⁺]_o)/([K⁺]_i) = E_Cl = KT/q ln ([Cl⁻]_i)/([Cl⁻]_o) (12.15)"
    record = run_academic_verification(_deck(["Donnan Equilibrium", chain]), _result([chain]),
                                       {"verification_level": "source_only"})
    equation = next(i for i in record["items"] if i["item_type"] == "equation")
    assert equation["verification_status"] == "source_supported"
