"""The model writes the animation of a chapter, as Papermorph's picture step does (video.py).

It gets the chapter's beats (what the voice says, with [[marks]]), each section's content, the
figure ids and the engine reference below (from Papermorph's engine.md, video_assets/papermorph), and
returns the code of each beat's run(m, D) for Papermorph's engine. Code that does not pass the lint
is never run. Code that runs is measured in the browser (checks/animation.py): theme colours only,
text from the book, nothing overlapping, nothing blank. Failures get one repair call, then the beat
plays the animation written by code (video_render.fallback_code), and that is recorded.
"""
from __future__ import annotations

import json
from typing import Callable

from . import lesson, prompts, replies, video_render
from .checks.animation import PROBE_JS, check_frames, lint
from .checks.narration import spoken
from .schemas import Theme

STAGE_API = """You write the body of each beat's run(m, D) for Papermorph's animation engine. The stage is SVG, 1600 wide and 900 high (x to the right, y down).

Timing. m('a') is the time in seconds when the word after [[a]] is said; m('a', .3) is .3 s after it. D is when the narration ends. Time every change that belongs to a word to that word's mark; entrances may use fixed times.

Drawing (from the engine reference):
  const p = panel(0);                         start every beat with this: a new picture, the old one fades
  G(parent, {x, y, s, r, o})                  a group; scale and rotation are about its own origin
  T(parent, str, {x, y, size, fill, weight, anchor, o})   one line of text (anchor 'start', 'middle' or 'end')
  path(parent, d, attrs, {d: 0})              a path; {d: 0} makes it ready to be drawn with draw()
  mk(tag, attrs, parent)                      a plain shape: rect, circle, ellipse, line, polyline, polygon
  put(e, {x, y, s, r, o})                     set an element's state at once
  header(p, str, t0)                          a small dim heading
SlideShift helpers:
  LINES(p, str, {x, y, w, size, fill, weight, anchor, o, middle})   text wrapped to width w (o: 0 to show it later)
  BOX(p, label, {x, y, w, h, tone, size, o})  a framed label, for flows and diagrams (tone: a COL name)
  FIGURE(p, figureId, {x, y, w, h, o})        a figure of the book, by its id
  LINK(p, boxA, boxB, t0, {tone})             an arrow from one box to another that draws itself at t0
Motion (every one needs its start time t0 in seconds):
  show(e, t0, dur)  hide(e, t0, dur)  draw(e, t0, dur)  pop(e, t0)  pulse(e, t0, k)
  tw(e, {x, y, s, r, o, d}, t0, dur, ease)    any state change; eases io, out, back, lin, soft
  stream(textElement, str, t0, dur)           types a text in
  prog(q => ..., t0, dur)                     custom motion, q from 0 to 1 (a counter, an arc)
  clockRun(t => ..., D)                       continuous motion, a pure function of t
  const cam = camera(p, D, {x, y, z}); then draw in cam.world and move with cam.to({x, y, z}, t0, dur)
Colours: only COL names: COL.chalk (ink), COL.dim, COL.faint, COL.task and COL.good (main colour), COL.bad (second colour), COL.board (background), COL.nat, COL.whole, COL.int, COL.rat, COL.irr, COL.real (the two theme colours, alternating).

Rules: only the functions above, COL, Math, m, D, numbers, strings, const and let, arrays, arrow functions, if, and for (const x of list).
Never use document, window, eval, function, new, while, backticks, sound, questions, or any colour value.
Every text on the stage must be words from the section, or a label of at most 6 words. Numbers must be the book's numbers.
A beat's explanation (shown as [then, labelled AI added: ...]) is spoken and captioned as AI added by the player: never draw it on the stage.
Keep things apart: nothing may overlap, and everything stays inside the 1600 by 900 stage."""

SYSTEM_CODE = """You animate one chapter of a narrated explainer video for university students, as Papermorph does. For every beat you write a short piece of JavaScript for the animation engine, so the picture explains what is said while the voice speaks: build a list as it is named, draw a flow arrow by arrow, put two ideas side by side and link them, zoom into a figure, count a number up, pulse the term being said.

{api}

Return one JSON object and nothing else: {{"beats": {{"1": "code of beat 1", "2": "code of beat 2", ...}}}}"""

USER_CODE = """The chapter "{title}".

The beats (what the voice says, with [[marks]]), and the section each one is about:
{beats}

The sections of the chapter:
{plan}

Figures you may show, by id: {figures}

Write the code of every beat."""

REPAIR_CODE = """These beats failed their checks:

{findings}

Your previous code for them:
{previous}

Write new code for these beats only, in the same JSON format: {{"beats": {{"n": "code", ...}}}}. Return nothing else."""


def parse_code(reply: str, count: int) -> tuple[dict[int, str], list[str]]:
    """{beat number (1 based): code} from a reply, and the problems with it."""
    from .pipeline import _strip_fences
    try:
        data, _ = replies.read_object(_strip_fences(reply or ""))
    except (ValueError, json.JSONDecodeError):
        return {}, ["The reply is not a JSON object."]
    raw = data.get("beats") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return {}, ['The reply must be {"beats": {"1": "code", ...}}.']
    codes = {}
    for key, value in raw.items():
        if str(key).strip().isdigit() and 1 <= int(key) <= count and isinstance(value, str):
            codes[int(key)] = value.strip()
    return codes, []


def _beats_text(beats: list[dict]) -> str:
    return "\n".join(f"Beat {n} (section {b['section']}): {b['say']}"
                     + (f"  [then, labelled AI added: {b['explain']}]" if b.get("explain") else "")
                     for n, b in enumerate(beats, start=1))


def _probe(browser, title: str, theme: Theme, media: list[dict], codes: dict[int, str], fallbacks: dict[int, str],
           figures: dict[str, str], font: str) -> dict:
    page = video_render.page(title, theme, media, codes, fallbacks, figures, [], font, capture=True)
    return browser.probe_page(page, PROBE_JS, [len(media)])


def animate(title: str, spec: dict, beats: list[dict], media: list[dict], fallbacks: dict[int, str],
            figures: dict[str, str], theme: Theme, font: str, source_texts: list[str], strictness: float,
            browser, ask: Callable[[str, str, dict], object], repair_loops: int) -> dict:
    """The model's code for the beats that pass, the beats that fall back to code, and the evidence:
    {"codes", "fallback": {beat: reason}, "attempts", "findings"}."""
    from .llm import LLMError
    count = len(beats)
    system = prompts.fill(SYSTEM_CODE, {"api": STAGE_API})
    user = prompts.fill(USER_CODE, {"title": title, "beats": _beats_text(beats), "plan": lesson.numbered_plan(spec),
                                    "figures": ", ".join(figures) or "none"})
    context = {"mode": "video_code", "beats": beats, "fallbacks": fallbacks, "repair": False, "attempt": 0}
    attempts: list[dict] = []
    drawing = browser is not None and getattr(browser, "available", False)
    allowed = video_render.allowed_colors(theme)
    codes: dict[int, str] = {}
    problems: dict[int, list[str]] = {}

    def check(candidate: dict[int, str]) -> dict[int, list[str]]:
        """Lint every beat, then measure the ones that may run. {beat: problems} of the failing ones."""
        failing: dict[int, list[str]] = {}
        runnable = {}
        for n in range(1, count + 1):
            code = candidate.get(n, "")
            found = lint(code) if code else ["No code was written for this beat."]
            if found:
                failing[n] = found
            else:
                runnable[n] = code
        if runnable and drawing:
            probe = _probe(browser, title, theme, media, runnable, fallbacks, figures, font)
            measured = check_frames(probe, {n - 1 for n in runnable}, source_texts, strictness, allowed)
            for beat, findings in measured.items():
                if findings:
                    failing[beat + 1] = [finding["detail"] for finding in findings]
        return failing

    def diagnostics(kind: str, result, targets: list[int], rejected: dict[int, list[str]],
                    format_findings: list[str]) -> dict:
        return {"kind": kind, "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                "latency": result.latency, "raw": result.text[:30000], "failing": sorted(rejected),
                "targets": targets, "response_chars": len(result.text), "truncated": result.truncated,
                "provider_retries": result.retries, "finish_reason": result.finish_reason,
                "format": format_findings, "rejections": rejected}

    targets = list(range(1, count + 1))
    try:
        result = ask(system, user, context)
    except LLMError as error:
        reason = f"The model call failed ({error.error_type})."
        attempts.append({"kind": "generate", "targets": targets, "provider_error": error.error_type,
                         "failing": targets})
        return {"codes": {}, "fallback": dict.fromkeys(targets, reason), "attempts": attempts, "findings": {}}
    codes, format_problems = parse_code(result.text, count)
    problems = check(codes)
    if format_problems:
        problems = dict.fromkeys(targets, format_problems)
    attempts.append(diagnostics("generate", result, targets, problems, format_problems))
    repair_loops = min(repair_loops, 3)
    while problems and repair_loops > 0:
        repair_loops -= 1
        findings = "\n".join(f"Beat {n}: " + " ".join(found[:4]) for n, found in sorted(problems.items()))
        previous = json.dumps({str(n): codes.get(n, "") for n in sorted(problems)}, ensure_ascii=False)[:12000]
        targets = sorted(problems)
        try:
            result = ask(system, user + "\n\n" + prompts.fill(REPAIR_CODE, {"findings": findings, "previous": previous}),
                         {**context, "repair": True, "attempt": len(attempts), "failing": targets})
        except LLMError as error:
            attempts.append({"kind": "repair", "targets": targets, "provider_error": error.error_type,
                             "failing": targets})
            break
        fixed, repair_format = parse_code(result.text, count)
        merged = {**codes, **{n: code for n, code in fixed.items() if n in problems}}
        still = check(merged)
        if repair_format:
            still = {**still, **{n: repair_format for n in targets}}
        attempts.append(diagnostics("repair", result, targets, still, repair_format))
        codes, problems = merged, still
    good = {n: code for n, code in codes.items() if n not in problems}
    return {"codes": good, "fallback": {n: "; ".join(found)[:400] for n, found in problems.items()},
            "attempts": attempts, "findings": {n: found for n, found in problems.items()},
            "format": format_problems}


def mock_reply(context: dict, sloppy: float, rng) -> str:
    """The offline model: each beat's code is the code-written animation with a pulse of its heading at the
    end, so the model path runs. A higher temperature sometimes adds a colour value, which the lint refuses."""
    out = {}
    failing = context.get("failing")
    for n, code in context["fallbacks"].items():
        if failing and n not in failing:
            continue
        body = code + "\npulse(t, D * 0.85, 1.03);"
        if rng.random() < sloppy * 0.4:
            body += "\nmk('rect', {x: 0, y: 0, width: 10, height: 10, fill: '#ff0000'}, p);"
        out[str(n)] = body
    return json.dumps({"beats": out})


def spoken_beats(beats: list[dict]) -> list[str]:
    return [spoken(b["say"]) for b in beats]
