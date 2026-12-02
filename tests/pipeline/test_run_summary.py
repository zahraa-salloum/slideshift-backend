import pytest

from pipeline.pipeline import summarise


@pytest.mark.parametrize(
    ("pedagogy", "expected_calls", "expected_input", "expected_output", "expected_cost"),
    [
        ({"calls": 1, "input_tokens": 812, "output_tokens": 401}, 5, 7782, 1267, 0.005502),
        ({"calls": 0, "input_tokens": 0, "output_tokens": 0}, 4, 6970, 866, 0.004256),
        (None, 4, 6970, 866, 0.004256),
    ],
)
def test_slide_run_summary_counts_teaching_plan(
    pedagogy, expected_calls, expected_input, expected_output, expected_cost
):
    # Stage usage from the two-slide Academic Verification live regression.
    attempt = {"kind": "generate", "input_tokens": 1646, "output_tokens": 228, "retries": 0}
    run = {
        "model": "test-model",
        "results": [
            {
                "slide": number,
                "status": "pass",
                "text": "",
                "has_html": True,
                "checks": [],
                "attempts": [attempt],
                "calls": 1,
                "input_tokens": attempt["input_tokens"],
                "output_tokens": attempt["output_tokens"],
                "latency": 0,
            }
            for number in (1, 2)
        ],
        "scientific_audit": {"calls": 1, "input_tokens": 2633, "output_tokens": 344},
        "visual_progress": {"input_tokens": 1045, "output_tokens": 66},
    }
    if pedagogy is not None:
        run["pedagogical_plan"] = pedagogy
    provider = {"models": [{"id": "test-model", "input_price": 0.30, "output_price": 2.50}]}

    summary = summarise(run, provider, wall_seconds=1)

    assert summary["input_tokens"] == expected_input
    assert summary["output_tokens"] == expected_output
    assert summary["cost"] == expected_cost
    assert summary["calls"] == summary["model_requests"] == expected_calls
