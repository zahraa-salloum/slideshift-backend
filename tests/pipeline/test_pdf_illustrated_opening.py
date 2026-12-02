from pipeline import academic_diagrams, academic_verify, config, edu_visuals, export
from pipeline.checks import LayoutChecker
from pipeline.knobs import defaults
from pipeline.pipeline import _opening_slide, _read_picture_pages, evaluate
from pipeline.render import render_slide
from pipeline.schemas import Deck, Figure, SlideElement, SlideIR, SlideSpec, Theme


def test_opening_reserves_a_slide_and_retains_original_page_map(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path / "decks")
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    source = config.DECKS_DIR / "0123456789ab"
    source.mkdir(parents=True)
    (config.RUNS_DIR / "23456789abcd").mkdir(parents=True)
    slide = SlideIR(number=5, title="Charge balance", elements=[SlideElement(id="e", kind="text", text="Keep this fact.")])
    deck = Deck(id=source.name, name="Chemistry.pdf", kind="pdf", slides=[slide])
    run = {"id": "23456789abcd", "label": "Atomic structure", "slides": [5], "knobs": defaults(),
           "split": {"became": {"2": [5]}, "pages": [{"page": 2, "slides": [5]}]},
           "subject_profile": {"subject_label": "Physics"}, "progress": {}}
    updated = _opening_slide(run, deck)
    assert run["slides"] == [1, 2]
    assert run["split"]["became"] == {"2": [2]}
    assert run["split"]["pages"][0]["slides"] == [2]
    assert updated.slides[1].source_texts(False) == ["Keep this fact."]
    assert deck.slides[0].number == 5
    assert not _read_picture_pages(run, updated, updated.slides)
    cover = render_slide(SlideSpec(layout="title", title="Atomic structure", text="Physics"), Theme(), 1, 2)
    assert cover.index('<div class="cover-header">Physics</div>') < cover.index("<h1>Atomic structure</h1>")


def test_original_figure_gets_the_space_instead_of_a_generated_companion():
    slide = SlideIR(number=1, title="Charge balance", figures=[
        Figure(id="s1f1", file="source.png", width=720, height=480, vision_kind="chart"),
        Figure(id="s1v1", file="generated.svg", width=680, height=380, vision_kind="edu_visual"),
    ])
    slide.elements = [SlideElement(id="e", kind="text", text="The positive and negative charges balance.")]
    spec = SlideSpec(layout="bullets", title=slide.title, items=["The positive and negative charges balance."])
    outcome = evaluate(spec.model_dump_json(), slide, 1, Theme(), {**defaults(), "enhancement": "pdf_enhance"}, None, False)
    assert outcome["spec"]["figures"] == ["s1f1"]
    assert outcome["suppressed_figures"] == ["s1v1"]


def test_pdf_figures_survive_a_model_omission_without_repeating_optional_crops():
    explanation = "The circuit diagram shows how current flows through the load."
    slide = SlideIR(number=2, title="Current flow", elements=[
        SlideElement(id="body", kind="text", text=explanation),
        SlideElement(id="ocr", kind="text", text="A paragraph on paper", from_picture=True, figure="s1f5"),
    ], figures=[
        Figure(id="s1f1", file="diagram.png", width=635, height=355, drawn=True),
        Figure(id="s1f2", file="photo.png", width=600, height=350),
        Figure(id="s1f3", file="logo.png", width=300, height=180, logo=True),
        Figure(id="s1f4", file="scan.png", width=1100, height=750, scan=True),
        Figure(id="s1f5", file="ocr.png", width=435, height=230),
        Figure(id="s1f6", file="rule.png", width=600, height=10, drawn=True),
    ])
    spec = SlideSpec(layout="bullets", title=slide.title, items=[explanation])
    assets = {f.id: {"src": "data:image/png;base64,AA==", "alt": slide.title,
                     "width": f.width, "height": f.height} for f in slide.figures}
    outcome = evaluate(spec.model_dump_json(), slide, 3, Theme(), {**defaults(), "enhancement": "pdf_enhance"},
                       None, False, assets)
    assert outcome["spec"]["figures"] == ["s1f1", "s1f2"]
    assert outcome["html"].count('data-figure="s1f1"') == 1
    assert outcome["html"].count('data-figure="s1f2"') == 1
    assert explanation in outcome["html"]


def test_source_diagram_stays_readable_beside_dense_pdf_columns():
    import pytest

    figure = Figure(id="s1f1", file="architecture.png", width=635, height=355, drawn=True)
    lines = ["The first module reads the input and builds a representation for the next layer.",
             "The next module combines each position with the information it receives from nearby positions.",
             "Layers then pass those representations forward to produce a sequence of outputs."]
    slide = SlideIR(number=2, title="Architecture", figures=[figure], elements=[
        SlideElement(id="body", kind="text", text=line) for line in lines
    ])
    spec = SlideSpec(layout="two_column", title=slide.title, text=lines[2], figures=[figure.id],
                     left={"heading": "Input and context", "items": [lines[0], lines[1]]},
                     right={"heading": "Output", "items": [lines[2]]})
    svg = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='635' height='355'/%3E"
    assets = {figure.id: {"width": figure.width, "height": figure.height, "src": svg,
                          "alt": slide.title, "vision_place": "below"}}
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        result = evaluate(spec.model_dump_json(), slide, 3, Theme(), {**defaults(), "enhancement": "pdf_enhance"},
                          browser, False, assets)
    layout = next(check for check in result["checks"] if check["name"] == "layout")
    assert layout["status"] == "pass", layout["findings"]
    assert layout["figure_sizes"][0]["width"] >= 440
    assert all(line in result["html"] for line in lines)


def test_pdf_visual_planner_never_invents_notation_or_text_comparison_art(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    examples = [
        ("Agent support", "The support agent uses a knowledge base to answer queries."),
        ("Two agent types", "Compare the capabilities of an LLM agent and an RL agent."),
    ]
    deck = Deck(id="a01234567890", name="Agent design.pdf", kind="pdf", slides=[
        SlideIR(number=index, title=title,
                elements=[SlideElement(id=f"e{index}", kind="text", text=body)])
        for index, (title, body) in enumerate(examples, start=1)
    ])
    (tmp_path / deck.id).mkdir()
    result, report = edu_visuals.attach_educational_visuals(deck, Theme(), source_verified_visuals=True)
    assert not any(slide.figures for slide in result.slides)
    assert report["visuals"] == []


def test_tiny_generated_illustration_is_removed_without_dropping_the_explanation():
    import pytest

    explanation = "The input reading travels to the controller, which compares it with the target."
    slide = SlideIR(number=1, title="Temperature control",
                    elements=[SlideElement(id="e", kind="text", text=explanation)], figures=[
                        Figure(id="s1v1", file="tiny.svg", width=160, height=80, vision_kind="edu_visual")])
    svg = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='80'/%3E"
    figures = {"s1v1": {"width": 160, "height": 80, "src": svg, "alt": slide.title}}
    spec = SlideSpec(layout="bullets", title=slide.title, items=[explanation], figures=["s1v1"])
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        outcome = evaluate(spec.model_dump_json(), slide, 1, Theme(), {**defaults(), "enhancement": "pdf_enhance"},
                           browser, False, figures)
    assert outcome["spec"]["figures"] == []
    assert explanation in outcome["html"]
    assert outcome["visual_rejections"][0]["reason"] == "too_small"


def test_atom_drawings_follow_stated_relationships():
    slide = SlideIR(number=1, title="Ion formation", elements=[SlideElement(id="e", kind="text", text=(
        "An electron can be removed to make a positive ion. Electrons can be added to make a negative ion."
    ))])
    kind, _, svg, _ = academic_diagrams.choose(slide, Theme())
    assert kind == "charge_balance"
    assert all(label in svg for label in ("Electron removed", "Electron added", "Neutral atom"))
    slide.elements[0].text = "An atom has electrons and can be charged."
    assert academic_diagrams.choose(slide, Theme()) is None


def test_reviewed_public_sources_reach_export_notes_without_search(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path)
    run_id = "a01234567890"
    folder = tmp_path / run_id
    folder.mkdir()
    (folder / "s2_r1.html").write_text("<h1>Isotopes</h1>", encoding="utf-8")
    slide = SlideIR(number=2, title="Isotopes", elements=[SlideElement(id="a", kind="text", text="Isotopes of an element have the same atomic number.")])
    deck = Deck(id=run_id, name="Source.pdf", kind="pdf", slides=[slide])
    result = {"slide": 2, "repeat": 1, "has_html": True,
              "spec": {"title": "Isotopes", "layout": "bullets", "items": [slide.elements[0].text]}}
    verification = academic_verify.run_academic_verification(deck, [result], {
        "verification_level": "smart_academic", "external_evidence_retrieval": False,
    }, ask=lambda *_: '{"issues": []}')
    academic_verify.save_verification(folder, verification)
    assert "https://openstax.org/books/chemistry-2e/pages/2-3-atomic-structure-and-symbolism" in export.deck_notes({
        "id": run_id, "results": [result], "knobs": {},
    }, 1)[0]


def test_public_reference_leads_cover_language_models_and_agents():
    examples = {
        "Mixture of Experts": "https://www.jmlr.org/papers/v23/21-0998.html",
        "Reinforcement learning": "https://mitpress.ublish.com/book/reinforcement-learning-an-introduction-2",
        "Chain-of-thought": "https://arxiv.org/abs/2201.11903",
    }
    for topic, expected in examples.items():
        references = academic_verify._public_model_references(topic, "")
        assert expected in {entry["url"] for entry in references}


def test_matching_original_diagram_replaces_duplicate_native_arrows():
    slide = SlideIR(number=1, title="Feedback in a lesson", elements=[
        SlideElement(id="e", kind="text", text="Follow this order: Think → Act → Observe.")], figures=[
        Figure(id="s1f1", file="source.png", width=500, height=500, drawn=True,
               labels=["Think", "Act", "Observe"]),
    ])
    spec = SlideSpec(layout="process", title=slide.title, items=[
        {"text": "Think", "sub": ["Choose the next step."]}, "Act", "Observe"], figures=["s1f1"])
    outcome = evaluate(spec.model_dump_json(), slide, 1, Theme(), {**defaults(), "enhancement": "pdf_enhance"},
                       None, False)
    assert outcome["spec"]["layout"] == "bullets"
    assert outcome["spec"]["figures"] == ["s1f1"]
    assert "Choose the next step." in outcome["html"]
