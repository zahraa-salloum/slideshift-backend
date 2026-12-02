import json
from io import BytesIO
from zipfile import ZipFile

from pipeline import config, pedagogical_planner, visual_progress
from pipeline.llm import LLMResult
from pipeline.schemas import Deck, Figure, SlideElement, SlideIR, Theme


def _slide(number: int) -> SlideIR:
    return SlideIR(number=number, title="Water treatment", elements=[
        SlideElement(id=f"e{number}", kind="text", text=(
            "The filter removes sediment from the intake water. "
            "The filter sends clear water to the tank. "
            "The tank supplies water to the building."
        )),
    ])


def _proposal(number: int) -> dict:
    return {"schema_version": 1, "visuals": [{
        "slide": number, "mode": "mechanism", "mechanism": {
            "layout": "chain", "nodes": ["filter", "tank", "building"], "links": [
                {"label": "sends", "evidence": "The filter sends clear water to the tank."},
                {"label": "supplies", "evidence": "The tank supplies water to the building."},
            ],
        },
    }]}


def test_beginner_plan_uses_anchored_explanation_and_reads_later_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    chapter = Deck(id="abcd98765432", name="Water", kind="pdf", slides=[_slide(1), _slide(11)])
    chapter.slides[0].elements[0].text = "Water enters through the valve before the valve opens all the way."
    good = {"section": "Flow", "source_excerpt": "The filter sends clear water to the tank.",
            "learner_question": "Where does the filtered water go?", "explanation_move": "Trace the water to the tank.",
            "visual_opportunity": "Show where the flow enters the tank."}
    bad = {**good, "section": "Unanchored", "source_excerpt": "The pipe extends ten meters below the pump."}

    def ask(_system, user, _context):
        assert "Page 11" in user
        return LLMResult(text=json.dumps({"teaching_sequence": [good, bad]}))

    lesson = pedagogical_planner.plan_pedagogy(chapter, [1, 11], ask=ask, beginner_teaching=True)
    assert not pedagogical_planner.lesson_focus(lesson, [chapter.slides[0]])
    focus = pedagogical_planner.lesson_focus(lesson, [chapter.slides[1]])
    assert "Where does the filtered water go?" in focus
    assert "Unanchored" not in focus


def test_text_only_prose_after_long_paragraph_is_available_as_exact_diagram_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    slide = _slide(2)
    slide.elements[0].text = (
        "Background material for the lesson. " * 15
        + "The filter sends clear water to the tank. The tank supplies water to the building."
    )
    deck = Deck(id="a01234567890", name="Flow.pdf", kind="pdf", slides=[slide])

    def ask(_system, user, _context):
        import re

        reply = _proposal(2)
        for link in reply["visuals"][0]["mechanism"]["links"]:
            match = re.search(r"\[(L\d+)\] " + re.escape(link["evidence"]), user)
            assert match is not None
            link["evidence"] = match.group(1)
        return LLMResult(text=json.dumps(reply))

    updated, report = visual_progress.enrich(deck, Theme(), ask, teaching_slides=[2])
    assert report["mechanisms"] == 1
    assert (tmp_path / updated.id / updated.slides[0].figures[0].file).is_file()


def test_a_rejected_visual_proposal_triggers_focused_recovery(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    slide = _slide(1)
    slide.elements[0].text += " The filter receives the incoming water; feedback is measured after treatment."
    deck = Deck(id="a01234567890", name="Flow.pdf", kind="pdf", slides=[slide])

    def ask(_system, _user, context):
        reply = _proposal(1)
        if context["mode"] == "visual_progress":
            reply["visuals"][0]["mechanism"]["links"][0]["evidence"] = "The filter destroys the entire tank."
        else:
            assert context["mode"] == "visual_progress_focused"
        return LLMResult(text=json.dumps(reply))

    updated, report = visual_progress.enrich(deck, Theme(), ask, teaching_slides=[1])
    assert report["focused_retry"] and report["mechanisms"] == 1
    assert updated.slides[0].figures


def test_explicit_input_output_prose_creates_a_figure_without_image_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    slides = [SlideIR(number=number, title="Measuring sound", elements=[
        SlideElement(id=f"e{number}", kind="text", text=wording)
    ]) for number, wording in [(1, "An ADC converts an input voltage into an output code."),
                               (2, "An ADC cannot convert every possible input into a valid output.")]]
    deck = Deck(id="a01234567890", name="Measurements.pdf", kind="pdf", slides=slides)
    updated, report = visual_progress.enrich(deck, Theme(), lambda *_: LLMResult(text='{"visuals":[]}'),
                                             teaching_slides=[1, 2])
    assert report["source_transformations"] == 1
    assert report["slides"][0]["mechanism"]["nodes"] == ["input voltage", "ADC", "output code"]
    assert not updated.slides[1].figures


def test_parallel_illustration_preserves_both_branches_and_outputs(tmp_path, monkeypatch):
    from xml.etree import ElementTree

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    statements = ["The manifold feeds the Northern canal.", "The manifold feeds the Southern canal.",
                  "The Northern canal supplies the basin.", "The Southern canal supplies the basin."]
    slide = SlideIR(number=1, title="Irrigation", elements=[
        SlideElement(id="e1", kind="text", text=" ".join(statements))])
    deck = Deck(id="a01234567890", name="Irrigation.pdf", kind="pdf", slides=[slide])
    output, report = visual_progress.enrich(deck, Theme(), lambda *_: LLMResult(text=json.dumps({
        "schema_version": 1, "visuals": [{"slide": 1, "mode": "mechanism", "mechanism": {
            "layout": "parallel", "nodes": ["Manifold", "Northern canal", "Southern canal", "Basin"],
            "links": [{"label": verb, "evidence": f"L{number}"}
                      for number, verb in enumerate(["feeds", "feeds", "supplies", "supplies"], start=1)],
        }}],
    })), teaching_slides=[1])
    assert report["slides"][0]["link_verification"] == "ordered_source"
    svg = (tmp_path / output.id / output.slides[0].figures[0].file).read_text(encoding="utf-8")
    visible = " ".join(element.text or "" for element in ElementTree.fromstring(svg).iter("{http://www.w3.org/2000/svg}text"))
    assert all(node in visible for node in ["Manifold", "Northern canal", "Southern canal", "Basin"])
    assert svg.count("Z\"") == 4


def test_chain_does_not_imply_that_one_addend_becomes_the_other():
    statement = "The position vector is added to the token embedding to create the encoder input."
    proposal = visual_progress.SourceMechanismV1.model_validate({
        "layout": "chain", "nodes": ["Position vector", "Token embedding", "Encoder input"],
        "links": [{"label": "added to", "evidence": statement}, {"label": "creates", "evidence": statement}],
    })
    assert not proposal.anchored_to([statement])


def test_explicitly_numbered_procedures_create_figures_when_the_model_is_silent(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    procedure = ("The framework has 4 steps: (1) Sample collection gathers material; (2) Sorting separates it; "
                 "(3) Analysis evaluates each sample; (4) Review checks the result.")
    unordered = procedure.replace("4 steps", "4 limitations")
    deck = Deck(id="a01234567890", name="Sampling.pdf", kind="pdf", slides=[
        SlideIR(number=n, title="Framework", elements=[SlideElement(id=f"e{n}", kind="text", text=body)])
        for n, body in enumerate([procedure, unordered], 1)
    ])
    result, report = visual_progress.enrich(deck, Theme(), lambda *_: LLMResult(text='{"visuals":[]}'),
                                            teaching_slides=[1, 2])
    assert len(result.slides[0].figures) == 1
    assert not result.slides[1].figures
    assert report["slides"][0]["link_verification"] == "explicit_source_steps"


def test_teaching_vector_uses_source_links_and_keeps_late_slide_eligible(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    deck = Deck(id="abcd98765432", name="Water", kind="pdf", slides=[_slide(i) for i in range(1, 27)])
    source = tmp_path / deck.id
    source.mkdir()
    (source / "example.png").write_bytes(b"source figure")
    deck.slides[0].figures.append(Figure(id="s1f1", file="example.png", width=10, height=10))
    deck.slides[25].figures.append(Figure(id="s26f1", file="unselected.png", width=10, height=10))

    def ask(system, _user, context):
        assert "first-time learner" in system
        assert "s26f1" not in context["figures"]
        row = _proposal(25) if 25 in context["slides"] else {"visuals": []}
        return LLMResult(text=json.dumps(row))

    output, report = visual_progress.enrich(deck, Theme(), ask, teaching_slides=list(range(1, 26)))
    assert report["mechanisms"] == 1
    assert 25 in report["considered_slides"] and 1 not in report["considered_slides"]
    assert output.id != deck.id and not deck.slides[24].figures
    assert (tmp_path / output.id / "example.png").read_bytes() == b"source figure"
    figure = output.slides[24].figures[0]
    text = (tmp_path / output.id / figure.file).read_text(encoding="utf-8")
    assert all(word in text for word in ("filter", "sends", "tank", "supplies", "building"))
    assert text.count("<path") == 4


def test_teaching_vector_rejects_reversed_arrows_and_disallowed_categories(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    deck = Deck(id="abcd98765432", name="Water", kind="pdf", slides=[_slide(1)])
    reply = _proposal(1)
    reply["visuals"][0]["mechanism"]["nodes"].reverse()
    _, report = visual_progress.enrich(deck, Theme(), lambda *_: LLMResult(text=json.dumps(reply)),
                                       teaching_slides=[1])
    assert report["rejected"] == [{"slide": 1, "reason": "unsupported_mechanism_links"}]
    _, report = visual_progress.enrich(deck, Theme(), lambda *_: LLMResult(text=json.dumps(_proposal(1))),
                                       allowed_categories={"charts"}, teaching_slides=[1])
    assert report["rejected"] == [{"slide": 1, "reason": "category_excluded"}]
    assert not deck.slides[0].figures


def test_visual_planner_retries_a_shortlist_after_an_empty_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    slide = _slide(1)
    slide.elements.append(SlideElement(id="focus", kind="text", text="The controller receives a reading and then updates the set point."))
    deck = Deck(id="a01234567890", name="Water.pdf", kind="pdf", slides=[slide])
    def ask(_system, _user, context):
        reply = _proposal(1) if context["mode"] == "visual_progress_focused" else {"visuals": []}
        return LLMResult(text=json.dumps(reply))

    _, result = visual_progress.enrich(deck, Theme(), ask, teaching_slides=[1])
    assert result["focused_retry"]
    assert result["mechanisms"] == 1


def test_visual_planner_draws_an_explicit_source_sequence_without_guessing_the_direction(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    slide = _slide(1)
    slide.elements = [SlideElement(id="example", kind="text", text="Each stage uses the previous output (e.g. outline → validate → generate document).")]
    deck = Deck(id="a01234567890", name="Design.pdf", kind="pdf", slides=[slide])
    def ask(*_):
        raise AssertionError("A source arrow sequence needs no model call")

    updated, result = visual_progress.enrich(deck, Theme(), ask, teaching_slides=[1])
    assert updated.slides[0].figures
    assert result["source_sequences"] == 1
    assert result["slides"][0]["link_verification"] == "explicit_source_arrows"
    assert result["slides"][0]["mechanism"]["nodes"] == ["outline", "validate", "generate document"]


def test_reverse_dependency_label_is_excluded_from_forward_flow_review(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    slide = _slide(1)
    reply = _proposal(1)
    reply["visuals"][0]["mechanism"]["links"][0]["label"] = "uses output of"
    deck = Deck(id="a01234567890", name="Water.pdf", kind="pdf", slides=[slide])

    def ask(_system, _user, context):
        assert context["mode"] == "visual_progress"
        return LLMResult(text=json.dumps(reply))

    updated, result = visual_progress.enrich(deck, Theme(), ask, teaching_slides=[1])
    assert not updated.slides[0].figures
    assert result["rejected"] == [{"slide": 1, "reason": "unsupported_mechanism_links"}]


def test_approved_mechanism_renders_and_survives_powerpoint(tmp_path, monkeypatch):
    from pipeline import figures, pptx_export, pptx_validate
    from pipeline.checks import LayoutChecker
    from pipeline.knobs import defaults
    from pipeline.pipeline import evaluate
    from pipeline.schemas import SlideSpec

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    theme = Theme()
    deck = Deck(id="abcd98765432", name="Water", kind="pdf", slides=[_slide(1)])
    updated, _ = visual_progress.enrich(deck, theme, lambda *_: LLMResult(text=json.dumps(_proposal(1))),
                                        teaching_slides=[1])
    assets = figures.sources(tmp_path / updated.id, updated.slides)
    assets["s1p1"]["place"] = "right"
    knobs = {**defaults(), "enhancement": "pdf_enhance"}
    spec = SlideSpec(layout="bullets", title="Where filtered water goes", items=[
        "The filter removes sediment. Clear water then flows to the tank before the building uses it.",
    ])
    with LayoutChecker() as browser:
        assert browser.available, browser.reason
        outcome = evaluate(spec.model_dump_json(), updated.slides[0], 1, theme, knobs, browser, False, assets)
        assert 'data-figure="s1p1"' in outcome["html"]
        layout = next(check for check in outcome["checks"] if check["name"] == "layout")
        assert layout["status"] == "pass"
        assert layout["figure_sizes"][0]["height"] >= 120
        data = pptx_export.build([outcome["html"]], browser, profile="native_powerpoint")
    assert pptx_validate.validate_pptx(data, profile="native_powerpoint")["passed"]
    with ZipFile(BytesIO(data)) as file:
        assert any(name.startswith("ppt/media/") for name in file.namelist())


def test_formula_visuals_are_drawn_even_if_the_model_has_no_proposals(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    sum_slide = SlideIR(number=1, title="Weighted estimate", elements=[
        SlideElement(id="e1", kind="text", text="Take the weighted sum of the readings using the weights:"),
        SlideElement(id="e2", kind="text", text="r = ∑_i w_i v_i."),
    ])
    parallel_slide = SlideIR(number=2, title="Parallel image processing", elements=[
        SlideElement(id="a", kind="text", text="1. Split the input into tiles."),
        SlideElement(id="b", kind="text", text="2. Process the tiles in parallel."),
        SlideElement(id="c", kind="text", text="3. Join the processed tiles."),
    ])
    deck = Deck(id="abcd98765432", name="Data processing", kind="pdf", slides=[sum_slide, parallel_slide, _slide(3)])
    new, report = visual_progress.enrich(deck, Theme(), lambda *_: LLMResult(text='{"visuals": []}'),
                                         teaching_slides=[1, 2, 3])
    assert report["formula_structures"] == 2
    assert [row["mode"] for row in report["slides"]] == ["weighted_sum", "parallel_paths"]
    strings = [(tmp_path / new.id / slide.figures[0].file).read_text(encoding="utf-8") for slide in new.slides[:2]]
    assert "Add the results" in strings[0]
    assert "Run independently" in strings[1]
    assert not new.slides[2].figures


def test_native_timeline_omits_only_the_duplicate_generated_graphic():
    from pipeline.knobs import defaults
    from pipeline.pipeline import evaluate
    from pipeline.schemas import SlideSpec

    slide = _slide(1)
    slide.figures = [
        Figure(id="s1v1", file="timeline.svg", width=680, height=280, vision_kind="edu_visual"),
        Figure(id="s1f1", file="original.png", width=680, height=280, vision_kind="chart"),
    ]
    knobs = {**defaults(), "enhancement": "pdf_enhance", "_edu_visual_types": {"s1v1": "timeline"}}
    spec = SlideSpec(layout="timeline", title="Treatment milestones", items=["1990: Opened", "2004: Expanded"])
    out = evaluate(spec.model_dump_json(), slide, 1, Theme(), knobs, None, False)
    assert out["spec"]["figures"] == ["s1f1"]
    assert out["suppressed_figures"] == ["s1v1"]


def test_named_math_operators_and_nested_exponents_render_as_mathml():
    from pipeline import board_math

    expression = "Attention(Q, K, V) = softmax((Q K^T) / (√d_k)) V"
    rendered = board_math.inline_html(expression)
    assert "<mfrac>" in rendered and "<msup>" in rendered and "<msqrt>" in rendered
    assert r"\operatorname{softmax}\left(\frac" in board_math.to_latex(expression)
    rendered = board_math.inline_html("A_(m, n) = (e^(score(m, n))) / (∑_j e^(score(m, j)))")
    assert "<mfrac>" in rendered and "<msup>" in rendered and "<msub>" in rendered
    example = "Weights: normalize the input scores: A_(m,n) = (e^(score(m,n)))/(∑_j e^(score(m,j)))."
    rendered = board_math.inline_html(example)
    assert "normalize the input scores:" in rendered and "<mfrac>" in rendered
    assert "A_(m,n)" not in rendered


def test_a_formula_at_the_start_of_a_figure_caption_and_its_explanation_both_render():
    from pipeline import board_math

    caption = ("A_(m,n) = (e^(score(m,n)))/(∑_j e^(score(m,j))). Context vector: take the weighted "
               "sum of the Value vectors: z_m = ∑_n A_(m,n) v_n, forming the new token representation.")
    shown = board_math.inline_html(caption)
    assert "<mfrac>" in shown and shown.count('class="math-eq block"') == 2
    assert "Context vector: take the weighted sum" in shown and "forming the new token representation" in shown


def test_splitting_keeps_a_formula_with_the_step_that_explains_it():
    from pipeline import split

    lines = [
        {"id": "1.1", "text": "Take the weighted sum of the readings using the weights:"},
        {"id": "1.2", "text": "r = ∑_i w_i v_i."},
        {"id": "1.3", "text": "The result is used by the downstream system."},
    ]
    plan = [
        {"title": "Weighted sum", "lines": ["1.1"], "figures": []},
        {"title": "Downstream system", "lines": ["1.2", "1.3"], "figures": []},
    ]
    checked, _ = split.check(plan, lines, "Weighted sum", 200)
    assert [row["lines"] for row in checked] == [["1.1", "1.2"], ["1.3"]]
    original = {"title": "Weighted sum", "lines": [line["id"] for line in lines], "figures": []}
    parts = split.halves(original, {line["id"]: line["text"] for line in lines})
    assert parts[0]["lines"] == ["1.1", "1.2"]


def test_feedback_links_use_source_line_ids_and_independent_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    slide = SlideIR(number=1, title="Temperature measurement", elements=[
        SlideElement(id="a", kind="text", text="The controller sends a request to the meter to read the room temperature."),
        SlideElement(id="b", kind="text", text="The measured temperature is returned to the controller by the meter."),
    ])
    deck = Deck(id="abcd98765432", name="Feedback.pdf", kind="pdf", slides=[slide])

    def ask(_system, user, context):
        if context["mode"] == "visual_link_review":
            assert "measured temperature" in user
            return LLMResult(text='{"reviews":[{"slide":1,"approved_links":[0,1]}]}')
        assert "[L1]" in user and "[L2]" in user
        return LLMResult(text=json.dumps({"schema_version": 1, "visuals": [{
            "slide": 1, "mode": "mechanism", "mechanism": {"layout": "feedback", "nodes": ["Controller", "Meter"],
                "links": [{"label": "Read request", "evidence": "L1"},
                          {"label": "Temperature reading", "evidence": "L2"}]},
        }]}))

    updated, report = visual_progress.enrich(deck, Theme(), ask, teaching_slides=[1])
    assert report["approved_reviewed_mechanisms"] == 1
    assert report["slides"][0]["link_verification"] == "independent_review"
    figure = updated.slides[0].figures[0]
    svg = (tmp_path / updated.id / figure.file).read_text(encoding="utf-8")
    assert " H667.0" in svg and " H333.0" in svg
