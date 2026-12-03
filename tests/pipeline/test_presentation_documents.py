"""A PDF that presents a project (a defense, a report) is understood as one: not maths because it says "PDF",
not split into continuation slides, no second cover, its own course code, and no unrelated references
(SlideShift defense PDF, run 2b51a1ea0fdd, 3 December 2026)."""
from __future__ import annotations

from types import SimpleNamespace

from pipeline import academic_sources, identity, split, subject_classifier
from pipeline.schemas import Deck, SlideElement, SlideIR


def _slide(number, title, lines):
    return SlideIR(number=number, title=title, elements=[SlideElement(id=f"s{number}e{k}", kind="text", text=line)
                                                         for k, line in enumerate(lines)])


COVER = _slide(1, "FINAL PROJECT DEFENSE", [
    "SlideShift", "An agentic workspace for transforming university teaching material",
    "Zahraa Salloum and Razan Al Moughrabi", "EECE 503P / 798S Agentic Systems", "Dr. Ammar Mohanna",
    "American University of Beirut", "Fall 2026"])
BODY = [
    _slide(2, "User and purpose", ["The lecturer uploads a PDF and reviews the slides.", "Our system keeps the PDF figures."]),
    _slide(3, "Results", ["Five PDF holdout decks against a raw HTML baseline.", "The evaluation used 27 runs.",
                          "We measured cost per PDF."]),
    _slide(4, "Limitations and threats", ["Threats: untrusted PDF text.", "Failure analysis from the failure matrix.",
                                          "Live demonstration of the project.", "Rubric and repository."]),
]
DEFENSE = Deck(id="d", name="SlideShift Final Defense.pdf", kind="pdf", slides=[COVER, *BODY])


def test_a_project_defense_is_a_presentation_about_software_not_a_maths_lab():
    result = subject_classifier.classify(DEFENSE, [1, 2, 3, 4])
    assert result["archetype"] == "project_presentation"
    assert result["subject"] != "mathematics_statistics"
    assert result["resolved_mode"] == "faithful_conversion"


def test_a_lecture_is_still_a_lecture():
    lecture = Deck(id="l", name="Probability.pdf", kind="pdf", slides=[_slide(1, "Random variables", [
        "A random variable has a probability distribution.", "The density integrates to one.",
        "The variance is the expectation of the squared deviation."])])
    result = subject_classifier.classify(lecture, [1])
    assert result["subject"] == "mathematics_statistics" and result["archetype"] != "project_presentation"


def test_one_procedure_does_not_make_a_lab_protocol():
    deck = Deck(id="p", name="x.pdf", kind="pdf", slides=[_slide(1, "Steps", ["The procedure checks the output."])])
    assert subject_classifier.classify(deck, [1])["archetype"] != "lab_protocol"


def test_the_document_s_own_cover_and_course_are_found():
    assert identity.is_cover(COVER)
    assert identity.course_code(COVER) == "EECE 503P / 798S"
    assert not identity.is_cover(BODY[0])


def test_a_presentation_page_is_never_split(monkeypatch):
    planned = []

    def fake_plan(deck, slide, limit, ask, fits, teaching_focus=""):
        planned.append(slide.number)
        return [], {"page": slide.number, "calls": 0, "input_tokens": 0, "output_tokens": 0, "status": "x",
                    "findings": [], "error": "", "cut_to_fit": 0}

    monkeypatch.setattr(split, "plan_page", fake_plan)
    monkeypatch.setattr(split, "slide_shaped", lambda deck, number: False)
    heavy = _slide(1, "Results", ["word " * 25] * 10)          # 250 words
    light = _slide(2, "Purpose", ["word " * 25] * 8)           # 200 words
    deck = Deck(id="h", name="defense.pdf", kind="pdf", slides=[heavy, light])
    new, record = split.split(deck, [1, 2], 150, lambda *a: None, None, pedagogy={"archetype": "project_presentation"})
    # One slide per page: what does not fit beside the visual goes to the speaker notes (run a35f8619016d).
    assert planned == [] and new is None and record == {}


def test_an_unrelated_reference_is_dropped_and_a_judged_one_kept():
    deck = SimpleNamespace(slides=[SimpleNamespace(number=7, title="The visual choice on the wizard")])
    items = [{"slide": 7, "current_generated": "The wizard provides options to control how visuals are handled.",
              "original_source": "", "verification_status": "ai_explanation", "reason": "x", "references": [
                  {"title": "\"Harry - yer a wizard\""},
                  {"title": "How Do Data Analysts Respond to AI Assistance? A Wizard-of-Oz Study"},
                  {"title": "Some paper", "stance": "supports"}]}]
    assert academic_sources.keep_relevant_references(items, deck) == 2
    assert [ref["title"] for ref in items[0]["references"]] == ["Some paper"]


def test_a_presentation_page_with_many_short_lines_is_not_split(monkeypatch):
    """The lecture rules (more than 14 lines, or lines that do not fit as plain bullets) split 13 of 14 pages."""
    lines = [f"Row {k}: short cell" for k in range(20)]
    deck = Deck(id="t", name="defense.pdf", kind="pdf", slides=[_slide(1, "Results", lines)])
    monkeypatch.setattr(split, "slide_shaped", lambda deck, number: False)
    new, record = split.split(deck, [1], 150, lambda *a: None, lambda *a: False,
                              pedagogy={"archetype": "project_presentation"})
    assert new is None and record == {}


def test_results_become_a_chart_of_the_slide_s_own_numbers():
    """Results shown only as tables (presentation feedback): a chart, drawn by code, of numbers on the slide."""
    from pipeline import visual_progress as vp
    from pipeline.schemas import Theme
    lines = ["Measure PDF to Slides Raw HTML baseline", "Output slides passing every check 112 of 113 (99%) 14 of 86 (16%)"]
    plan = vp.parse_plan('{"schema_version": 1, "visuals": [{"slide": 9, "mode": "chart", "title": "Passing", '
                         '"unit": "%", "categories": ["PDF to Slides", "Raw HTML baseline"], '
                         '"series": [{"name": "Passing", "values": [99, 16]}]}]}', {9}, set())
    chart = plan[0]["chart"]
    assert vp.chart_problem(chart, lines) == ""
    invented = {**chart, "series": [{"name": "Passing", "values": [99, 20]}]}
    assert "20" in vp.chart_problem(invented, lines)
    svg, width, height = vp.chart_svg(chart, Theme(primary="#840032", accent="#0b6e85", text="#1f2937",
                                                   background="#ffffff"))
    assert "99%" in svg and "16%" in svg and "Raw HTML baseline" in svg and "#840032" in svg


def test_a_presentation_keeps_the_authors_sentences_without_a_teaching_prose_failure(monkeypatch):
    """Run 2165cfcb578b: four defense slides failed "teaching prose" for keeping the authors' sentences."""
    import pipeline.checks as checks
    monkeypatch.setattr(checks, "check_teaching_prose",
                        lambda html, texts: {"name": "teaching_prose", "status": "fail", "findings": []})
    html = "<html><body><h1>Results</h1><p>The lecturer rated every run usable.</p></body></html>"
    colors = {"primary": "#000000", "accent": "#111111", "text": "#000000", "background": "#ffffff"}
    from pipeline import knobs as knob_list
    knobs = {**knob_list.defaults(), "enhancement": "pdf_enhance", "output_mode": "template"}
    lecture, _ = checks.run_checks(html, ["The lecturer rated every run usable."], colors, knobs, None)
    defense, _ = checks.run_checks(html, ["The lecturer rated every run usable."], colors,
                                   {**knobs, "_presentation": True}, None)
    assert "teaching_prose" in {r["name"] for r in lecture}
    assert "teaching_prose" not in {r["name"] for r in defense}
