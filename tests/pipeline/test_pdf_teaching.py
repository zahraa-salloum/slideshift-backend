import pytest


@pytest.mark.parametrize(
    ("instruction", "duration", "covered"),
    [
        ("and stop it when it crosses the second mark", "3 seconds", True),
        ("", "3 seconds", False),
        ("and stop it when it crosses the first mark", "3 seconds", False),
        ("and stop it when it crosses the second mark", "4 seconds", False),
    ],
)
def test_procedural_paraphrase_keeps_the_action_landmark_and_measured_example(instruction, duration, covered):
    from pipeline import scientific_verify

    audit = {"essential_blocks": [{"page": 1, "exercise": "Page 1", "text": (
        "Stop the timer when the cart crosses the second mark. In this example the trip takes 3 seconds."
    )}]}
    actual = f"Start the timer when the cart crosses the first mark {instruction} (takes {duration})."
    # A separate formula can still show the original numeral. The measured example must carry its own unit.
    rendered = [{"slide": 2, "spec": {"layout": "bullets", "title": "Timing"},
                 "text": actual + "\nAverage speed: 12 m / 3 s."}]
    review = scientific_verify.verify_generated_slides(rendered, audit, page_to_slides={"1": [2]})
    assert (review["source_coverage_ratio"] == 1.0) is covered


def test_pdf_enhancement_repairs_long_copied_explanations():
    from pipeline.checks import run_checks
    from pipeline.knobs import defaults
    from pipeline.pipeline import fail_count
    from pipeline.schemas import Theme

    source = [
        "An ion is an atom or molecule with a net electric charge because it has unequal numbers of protons and electrons.",
        "Selective permeability of the cell membrane helps separate electric charge near the boundary and contributes to the resting membrane potential.",
    ]
    copied = "".join(f"<p>{line}</p>" for line in source)
    rewritten = "<p>Ions carry charge. They have unequal numbers of protons and electrons.</p><p>The membrane lets some ions cross more easily than others. This helps separate charge and creates a voltage across the membrane.</p>"
    knobs = {**defaults(), "enhancement": "pdf_enhance"}
    repeated, _ = run_checks(copied, source, Theme().colors(), knobs, None)
    taught, _ = run_checks(rewritten, source, Theme().colors(), knobs, None)
    faithful, _ = run_checks(copied, source, Theme().colors(), {**knobs, "enhancement": "faithful"}, None)
    assert next(check for check in repeated if check["name"] == "teaching_prose")["status"] == "fail"
    assert fail_count(taught) == 0
    assert all(check["name"] != "teaching_prose" for check in faithful)


def test_biopotential_source_verification_accepts_rewrite_and_rejects_omission_or_reversed_charge():
    from pipeline import scientific_verify
    from pipeline.schemas import Deck, Paragraph, SlideElement, SlideIR

    src_lines = [
        "The cell membrane",
        "The cell membrane is positively charged on the outside and negatively charged on the inside.",
        "An ion is an atom or molecule that has a non-zero net electrical",
        "charge (its total number of electrons is not equal to its total number of protons). A cation is a positively-charged ion, while",
        "an anion is negatively charged. Because of their opposite electric charges, cations and anions attract each other and readily form ionic compounds, such as salts.",
        "This separation of charge, due to the selective permeability of the membrane to ions, is responsible for the membrane potential.",
    ]
    slide = SlideIR(
        number=23,
        title="The cell membrane",
        elements=[
            SlideElement(
                id="s23e1",
                kind="text",
                text="\n".join(src_lines),
                paragraphs=[Paragraph(text=ln) for ln in src_lines],
            )
        ],
    )
    deck = Deck(id="biopot_23", name="BMEN_610_Biopotential.pdf", kind="pdf", slides=[slide])
    base_audit = scientific_verify.deterministic_audit(deck, [23])

    # Also reproduce the exact un-coalesced block stored in legacy run dbfc6b3c0e70
    legacy_audit = {
        **base_audit,
        "essential_blocks": [
            {
                "page": 23,
                "exercise": "Page 23",
                "text": "an anion is negatively charged. Because of their opposite electric charges, cations and anions attract each other and readily form ionic compounds, such as salts.",
            }
        ],
    }

    # 1. Equivalent teaching rewrite retaining anion negative charge + opposite charges attract & form salts -> PASS
    rewritten_ok = [
        {
            "slide": 23,
            "spec": {
                "layout": "bullets",
                "title": "Charge Separation Across the Cell Membrane",
                "items": [
                    "The cell membrane is positively charged on the outside and negatively charged on the inside.",
                    "An ion is a charged atom or molecule with unequal numbers of electrons and protons.",
                    "Cations carry a positive charge, while anions are negatively charged; opposite charges attract and can form salts.",
                    "Selective permeability of the membrane to ions separates charge and produces the membrane potential.",
                ],
            },
        }
    ]
    verified_ok = scientific_verify.verify_generated_slides(rewritten_ok, base_audit)
    assert verified_ok["passed"] is True, verified_ok["hard_failures"]
    assert not [f for f in verified_ok["hard_failures"] if f["kind"] == "missing_source_content"]

    verified_legacy_ok = scientific_verify.verify_generated_slides(rewritten_ok, legacy_audit)
    assert verified_legacy_ok["passed"] is True, verified_legacy_ok["hard_failures"]

    # 2. Omitted fact (drops salt formation) -> REJECT
    omitted_salt = [
        {
            "slide": 23,
            "spec": {
                "layout": "bullets",
                "title": "Charge Separation Across the Cell Membrane",
                "items": [
                    "The cell membrane is positively charged on the outside and negatively charged on the inside.",
                    "An ion is a charged atom or molecule with unequal numbers of electrons and protons.",
                    "Cations are positively charged and anions are negatively charged, so opposite charges attract.",
                    "Selective permeability of the membrane to ions separates charge and produces the membrane potential.",
                ],
            },
        }
    ]
    verified_omitted = scientific_verify.verify_generated_slides(omitted_salt, legacy_audit)
    assert verified_omitted["passed"] is False
    assert any(f["kind"] == "missing_source_content" for f in verified_omitted["hard_failures"])

    # 3. Reversed charge (claims anions are positively charged) -> REJECT
    reversed_charge = [
        {
            "slide": 23,
            "spec": {
                "layout": "bullets",
                "title": "Charge Separation Across the Cell Membrane",
                "items": [
                    "The cell membrane is positively charged on the outside and negatively charged on the inside.",
                    "An ion is a charged atom or molecule with unequal numbers of electrons and protons.",
                    "Anions are positively charged and cations are negatively charged; opposite charges attract and can form salts.",
                    "Selective permeability of the membrane to ions separates charge and produces the membrane potential.",
                ],
            },
        }
    ]
    verified_reversed = scientific_verify.verify_generated_slides(reversed_charge, legacy_audit)
    assert verified_reversed["passed"] is False
    assert any(
        f["kind"] == "missing_source_content" and "polarity" in f["detail"].lower()
        for f in verified_reversed["hard_failures"]
    )


def test_ion_movement_explanation_distinguishes_osmosis_once_and_clarifies_concentration():
    from pipeline import prompts, scientific_verify
    from pipeline.checks import run_checks
    from pipeline.knobs import defaults
    from pipeline.pipeline import fail_count
    from pipeline.schemas import Deck, Paragraph, SlideElement, SlideIR, Theme

    ion_source = [
        "Ion Movement",
        "Electrostatic forces",
        "Opposite charges attract",
        "Identical charges repel",
        "Concentration forces",
        "Diffusion – movement of ions through semipermeable membrane",
        "Osmosis – movement of water from region of high concentration to low",
    ]
    knobs = {**defaults(), "enhancement": "pdf_enhance", "output_mode": "template"}

    # Prompt guidance explicitly covers ion drivers, single osmosis mention, and concentration disambiguation
    assert "osmosis" in prompts.SYSTEM_TEMPLATE_PDF_ENHANCE.lower()
    assert "water concentration" in prompts.SYSTEM_TEMPLATE_PDF_ENHANCE.lower()

    # Good teaching rewrite: explains ion drivers, distinguishes water in osmosis ONCE, specifies water concentration
    good_html = (
        "<h1>Ion Movement</h1>"
        "<p>Two physical forces drive ions to move across a semipermeable membrane:</p>"
        "<ul>"
        "<li>Electrostatic forces: opposite charges attract while identical charges repel.</li>"
        "<li>Diffusion: ions move through a semipermeable membrane from higher to lower ion concentration.</li>"
        "<li>Contrast — Osmosis: moves water (not ions) across the semipermeable membrane from higher water concentration to lower water concentration.</li>"
        "</ul>"
    )
    checks_ok, _ = run_checks(good_html, ion_source, Theme().colors(), knobs, None)
    assert fail_count(checks_ok) == 0, checks_ok

    # Also passes post-render scientific source verification
    slide24 = SlideIR(
        number=24,
        title="Ion Movement",
        elements=[SlideElement(id="s24e1", kind="text", text="\n".join(ion_source), paragraphs=[Paragraph(text=x) for x in ion_source])],
    )
    deck24 = Deck(id="biopot_24", name="BMEN_610_Biopotential.pdf", kind="pdf", slides=[slide24])
    aud24 = scientific_verify.deterministic_audit(deck24, [24])
    ver24 = scientific_verify.verify_generated_slides(
        [{"slide": 24, "text": good_html, "spec": {"layout": "bullets", "title": "Ion Movement", "items": ["ok"]}}],
        aud24,
    )
    assert ver24["passed"] is True, ver24["hard_failures"]

    # Bad 1: Repeats osmosis twice (lead-in + bullet)
    dup_osmosis_html = (
        "<h1>Ion Movement</h1>"
        "<p>Ions move by electrostatic forces and diffusion, unlike osmosis.</p>"
        "<ul>"
        "<li>Electrostatic attraction and repulsion push charged ions.</li>"
        "<li>Diffusion moves ions down their ion concentration gradient.</li>"
        "<li>Osmosis moves water from higher water concentration to lower water concentration.</li>"
        "</ul>"
    )
    checks_dup, _ = run_checks(dup_osmosis_html, ion_source, Theme().colors(), knobs, None)
    assert next(c for c in checks_dup if c["name"] == "teaching_prose")["status"] == "fail"

    # Bad 2: Leaves 'from high concentration to low' ambiguous without naming water/solute concentration
    ambig_conc_html = (
        "<h1>Ion Movement</h1>"
        "<ul>"
        "<li>Electrostatic forces make opposite charges attract and identical charges repel.</li>"
        "<li>Diffusion moves ions across a semipermeable membrane.</li>"
        "<li>Osmosis moves water from a region of high concentration to low.</li>"
        "</ul>"
    )
    checks_ambig, _ = run_checks(ambig_conc_html, ion_source, Theme().colors(), knobs, None)
    assert next(c for c in checks_ambig if c["name"] == "teaching_prose")["status"] == "fail"



def test_charge_polarity_is_checked_against_the_source_page_even_after_splitting():
    from pipeline import scientific_verify
    from pipeline.schemas import Deck, SlideElement, SlideIR

    resting = "In the resting state, the inside is negatively charged relative to the reference."
    later = "In a later phase, the inside is positively charged relative to the reference."
    deck = Deck(
        id="membrane-states", name="Membrane states.pdf", kind="pdf",
        slides=[
            SlideIR(number=23, elements=[SlideElement(id="resting", kind="text", text=resting)]),
            SlideIR(number=24, elements=[SlideElement(id="later", kind="text", text=later)]),
        ],
    )
    audit = scientific_verify.deterministic_audit(deck, [23, 24])

    def rendered(number, text):
        return {"slide": number, "text": text, "spec": {"title": "Membrane potential", "text": text}}

    original_numbering = [rendered(23, resting), rendered(24, later)]
    report = scientific_verify.verify_generated_slides(original_numbering, audit)
    assert report["passed"], report["hard_failures"]

    split_numbering = [
        rendered(1, "Membrane potential during the resting state."),
        rendered(2, resting),
        rendered(3, later),
    ]
    lineage = {"23": [1, 2], "24": [3]}
    report = scientific_verify.verify_generated_slides(split_numbering, audit, page_to_slides=lineage)
    assert report["passed"], report["hard_failures"]

    swapped = [split_numbering[0], rendered(2, later), rendered(3, resting)]
    report = scientific_verify.verify_generated_slides(swapped, audit, page_to_slides=lineage)
    assert {f["page"] for f in report["hard_failures"] if "Reversed charge polarity" in f["detail"]} == {23, 24}

    same_page = {
        **audit,
        "essential_blocks": [{**block, "page": 23} for block in audit["essential_blocks"]],
    }
    report = scientific_verify.verify_generated_slides(
        [rendered(23, f"{resting} {later}")], same_page
    )
    assert report["passed"], report["hard_failures"]


def test_osmosis_without_an_ion_transport_comparison_does_not_require_ion_drivers():
    from pipeline.checks.text_source import check_teaching_prose

    source = [
        "Ions can be used as dissolved solutes.",
        "Osmosis moves water across a selectively permeable membrane toward higher solute concentration.",
    ]
    assert check_teaching_prose("".join(f"<p>{line}</p>" for line in source), source) is None
