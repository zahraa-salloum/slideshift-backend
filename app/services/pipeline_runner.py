"""The only code that talks to the copied pipeline package while a run executes.

Keeping this boundary small means the worker can be tested with a fake runner, and a
change in the lab's run format touches one file.
"""

import re
from dataclasses import dataclass, field
from typing import Any, Protocol

_FIGURE_SLIDE = re.compile(r"^s(\d+)f\d+\b")
# Where a finding of a lecture page is: a section of the plan, or a slide of the deck.
_IN_SECTION = re.compile(r"^Section (\d+):|\bin section (\d+)\b")
_SECTION_LIST = re.compile(r"\(sections? ([\d, ]+)\)")
_ON_SLIDE = re.compile(r"\bfrom slide (\d+)\b|^Slide (\d+)\b|^(?:Figure )?s(\d+)[fa]\d+\b")


class PipelineRunner(Protocol):
    def start(self, request: dict[str, Any]) -> str: ...

    def poll(self, run_id: str) -> dict[str, Any] | None: ...

    def cancel(self, run_id: str) -> None: ...

    def resume(self, run_id: str) -> str: ...


class LabPipeline:
    """Runs the lab pipeline in this process. It starts its own thread per run."""

    def start(self, request: dict[str, Any]) -> str:
        from pipeline import pipeline
        from pipeline.schemas import RunRequest

        run = pipeline.start_run(RunRequest.model_validate(request))
        return str(run["id"])

    def resume(self, run_id: str) -> str:
        """Continue a video run from its first unfinished chapter (row R40)."""
        from pipeline import pipeline

        pipeline.resume_run(run_id)
        return run_id

    def poll(self, run_id: str) -> dict[str, Any] | None:
        from pipeline import config, pipeline

        state: dict[str, Any] | None = pipeline.get_run(run_id)
        # A run its worker never finished has no price either: its tokens are priced the same way,
        # so a stopped run still counts what it spent (row 471).
        interrupted = (
            state is not None
            and state.get("status") == "error"
            and not (state.get("summary") or {}).get("cost")
            and bool(state.get("spent"))
        )
        if state is not None and (state.get("status") == "running" or interrupted):
            # The pipeline prices a run when it ends. Price the tokens used so far as well: every
            # model call adds to "spent" as it ends (pipeline.spend), the figures read first and the
            # parts of a lecture too (row 308). Results are the fallback for a run started before.
            spent = state.get("spent")
            results = state.get("results", [])
            tokens_in = (
                int(spent["input_tokens"])
                if spent
                else sum(int(r.get("input_tokens") or 0) for r in results)
            )
            tokens_out = (
                int(spent["output_tokens"])
                if spent
                else sum(int(r.get("output_tokens") or 0) for r in results)
            )
            provider = config.get_provider(state["provider"])
            cost = pipeline.cost_fields(provider, state["model"], tokens_in, tokens_out, 0)["cost"]
            pictures = (state.get("pictures") or {}).get("cost")
            state["cost"] = round(cost + pictures, 6) if cost is not None and pictures else cost
            extra = state.get("extra_cost")  # the visual director's model (row R45)
            if extra and state["cost"] is not None:
                state["cost"] = round(state["cost"] + extra, 6)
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


@dataclass
class LessonTrace:
    """Where the failures of a lecture page are. A lecture is checked as one page, but almost
    every finding names its section ("Section 26: ...", "Screen 36 (section 35)", "... in section
    12") or its slide ("from slide 10", "Slide 8 has ..."), so each section passes or fails on its
    own. Before, only lost text was traced, and one added sentence failed all 80 screens (row 209).
    `page` holds the checks that failed with a finding that names no place (colours, a reply
    that could not be read): those still fail the whole lecture."""

    sections: set[int] = field(default_factory=set)  # positions in the plan, from 1
    slides: set[int] = field(default_factory=set)
    page: list[str] = field(default_factory=list)  # labels of the checks failed page wide
    # section position: [(check label, finding)], shown on that section in the editor
    found: dict[int, list[tuple[str, str]]] = field(default_factory=dict)


SPREAD_SLIDES = (
    2  # a failed section made from more slides than this does not fail their other screens
)


def lesson_trace(result: dict[str, Any]) -> LessonTrace:
    trace = LessonTrace()
    sections = (result.get("spec") or {}).get("sections") or []
    slides_of = {
        position: {int(n) for n in section.get("source_slides") or []}
        for position, section in enumerate(sections, start=1)
    }
    if result.get("status") == "error":
        trace.page.append("Error")
        return trace
    for check in result.get("checks") or []:
        if check.get("status") != "fail":
            continue
        label = str(check.get("label") or check.get("name") or "")
        # The text checks list every section and slide they failed, past the findings they show.
        where = check.get("where") or {}
        placed = {int(n) for n in where.get("sections") or []}
        on = {int(n) for n in where.get("slides") or []}
        # A note, or a slide title the model replaced with its own heading, fails nothing itself.
        findings = [
            f for f in check.get("findings") or [] if f.get("kind") not in ("note", "title")
        ]
        unplaced = not findings and not placed and not on
        for finding in findings:
            detail = str(finding.get("detail", ""))
            here = {int(a or b) for a, b in _IN_SECTION.findall(detail)}
            for listed in _SECTION_LIST.findall(detail):
                here |= {int(n) for n in re.findall(r"\d+", listed)}
            slides = {int(next(g for g in groups if g)) for groups in _ON_SLIDE.findall(detail)}
            if not here and not slides:
                unplaced = True
                continue
            placed |= here
            on |= slides
            for position in here | {p for p, own in slides_of.items() if own & slides}:
                trace.found.setdefault(position, []).append((label, detail))
        # A section the check failed past the findings it shows still says which check failed.
        for position in placed | {p for p, own in slides_of.items() if own & on}:
            if not any(found == label for found, _ in trace.found.get(position, [])):
                trace.found.setdefault(position, []).append((label, str(check.get("summary", ""))))
        if unplaced:
            trace.page.append(label)
        trace.sections |= placed
        trace.slides |= on
    # A failed slide fails the sections made from it, and a section that failed on its own the
    # slides behind it (a slide split over two screens fails both). Not a section that failed only
    # through a slide, and not one made from many slides: the quiz of ch02 (11 slides) failed for
    # slide 2's lost line and failed 10 more screens with it (run c01dbf2648a9, row 273).
    own_sections = set(trace.sections)
    trace.sections |= {p for p, own in slides_of.items() if own & trace.slides}
    for position in own_sections:
        if len(slides_of.get(position, set())) <= SPREAD_SLIDES:
            trace.slides |= slides_of.get(position, set())
    return trace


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
    A failure traced to a section or a slide fails only the slides behind it (lesson_trace). A
    slide needs review when words of it went missing, a screen made from it holds AI written
    text, or it has a rebuilt diagram that could not be checked. A failure that names no
    place, or an error, still fails every slide."""
    checks = result.get("checks") or []
    if result.get("status") == "error":
        return "fail"
    if result.get("status") == "fail":
        trace = lesson_trace(result)
        if trace.page or number in trace.slides:
            return "fail"
    lost: dict[str, Any] = next((c for c in checks if c.get("name") == "lost_text"), {})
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
