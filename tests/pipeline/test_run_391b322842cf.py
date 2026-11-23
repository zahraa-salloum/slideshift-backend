"""Run 391b322842cf (EECE 490 C2, interactive lecture, 117 slides in 6 parts).

Row 313: the figures were read before planning, but the processing page showed it under "Plan the
lecture", as if they were never read first.
Row 314: one figure section with no figure (section 31) failed the joined plan, so after six parts
were planned the lecture had no page at all.
"""
import json

from pipeline import errors, lesson


def _plan(*sections: dict) -> str:
    return json.dumps({"title": "C2", "subtitle": "", "sections": list(sections)})


TEXT = {"component": "text", "heading": "Missing values", "text": "Fill or drop them.", "source_slides": [3],
        "reason": "r"}


def test_a_figure_section_with_nothing_to_show_is_left_out_not_failed():
    empty = {"component": "figure", "heading": "Distribution", "figures": [], "source_slides": [31], "reason": "r"}
    plan, notes = lesson.parse_plan(_plan(TEXT, empty), ["text", "figure"])
    assert plan is not None and [section.component for section in plan.sections] == ["text"]
    assert any(errors.reply_type(note) == "figure_dropped" for note in notes)
    # A figure section with a caption keeps its place, and the rule for it stands.
    captioned = {**empty, "text": "A histogram of ages."}
    plan, problems = lesson.parse_plan(_plan(TEXT, captioned), ["text", "figure"])
    assert plan is None and any("needs at least one figure id" in problem for problem in problems)


def test_reading_the_figures_is_reported_as_it_goes(monkeypatch):
    from pipeline import pipeline
    from pipeline.schemas import Deck

    run = {"id": "r", "model": "m", "knobs": {"figure_mode": "rebuild"}, "progress": {"message": ""}}
    seen = []

    def rebuild(slides, figures, provider, model, knobs, deck_dir, call, cancelled, progress):
        progress("Reading figure 1 of 3 (s1f1)")
        seen.append(dict(run["progress"]["figures"]))
        progress("Reading figure 3 of 3 (s3f1)")
        seen.append(dict(run["progress"]["figures"]))
        return []

    monkeypatch.setattr(pipeline.diagrams, "rebuild", rebuild)
    monkeypatch.setattr(pipeline, "_save", lambda run: None)
    pipeline._rebuild_figures(run, Deck(id="d", name="d", kind="pdf", slides=[]), {}, [], {"a": {}, "b": {}, "c": {}})
    assert seen == [{"done": 0, "total": 3}, {"done": 2, "total": 3}]
    assert run["progress"]["figures"] == {"done": 3, "total": 3}
