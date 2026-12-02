"""Unit, structural, and mutation-sensitivity tests for `scientific_visual_intelligence.py`."""
from __future__ import annotations

from pipeline import board_math
from pipeline.schemas import Deck, Figure, Paragraph, SlideElement, SlideIR
from pipeline.scientific_visual_intelligence import (
    BROWSER_DOM_GEOMETRY_JS,
    ScientificEntity,
    SlideVisualSpec,
    VisualVerificationCriteria,
    _fit_text_in_box,
    audit_visual_spec,
    plan_deck_visual_intelligence,
    render_scientific_svg,
)


def _slide(num: int, title: str, lines: list[str], *, worked_stage: str = "", figures: list[Figure] | None = None) -> SlideIR:
    return SlideIR(
        number=num,
        title=title,
        worked_stage=worked_stage,  # type: ignore[arg-type]
        elements=[
            SlideElement(
                id=f"e{num}",
                kind="text",
                text="\n".join(lines),
                paragraphs=[Paragraph(text=ln, bullet=True) for ln in lines],
            )
        ],
        figures=figures or [],
    )


def test_electric_potential_four_stage_exemplar():
    """Verify the 4-slide Electric Potential worked exercise produces:
    Slide 1: mathematical_diagram (proportional electron velocity vectors)
    Slide 2: state_comparison (KE -> EPE energy conversion)
    Slide 3: none (deliberate visual restraint on algebraic derivation!)
    Slide 4: quantitative_graph (0 V reference dashed down to -38.92 V + epistemic caveat)
    """
    deck = Deck(
        id="elec_pot_001",
        name="electric_potential.pdf",
        kind="pdf",
        slides=[
            _slide(
                1,
                "An electron loses kinetic energy",
                [
                    "An electron moves from x = 0 with initial speed 3.7 × 10^6 m/s to x = 2 cm with final speed 1.4 × 10^5 m/s.",
                    "Question: What potential difference caused this reduction in speed?",
                ],
                worked_stage="problem",
            ),
            _slide(
                2,
                "Energy changes form",
                [
                    "Initial potential energy chosen as zero.",
                    "ΔKE + ΔEPE = 0",
                    "Kinetic energy is converted into electric potential energy.",
                ],
            ),
            _slide(
                3,
                "Calculate the potential difference",
                [
                    "(1/2) m v_f^2 - (1/2) m v_i^2 + q ΔV = 0",
                    "ΔV = m (v_i^2 - v_f^2) / (2 q)",
                    "Remember: the electron charge is negative.",
                ],
                worked_stage="derivation",
            ),
            _slide(
                4,
                "What does the negative sign mean?",
                [
                    "ΔV = -38.92 V from 0 cm (0 V reference) to 2 cm.",
                    "The electron moves toward a lower electric potential while gaining electric potential energy.",
                ],
                worked_stage="result",
            ),
        ],
    )

    plan = plan_deck_visual_intelligence(deck, detected_discipline="physics")
    assert plan.total_slides == 4
    assert plan.generated_diagram_count == 3
    assert plan.restrained_none_count == 1

    s1, s2, s3, s4 = plan.slides

    # Slide 1: Kinematic electron vector diagram with strict proportional arrow lengths
    assert s1.visual_decision == "generate_scientific_diagram"
    assert s1.visual_family == "mathematical_diagram"
    svg1 = render_scientific_svg(s1)
    aud1 = audit_visual_spec(s1, svg1)
    assert aud1["passed"], aud1["issues"]
    assert "−" in svg1  # negative electron charge badge

    # Slide 2: KE -> EPE state transformation
    assert s2.visual_decision == "generate_scientific_diagram"
    assert s2.visual_family == "state_comparison"
    svg2 = render_scientific_svg(s2)
    aud2 = audit_visual_spec(s2, svg2)
    assert aud2["passed"], aud2["issues"]

    # Slide 3: Deliberate visual restraint on pure algebraic derivation!
    assert s3.visual_decision == "none"
    assert s3.visual_family == "none"
    assert s3.restraint_reason
    svg3 = render_scientific_svg(s3)
    assert svg3 == ""
    assert audit_visual_spec(s3, svg3)["passed"]

    # Slide 4: Quantitative signed endpoint plot with dashed interpolant & epistemic caveat
    assert s4.visual_decision == "generate_scientific_diagram"
    assert s4.visual_family == "quantitative_graph"
    assert s4.epistemic_caveats
    svg4 = render_scientific_svg(s4)
    aud4 = audit_visual_spec(s4, svg4)
    assert aud4["passed"], aud4["issues"]
    assert "stroke-dasharray" in svg4


def test_source_figure_preservation_vs_decorative_strip_filtering():
    real_fig = Figure(id="s1f1", file="s1f1.png", width=620, height=410, labels=["V_in", "R_1", "C_1"], vision_kind="circuit")
    thin_rule = Figure(id="s2f1", file="s2f1.png", width=800, height=6)

    deck = Deck(
        id="src_fig_002",
        name="circuits.pdf",
        kind="pdf",
        slides=[
            _slide(1, "Measured Amplifier Schematic", ["Experimental Bode plot and biasing network."], figures=[real_fig]),
            _slide(2, "Laminar Pipe Flow Poiseuille Resistance", ["Steady viscous laminar flow in cylindrical pipe of radius R."], figures=[thin_rule]),
        ],
    )
    plan = plan_deck_visual_intelligence(deck)
    assert plan.slides[0].visual_decision == "preserve_source_figure"
    assert plan.slides[0].source_evidence.preserved_figure_ids == ["s1f1"]

    # Slide 2 ignores the 6px decorative divider rule and synthesizes an engineering schematic!
    assert plan.slides[1].visual_decision == "generate_scientific_diagram"
    assert plan.slides[1].visual_family == "engineering_schematic"
    svg2 = render_scientific_svg(plan.slides[1])
    assert audit_visual_spec(plan.slides[1], svg2)["passed"]


def test_auditor_catches_stock_art_parroting_and_inverted_geometry():
    bad_spec = SlideVisualSpec(
        slide=1,
        slide_title="Bad Visual",
        visual_decision="generate_scientific_diagram",
        visual_family="quantitative_graph",
        concept_to_visualize="Photorealistic glowing neon 3D render of electricity",
        educational_purpose="Make slide pretty",
        scientific_entities=[
            ScientificEntity(id="p_zero", name="Zero", role="point", numeric_value=0.0),
            ScientificEntity(id="p_neg", name="Neg", role="point", numeric_value=-20.0),
        ],
        required_labels=["This is a seventy-five character verbatim bullet sentence copied straight from the slide text!"],
        verification_criteria=VisualVerificationCriteria(
            signed_plot_entity_ids=["p_zero", "p_neg"],
            requires_dashed_interpolant=True,
            requires_epistemic_caveat=True,
        ),
    )
    # Inverted SVG where -20.0 has cy="40" (higher on screen) than 0.0 at cy="220", and no dashed line
    bad_svg = (
        '<svg><circle data-entity-id="p_zero" data-y-value="0.0" cx="100" cy="220" r="6"/>'
        '<circle data-entity-id="p_neg" data-y-value="-20.0" cx="300" cy="40" r="6"/></svg>'
    )
    audit = audit_visual_spec(bad_spec, bad_svg)
    assert audit["passed"] is False
    assert "stock_art_buzzword_detected" in audit["issues"]
    assert any("bullet_parroting_long_label" in i for i in audit["issues"])
    assert any("inverted_signed_plot_axis" in i for i in audit["issues"])
    assert "missing_dashed_endpoint_interpolant" in audit["issues"]
    assert "missing_epistemic_caveat" in audit["issues"]


def test_svg_math_tspans_zero_raw_caret_underscore_syntax():
    deck = Deck(
        id="math_svg_003",
        name="nernst_poiseuille.pdf",
        kind="pdf",
        slides=[
            _slide(
                1,
                "Sodium Electrochemical Equilibrium Across Excitable Membranes",
                [
                    "Extracellular [Na+]_o (145 mM) exceeds intracellular [Na+]_i (12 mM) across the phospholipid bilayer.",
                    "Equilibrium potential E_Na balances inward diffusion.",
                ],
            ),
            _slide(
                2,
                "Laminar Poiseuille Flow in Microfluidic Capillaries",
                [
                    "Viscous laminar flow through cylindrical channel of radius R and length L.",
                    "Volumetric flow rate Q = (π ΔP R^4) / (8 μ L).",
                ],
            ),
        ],
    )
    plan = plan_deck_visual_intelligence(deck, detected_discipline="biophysics")
    for sp in plan.slides:
        svg = render_scientific_svg(sp)
        aud = audit_visual_spec(sp, svg)
        assert aud["passed"], aud["issues"]
        assert "<tspan" in svg
        assert "^" not in svg

    # Verify auditor rejects raw caret/underscore/LaTeX leaks AND flat unformatted slash equations inside visible SVG text
    spec = plan.slides[0]
    leaked_svg = '<svg><text x="20" y="30">[Na+]_out = 3.7 * 10^6 \\frac{a}{b}</text></svg>'
    bad_aud = audit_visual_spec(spec, leaked_svg)
    assert bad_aud["passed"] is False
    assert any("raw_math_syntax_in_svg" in i for i in bad_aud["issues"])

    slash_eq_svg = '<svg><text x="20" y="30">T(s) = G(s) / (1 + G(s)H(s))</text></svg>'
    bad_slash_aud = audit_visual_spec(spec, slash_eq_svg)
    assert bad_slash_aud["passed"] is False
    assert any("unformatted_slash_equation_in_svg" in i for i in bad_slash_aud["issues"])

    # Verify Control & Poiseuille schematics render true stacked vinculum fraction bars and serif italic variables
    ctrl_deck = Deck(
        id="ctrl_svg_005",
        name="control.pdf",
        kind="pdf",
        slides=[
            _slide(
                1,
                "Closed-Loop Negative Feedback Control Architecture",
                [
                    "Reference input R(s) compares against sensor feedback H(s)Y(s).",
                    "Controller C(s) drives plant transfer function G(s) to regulate output Y(s).",
                ],
            ),
        ],
    )
    ctrl_plan = plan_deck_visual_intelligence(ctrl_deck)
    ctrl_svg = render_scientific_svg(ctrl_plan.slides[0])
    assert audit_visual_spec(ctrl_plan.slides[0], ctrl_svg)["passed"]
    assert 'data-role="math-vinculum"' in ctrl_svg
    assert 'font-style="italic"' in ctrl_svg
    assert 'data-role="math-vinculum"' in render_scientific_svg(plan.slides[1])


def test_long_card_labels_word_wrap_without_midword_cuts():
    sentence = "1991: Neher and Sakmann awarded Nobel Prize for single-ion-channel patch clamp electrophysiology."
    lines, fs = _fit_text_in_box(sentence, max_width_px=156, max_lines=3, max_font_px=12.5, min_font_px=10.0)
    assert 1 <= len(lines) <= 3
    assert 8.5 <= fs <= 12.5
    joined = " ".join(ln.rstrip("…") for ln in lines)
    for word in joined.split():
        assert word in sentence


def test_board_math_physics_chemistry_and_inner_product_mathml():
    cases = [
        ("(1/2) m v_f^2 - (1/2) m v_i^2 + q ΔV = 0", "<mfrac>"),
        ("ΔV = m (v_i^2 - v_f^2) / (2 q)", "<mfrac>"),
        ("K_a = [H+] [HCO_3^-] / [H_2CO_3]", "<mfrac>"),
        ("-log_10([H+]) = -log_10(K_a) + log_10([HCO_3^-] / [H_2CO_3])", "<mfrac>"),
        ("pH = pK_a + log_10([HCO_3^-] / (0.03 * P_CO2))", "<mfrac>"),
        ("E_Na = 26.7 ln([Na+]_out / [Na+]_in)", "<mfrac>"),
        ("||u||^2 - 2 t <u, v> + t^2 ||v||^2 >= 0", "<msup>"),
    ]
    for expr, expected_tag in cases:
        mml = board_math.mathml(expr)
        assert mml is not None, f"Failed to convert {expr} to MathML"
        assert expected_tag in mml, f"Expected {expected_tag} in MathML for {expr}: {mml}"
        assert "<msub><mi>log</mi><mspace" not in mml
        rendered_html = board_math.inline_html(expr)
        assert "<math" in rendered_html
        assert board_math.detect_raw_math_syntax(rendered_html) == []


def test_browser_dom_geometry_zero_overflow_across_all_visual_families(tmp_path):
    from playwright.sync_api import sync_playwright

    deck = Deck(
        id="dom_gate_004",
        name="all_families_overflow_guard.pdf",
        kind="pdf",
        slides=[
            _slide(
                1,
                "An electron loses kinetic energy",
                [
                    "An electron moves from x = 0 with initial velocity 3.7 × 10^6 m/s to x = 2 cm with final velocity 1.4 × 10^5 m/s.",
                    "Question: What potential difference caused this reduction in speed?",
                ],
                worked_stage="problem",
            ),
            _slide(
                2,
                "What does the negative sign mean?",
                [
                    "-38.92 V between 0 cm (0 V reference) and 2 cm.",
                    "The electron moves toward a lower electric potential while gaining electric potential energy.",
                ],
                worked_stage="result",
            ),
            _slide(
                3,
                "Milestones in Membrane Bioelectricity",
                [
                    "1888: Walther Nernst formulates ionic equilibrium potential theory.",
                    "1952: Hodgkin and Huxley publish voltage-clamp squid axon action potential model.",
                    "1991: Neher and Sakmann awarded Nobel Prize for single-ion-channel patch clamp.",
                ],
            ),
            _slide(
                4,
                "Closed-Loop Negative Feedback Control Architecture",
                [
                    "Reference input R(s) compares against sensor feedback H(s)Y(s) at summing junction.",
                    "Controller C(s) drives plant transfer function G(s) to regulate output Y(s).",
                ],
            ),
            _slide(
                5,
                "Laminar Poiseuille Flow in Microfluidic Capillaries",
                [
                    "Viscous laminar flow through cylindrical channel of radius R and length L.",
                    "Volumetric flow rate scales with fourth power of radius: Q = (π ΔP R^4) / (8 μ L).",
                ],
            ),
        ],
    )
    plan = plan_deck_visual_intelligence(deck)
    cards = []
    for sp in plan.slides:
        svg = render_scientific_svg(sp)
        assert audit_visual_spec(sp, svg)["passed"]
        cards.append(f'<div class="slide-card" style="width:680px;overflow:hidden;">{svg}</div>')

    eq_html = board_math.inline_html("ΔV = m (v_i^2 - v_f^2) / (2 q)")
    cards.append(f'<div class="derivation-box" style="width:680px;">{eq_html}</div>')
    html_file = tmp_path / "dom_gate.html"
    html_file.write_text(f"<!DOCTYPE html><html><body>{''.join(cards)}</body></html>", encoding="utf-8")

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True, channel="chrome")
        except Exception:
            browser = p.chromium.launch(headless=True, channel="msedge")
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        page.goto(html_file.as_uri(), wait_until="networkidle")
        violations = page.evaluate(BROWSER_DOM_GEOMETRY_JS)
        browser.close()

    assert violations == [], f"Browser DOM geometry violations detected: {violations}"



def test_audit_rejects_missing_and_changed_vector_geometry():
    import re

    deck = Deck(id="geometry-audit", name="test", kind="pdf", slides=[
        _slide(1, "Velocity change", ["An electron slows from 5 m/s to 2 m/s."]),
    ])
    spec = plan_deck_visual_intelligence(deck).slides[0]
    svg = render_scientific_svg(spec)
    assert audit_visual_spec(spec, svg)["passed"]
    for damaged in ("", re.sub(r'data-length="[0-9.]+"', "", svg, count=1),
                    re.sub(r'(<line x1="[^"]+" y1="[^"]+" x2=")[^"]+', r'\g<1>600', svg)):
        assert not audit_visual_spec(spec, damaged)["passed"]


def test_provider_cannot_insert_an_unsupported_formula(monkeypatch):
    from pipeline import claim_evidence

    monkeypatch.setattr(claim_evidence, "cache_get", lambda *_: None)
    monkeypatch.setattr(claim_evidence, "cache_put", lambda *_: None)
    deck = Deck(id="energy-audit", name="test", kind="pdf", slides=[
        _slide(1, "Energy changes form", ["Delta KE + Delta EPE = 0.",
                                         "Kinetic energy is converted into electric potential energy."]),
    ])
    baseline = plan_deck_visual_intelligence(deck).slides[0]
    updated = plan_deck_visual_intelligence(
        deck, ask=lambda *_: '{"refinements":[{"slide":1,"governing_equation_note":"Energy change = 999 J"}]}',
    ).slides[0]
    assert updated.governing_equation_note == baseline.governing_equation_note
    assert "999 J" not in render_scientific_svg(updated)



def test_smart_auto_source_verification_attaches_only_supported_membrane_diagram(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from pipeline import claim_evidence, config, pipeline
    from pipeline.knobs import defaults
    from pipeline.schemas import Theme

    monkeypatch.setattr(claim_evidence, "cache_get", lambda *_: None)
    monkeypatch.setattr(claim_evidence, "cache_put", lambda *_: None)
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    monkeypatch.setattr(pipeline, "_save", lambda _: None)
    source_line = "The cell membrane is positively charged on the outside and negatively charged on the inside."
    deck = Deck(id="abcdef000001", name="Biopotential", kind="pdf", slides=[
        _slide(1, "The cell membrane", [source_line]),
        _slide(2, "Ion motion", ["Diffusion can move permitted ions from high concentration to low."]),
        _slide(3, "Existing diagram", [source_line], figures=[
            Figure(id="s3f1", file="source.png", width=640, height=400),
        ]),
        _slide(4, "Non-resting membrane", ["The cell membrane is not positively charged on the outside and negatively charged on the inside."]),
    ])
    source = tmp_path / deck.id
    source.mkdir()
    original = deck.model_dump_json()
    (source / "deck.json").write_text(original, encoding="utf-8")
    (source / "source.png").write_bytes(b"source asset")
    effective = {"visualization": {"visual_mode": "smart_auto"}, "academic": {"verification_level": "source_only"}}
    run = {"deck_id": deck.id, "slides": [1, 2, 3, 4], "knobs": {**defaults(), "output_mode": "template",
           "enhancement": "pdf_enhance", "split_dense_words": 0},
           "model": "mock-model", "progress": {}, "generation_config": {"effective_config": effective}}
    pedagogy = pipeline._plan_pedagogy(run, deck, {"type": "mock", "id": "mock"})
    assert pedagogy and "'two_column'" in run["knobs"]["_pedagogical_guidance"]

    model_calls = []

    def ask(*args):
        model_calls.append(args[-2]["mode"])
        return SimpleNamespace(text='{"refinements": []}')

    monkeypatch.setattr(pipeline, "_ask", ask)
    updated = pipeline._attach_edu_visuals(run, deck, Theme(), {"type": "openai", "id": "gemini"})
    assert model_calls == ["scientific_visual_plan"]
    assert run["deck_id"] == updated.id != deck.id
    assert (source / "deck.json").read_text(encoding="utf-8") == original
    assert not list(source.glob("svi_*.svg"))
    assert (tmp_path / updated.id / "source.png").read_bytes() == b"source asset"
    decisions = run["edu_visuals"]["source_verified_visuals"]["decisions"]
    assert len(decisions) == 1 and decisions[0]["audit"]["passed"]
    assert decisions[0]["spec"]["source_evidence"]["verbatim_anchors"] == [source_line]
    assert [figure.id for figure in updated.slides[2].figures] == ["s3f1"]
    assert list((tmp_path / updated.id).glob("svi_*.svg"))

    run["slides"] = [1]
    for level in ("source_only", "smart_academic", "deep_scientific"):
        effective["academic"]["verification_level"] = level
        for mode, categories, expected in (
            ("smart_auto", [], True),
            ("custom", ["anatomical_illustrations"], True),
            ("custom", ["charts"], False),
            ("custom", [], False),
            ("source_only", [], False),
            ("none", [], False),
        ):
            effective["visualization"] = {"visual_mode": mode, "allowed_categories": categories}
            output = pipeline._attach_edu_visuals(run, deck, Theme())
            assert any(f.file.startswith("svi_") for f in output.slides[0].figures) is expected


def test_source_grounded_biopotential_diagrams_preserve_directions_and_skip_tables():
    deck = Deck(id="bio-transport", name="Biopotential.pdf", kind="pdf", slides=[
        _slide(1, "Donnan equilibrium", [
            "Ions distribute across a semi-permeable membrane that separates two compartments.",
        ]),
        _slide(2, "Ion pumps", [
            "At rest, the separation of charge and ionic concentrations across the cell membrane must be maintained.",
            "The electrochemical gradient drives Na+ into the cell at rest.",
            "Diffusion results in an efflux of K+ out of the cell.",
        ]),
        _slide(3, "Ion concentrations", [
            "TABLE 12.1 Approximate intracellular and extracellular concentrations across an axon.",
            "Ion Cytoplasm (mM) Extracellular Fluid (mM) Nernst Potential (mV)",
        ]),
    ])
    overview, transport, table = plan_deck_visual_intelligence(deck, source_grounded=True).slides
    assert overview.visual_family == "anatomical_illustration"
    assert not overview.relationships
    overview_svg = render_scientific_svg(overview)
    assert audit_visual_spec(overview, overview_svg)["passed"]
    assert "Semipermeable membrane" in overview_svg
    assert "reference" not in overview_svg
    assert [(arrow.source_id, arrow.target_id) for arrow in transport.relationships] == [
        ("outside", "inside"), ("inside", "outside"),
    ]
    svg = render_scientific_svg(transport)
    assert audit_visual_spec(transport, svg)["passed"]
    assert 'y1="82" x2="440" y2="188"' in svg
    assert 'y1="188" x2="545" y2="82"' in svg
    assert table.visual_decision == "none"



def test_smart_auto_needs_explicit_order_for_a_mechanism_diagram():
    deck = Deck(id="mechanism-policy", name="Teaching example", kind="pdf", slides=[
        _slide(1, "Pipeline evaluation", [
            "Measurement accuracy matters across experiments.",
            "The operating cost varies with hardware.",
            "Different runs use different batch sizes.",
        ]),
        _slide(2, "Training pipeline", [
            "1. Initialize: Set the trainable weights.",
            "2. Predict: Run a forward computation.",
            "3. Update: Use the loss gradient to adjust the weights.",
        ]),
    ])
    plain, ordered = plan_deck_visual_intelligence(deck, source_grounded=True).slides
    assert plain.visual_decision == "none"
    assert ordered.visual_family == "scientific_mechanism"
    assert [entity.name for entity in ordered.scientific_entities] == ["Initialize", "Predict", "Update"]
    assert audit_visual_spec(ordered, render_scientific_svg(ordered))["passed"]


def test_numbered_limitations_are_not_a_scientific_sequence():
    deck = Deck(id="mechanism-limits", name="Teaching example", kind="pdf", slides=[
        _slide(1, "Limits of a feedback mechanism", [
            "Three limitations affect the experiment.",
            "1. Cost: The sensor is expensive.",
            "2. Noise: Signals can vary across trials.",
            "3. Capacity: The controller has limited memory.",
        ]),
    ])
    assert plan_deck_visual_intelligence(deck, source_grounded=True).slides[0].visual_decision == "none"


def test_eight_subject_exemplar_library_renders_and_passes_audit():
    from pipeline.scientific_visual_intelligence import SLIDE_VISUAL_EXEMPLARS, exemplars_for_subject, is_visual_worth_showing

    expected_subjects = {"math", "ai_ml", "code", "physics", "chemistry", "biology", "engineering", "medicine"}
    assert set(SLIDE_VISUAL_EXEMPLARS.keys()) == expected_subjects
    for subj, exemplars in SLIDE_VISUAL_EXEMPLARS.items():
        assert len(exemplars) >= 2, subj
        for ex in exemplars:
            svg = render_scientific_svg(ex)
            aud = audit_visual_spec(ex, svg)
            assert aud["passed"], f"{subj} / {ex.slide_title}: {aud['issues']}"
            dummy_slide = _slide(ex.slide, ex.slide_title, ["Conceptual slide text without native tables."])
            worth, reason = is_visual_worth_showing(dummy_slide, ex, svg)
            assert worth, f"{subj} / {ex.slide_title}: {reason}"
    assert exemplars_for_subject("Machine Learning") == SLIDE_VISUAL_EXEMPLARS["ai_ml"]
    assert exemplars_for_subject("Computer Science") == SLIDE_VISUAL_EXEMPLARS["code"]


def test_worthiness_filter_blocks_citations_pipe_tables_placeholder_comparisons_and_vae_powers(tmp_path, monkeypatch):
    from pipeline import config, edu_visuals
    from pipeline.knobs import defaults
    from pipeline.pipeline import evaluate
    from pipeline.schemas import SlideSpec, Theme

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    deck = Deck(
        id="worth_reg_01",
        name="GenAI_and_Agents.pdf",
        kind="pdf",
        slides=[
            _slide(1, "Three Eras of Software", [
                "| Dimension | Software 1.0 | Software 2.0 (2012) | Software 3.0 (2019+) |",
                "| Artifact | Explicit code | Learned weights | Prompted foundation models |",
            ]),
            _slide(2, "Classical Symbolic Agents", [
                "Classical symbolic agents follow sense–plan–act loops (Russell & Norvig, 1995).",
                "Modern foundation-model agents integrate tool calling and memory (~2022).",
            ]),
            _slide(3, "Variational Autoencoders (VAE)", [
                "Encoder maps x to Gaussian parameters μ and σ² in latent base space.",
                "Expressive power comes from optimizing the ELBO lower bound.",
                "Compare reconstruction fidelity and KL regularization.",
            ]),
            _slide(4, "Epithelial Tissue (Microscopic View)", [
                "Stained histological section of simple columnar intestinal lining.",
                "Goblet cells and brush border microvilli are visible under light microscopy.",
            ]),
        ],
    )
    (tmp_path / deck.id).mkdir()

    # 1. Both source-grounded and legacy fallback modes must reject all 4 unworthy cases!
    for grounded in (True, False):
        out_deck, report = edu_visuals.attach_educational_visuals(
            deck, Theme(), source_verified_visuals=grounded,
        )
        for s in out_deck.slides:
            for fig in s.figures:
                svg_txt = (tmp_path / out_deck.id / fig.file).read_text(encoding="utf-8")
                assert "Concept A" not in svg_txt
                assert "aⁿ" not in svg_txt and "2⁵" not in svg_txt
        assert not out_deck.slides[0].figures  # Pipe-table slide stays clean
        assert not out_deck.slides[1].figures  # Bibliographic citations do not become a timeline
        assert not out_deck.slides[2].figures  # VAE slide never gets elementary powers box or Concept A/B
        assert not out_deck.slides[3].figures  # Photorealistic histology without source figure stays clean

    # 2. Native table layout in pipeline.evaluate suppresses any supplemental edu_visual
    tbl_slide = _slide(1, "Comparison Table", ["Row data"])
    tbl_slide.figures = [Figure(id="s1v1", file="cmp.svg", width=640, height=320, vision_kind="edu_visual")]
    spec = SlideSpec(layout="table", title="Comparison Table", rows=[["Era", "Artifact"], ["1.0", "Code"]], figures=["s1v1"])
    knobs = {**defaults(), "output_mode": "template", "enhancement": "pdf_enhance", "_edu_visual_types": {"s1v1": "comparison"}}
    res = evaluate(spec.model_dump_json(), tbl_slide, 1, Theme(), knobs, None, False)
    assert res["spec"]["figures"] == []
    assert "s1v1" in res["suppressed_figures"]

