"""The only code that talks to the copied pipeline package while a run executes.

Keeping this boundary small means the worker can be tested with a fake runner, and a
change in the lab's run format touches one file.
"""

from typing import Any, Protocol


class PipelineRunner(Protocol):
    def start(self, request: dict[str, Any]) -> str: ...

    def poll(self, run_id: str) -> dict[str, Any] | None: ...

    def cancel(self, run_id: str) -> None: ...


class LabPipeline:
    """Runs the lab pipeline in this process. It starts its own thread per run."""

    def start(self, request: dict[str, Any]) -> str:
        from pipeline import pipeline
        from pipeline.schemas import RunRequest

        run = pipeline.start_run(RunRequest.model_validate(request))
        return str(run["id"])

    def poll(self, run_id: str) -> dict[str, Any] | None:
        from pipeline import config, pipeline

        state: dict[str, Any] | None = pipeline.get_run(run_id)
        if state is not None and state.get("status") == "running":
            # The pipeline prices a run when it ends. Price the tokens used so far as well.
            results = state.get("results", [])
            tokens_in = sum(int(r.get("input_tokens") or 0) for r in results)
            tokens_out = sum(int(r.get("output_tokens") or 0) for r in results)
            provider = config.get_provider(state["provider"])
            state["cost"] = pipeline.cost_fields(
                provider, state["model"], tokens_in, tokens_out, 0
            )["cost"]
        return state

    def cancel(self, run_id: str) -> None:
        from pipeline import pipeline

        pipeline.cancel_run(run_id)


def result_state(result: dict[str, Any]) -> str:
    """One pipeline result as a slide state: pass, review (a check warned) or fail."""
    if result.get("status") in ("fail", "error"):
        return "fail"
    if any(check.get("status") == "warn" for check in result.get("checks", [])):
        return "review"
    return "pass"


def slide_states(pipeline_run: dict[str, Any]) -> dict[str, str]:
    """Slide number to state. A lesson is one result (slide 0) that covers every slide."""
    states: dict[str, str] = {}
    for result in pipeline_run.get("results", []):
        state = result_state(result)
        if result.get("slide") == 0:
            for number in pipeline_run.get("slides", []):
                states[str(number)] = state
        else:
            states[str(result["slide"])] = state
    return states
