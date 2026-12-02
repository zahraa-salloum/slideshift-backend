"""The redacted evaluation traces (scripts/export_traces.py): no deck text, the same numbers."""

import json

from scripts import evaluation_results, export_traces

SECRET = "The lecturer wrote this private sentence about Diffie Hellman key exchange on slide two"


def fake_run() -> dict:
    """A finished Slides run of two slides: one passed, one failed on lost text."""

    def check(name: str, status: str, findings: list[str]) -> dict:
        return {
            "name": name,
            "label": "No lost text" if name == "lost_text" else "Valid output",
            "status": status,
            "summary": f"Lost: {SECRET}" if findings else "Every word kept",
            "findings": findings,
            "recall": 0.5 if findings else 1.0,
        }

    def result(slide: int, status: str, findings: list[str]) -> dict:
        checks = [check("format", "pass", []), check("lost_text", status, findings)]
        return {
            "slide": slide,
            "repeat": 1,
            "status": status,
            "error": "",
            "error_type": "",
            "raw": json.dumps({"title": "Key exchange", "items": [SECRET]}),
            "text": SECRET,
            "spec": {"layout": "two_column", "title": "Key exchange", "items": [SECRET]},
            "checks": checks,
            "attempts": [
                {
                    "kind": "generate",
                    "raw": SECRET,
                    "checks": {c["name"]: c["status"] for c in checks},
                    "input_tokens": 500,
                    "output_tokens": 100,
                    "latency": 1.5,
                    "errors": [f"could not place {SECRET}"] if findings else [],
                }
            ],
            "input_tokens": 500,
            "output_tokens": 100,
            "latency": 1.5,
            "calls": 1,
        }

    return {
        "id": "abcdef123456",
        "status": "done",
        "label": "Chapter 10 private project",
        "deck_name": "ch10.pdf",
        "model": "models/gemini-3.5-flash-lite",
        "slides": [1, 2],
        "slide_input": {"1": "Key exchange", "2": SECRET},
        "document_ir": {"sections": [SECRET], "concepts": ["a", "b"], "strategy": {"x": SECRET}},
        "progress": {"message": SECRET},
        "results": [result(1, "pass", []), result(2, "fail", [f"missing: {SECRET}"])],
        "summary": {
            "cost": 0.01,
            "wall_seconds": 12.0,
            "checks": {"lost_text": {"label": "No lost text", "pass": 1, "fail": 1}},
        },
    }


def test_a_trace_holds_no_deck_text_and_no_project_name():
    trace = export_traces.redact(fake_run())
    text = json.dumps(trace)
    assert "private sentence" not in text
    assert "Diffie" not in text
    assert "Chapter 10" not in text
    assert "ch10.pdf" not in text
    assert export_traces.leaks(fake_run(), trace) == []


def test_a_trace_keeps_the_decisions_checks_and_numbers():
    trace = export_traces.redact(fake_run())
    failed = trace["results"][1]
    assert failed["spec"]["layout"] == "two_column"
    assert [c["status"] for c in failed["checks"]] == ["pass", "fail"]
    assert failed["checks"][1]["label"] == "No lost text"
    assert failed["checks"][1]["recall"] == 0.5
    assert failed["attempts"][0]["checks"] == {"format": "pass", "lost_text": "fail"}
    assert failed["attempts"][0]["input_tokens"] == 500
    assert trace["redaction"]["slide_states"] == {"1": "pass", "2": "fail"}


def test_a_fingerprint_matches_the_deck_text_it_replaced():
    trace = export_traces.redact(fake_run())
    assert trace["slide_input"]["2"] == export_traces.fingerprint(SECRET)
    assert trace["slide_input"]["2"]["words"] == len(SECRET.split())


def test_a_trace_gives_the_same_numbers_as_the_full_record():
    run = fake_run()
    assert evaluation_results.measure(export_traces.redact(run)) == evaluation_results.measure(run)


def test_deck_text_left_in_a_trace_stops_the_export():
    # A field kept as it is by mistake must be caught by the word run comparison.
    run = fake_run()
    trace = export_traces.redact(run)
    trace["slide_input"] = run["slide_input"]
    assert export_traces.leaks(run, trace)
