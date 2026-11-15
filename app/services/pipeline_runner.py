"""The only code that talks to the copied pipeline package while a run executes.

Keeping this boundary small means the worker can be tested with a fake runner, and a
change in the lab's run format touches one file.
"""

import re
from typing import Any, Protocol

_FROM_SLIDE = re.compile(r"\bfrom slide (\d+)\b")
_FIGURE_SLIDE = re.compile(r"^s(\d+)f\d+\b")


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


def failed_slides(checks: list[dict[str, Any]]) -> set[int] | None:
    """The slides whose text went missing, when that is the only reason a lecture page failed.

    None when a failed check can not be traced to a slide (colours, layout, an error): then the
    whole lecture counts as failed."""
    slides: set[int] = set()
    for check in checks:
        if check.get("status") != "fail":
            continue
        found = {
            int(n)
            for finding in check.get("findings") or []
            for n in _FROM_SLIDE.findall(str(finding.get("detail", "")))
        }
        if check.get("name") != "lost_text" or not found:
            return None
        slides |= found
    return slides


def unverified_slides(checks: list[dict[str, Any]]) -> set[int]:
    """The slides with a rebuilt diagram that could not be checked (figure ids are s<slide>f<n>)."""
    return {
        int(match.group(1))
        for check in checks
        if check.get("name") == "diagrams"
        for finding in check.get("findings") or []
        if finding.get("kind") == "unverified"
        and (match := _FIGURE_SLIDE.match(str(finding.get("detail", ""))))
    }


def lesson_slide_state(result: dict[str, Any], number: int, ai_text_slides: set[int]) -> str:
    """One slide of a lecture, by the same rule as the lecture editor's screens.

    The lecture is checked as one page, so a failed page once marked every slide failed while
    the editor showed most screens passed (run 63fe375f6d40: words of slides 27 and 33 changed).
    A failure traced to slides fails only those. A slide needs review when words of it went
    missing, a screen made from it holds AI written text, or it has a rebuilt diagram that
    could not be checked. A failure that names no slide, or
    an error, still fails every slide."""
    checks = result.get("checks") or []
    if result.get("status") == "error":
        return "fail"
    if result.get("status") == "fail":
        failed = failed_slides(checks)
        if failed is None or number in failed:
            return "fail"
    lost = next((c for c in checks if c.get("name") == "lost_text"), {})
    if (lost.get("slide_recall") or {}).get(str(number), 1.0) < 0.999 or number in ai_text_slides:
        return "review"
    return "pass"


def _ai_text_slides(result: dict[str, Any]) -> set[int]:
    """The slides behind every lecture section that holds AI written text (editor_figures)."""
    from app.services.editor_figures import ai_texts

    sections = {
        str(s.get("id")): s.get("source_slides") or []
        for s in (result.get("spec") or {}).get("sections", [])
    }
    keys = {text.item_key for text in ai_texts({"results": [result]}, True, set())}
    return {int(n) for key in keys if key for n in sections.get(key, [])}


def slide_states(pipeline_run: dict[str, Any]) -> dict[str, str]:
    """Slide number to state. A lesson is one result (slide 0) that covers every slide."""
    states: dict[str, str] = {}
    for result in pipeline_run.get("results", []):
        if result.get("slide") == 0:
            with_ai_text = _ai_text_slides(result) | unverified_slides(result.get("checks") or [])
            for number in pipeline_run.get("slides", []):
                states[str(number)] = lesson_slide_state(result, int(number), with_ai_text)
        else:
            states[str(result["slide"])] = result_state(result)
    return states
