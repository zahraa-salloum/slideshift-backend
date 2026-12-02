"""Row 261: a check that failed or warned could not be accepted, so a slide the lecturer was happy
with
stayed failed or in review. Accept anyway works the same in slides, creative slides and lectures."""

import pytest

from app.schemas.editor import CheckOut, EditorItem
from app.services.editor_service import _apply_accepted
from pipeline import edits, pipeline
from tests.pipeline.test_edits import finished_run


def item(key: str, state: str, *checks: tuple[str, str], ai_text: int = 0) -> EditorItem:
    return EditorItem(
        key=key,
        number=1,
        title="t",
        kind="bullets",
        source_slides=[1],
        state=state,
        deleted=False,
        edited=False,
        figures=0,
        figure_ids=[],
        unapproved_ai_text=ai_text,
        checks=[CheckOut(name=n, label=n, status=s, summary="") for n, s in checks],
    )


def test_an_accepted_check_no_longer_fails_or_holds_its_slide():
    slide = item("4", "fail", ("structure", "fail"), ("format", "pass"))
    screen = item("s7", "fail", ("added_text", "fail"), ("ai_text", "warn"))
    page = [CheckOut(name="colors", label="c", status="fail", summary="")]
    out = _apply_accepted(
        [slide, screen], page, {("4", "structure"), ("s7", "added_text"), ("page", "colors")}
    )
    assert slide.state == "pass"
    assert slide.checks[0].accepted
    assert slide.checks[0].status == "fail"
    assert screen.state == "review"  # its warning is still open
    assert out[0].accepted


def test_a_slide_with_no_usable_reply_stays_failed():
    broken = item("2", "fail", ("added_text", "warn"))
    _apply_accepted([broken], [], {("2", "added_text")})
    assert broken.state == "fail"


def test_accepting_changes_no_page_and_can_be_taken_back_or_undone(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    monkeypatch.setattr(
        edits, "_rebuild", lambda *a, **k: pytest.fail("accepting must not rebuild")
    )
    run = edits.add(
        run_id, {"action": "accept_check", "item": "3", "check": "structure", "repeat": 1}
    )
    assert edits.accepted_checks(run["edits"]) == {("3", "structure")}
    run = edits.add(
        run_id,
        {"action": "accept_check", "item": "3", "check": "structure", "accept": False, "repeat": 1},
    )
    assert edits.accepted_checks(run["edits"]) == set()
    run = edits.undo(run_id, 1)
    assert edits.accepted_checks(pipeline.get_run(run_id)["edits"]) == {("3", "structure")}
    with pytest.raises(edits.EditError, match="check to accept"):
        edits.add(
            run_id, {"action": "accept_check", "item": "../x", "check": "structure", "repeat": 1}
        )
