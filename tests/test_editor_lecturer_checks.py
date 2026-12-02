"""Row 297: the editor shows a check without what the lecturer can do nothing about, or sees
elsewhere. Run 859a9ad9dd7f: one unchecked diagram was told three times (banner, Rebuilt diagrams,
Diagrams to compare); slide 25 warned that a figure id on no slide was left out by code."""

from app.services import editor_service
from app.services.pipeline_runner import result_state

UNVERIFIED = {"kind": "unverified", "detail": "s38f1: flow read from a picture ..."}
FALLBACK = {"kind": "diagram_fallback", "detail": "s9f1: original picture used, because ..."}
DROPPED = {
    "kind": "format",
    "detail": "Figure ids that are not figures of these slides were left out by code: s25f1.",
    "error_type": "figure_dropped",
}


def test_an_unchecked_diagram_is_told_once_not_in_rebuilt_diagrams():
    check = {
        "name": "diagrams",
        "label": "Rebuilt diagrams",
        "status": "warn",
        "summary": "1 of 1 figure(s) rebuilt as diagrams, 1 to look at",
        "findings": [UNVERIFIED],
    }
    entry = editor_service._without_waiting({"status": "pass", "checks": [check]})
    (shown,) = entry["checks"]
    assert shown["status"] == "pass"
    assert shown["summary"] == "1 of 1 figure(s) rebuilt as diagrams"
    assert result_state(entry) == "pass"  # Diagrams to compare still holds it for review


def test_a_diagram_left_as_a_picture_still_warns():
    check = {
        "name": "diagrams",
        "label": "Rebuilt diagrams",
        "status": "warn",
        "summary": "1 of 3 figure(s) rebuilt as diagrams, 2 to look at",
        "findings": [UNVERIFIED, FALLBACK],
    }
    shown = editor_service._for_lecturer(check)
    assert shown["status"] == "warn"
    assert shown["summary"].endswith(", 1 to look at")


def test_a_figure_id_left_out_by_code_is_no_warning():
    check = {
        "name": "format",
        "label": "Valid output",
        "status": "warn",
        "summary": DROPPED["detail"],
        "findings": [DROPPED],
    }
    assert editor_service._for_lecturer(check)["status"] == "pass"
    other = {
        "kind": "format",
        "detail": "A broken item of a list was left out by code",
        "error_type": "item_dropped",
    }
    both = editor_service._for_lecturer({**check, "findings": [DROPPED, other]})
    assert both["status"] == "warn"
    assert both["summary"] == other["detail"]
