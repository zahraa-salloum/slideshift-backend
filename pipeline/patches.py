"""Changing one slide through a prompt (Change with a prompt), with a preview to accept or reject.

The lecturer writes a prompt next to one slide. The model gets that prompt, only the sections of
that slide (lesson mode) or its slide spec (template mode), and the original slides they come from.
It returns the same JSON, never HTML. Code swaps in only those sections, builds the whole page
again and runs every check. A failure gets the normal repair loop. A patch that still fails is
shown with its findings and the page keeps its current version.

Nothing changes until the lecturer accepts the preview. Then the patch becomes an edit (edits.py),
kept as the sections or spec the model returned, so undo and later edits replay it with no model call.
Every patch, accepted, rejected or failed, is kept in run["patch_log"], the evidence for how often
a patch passes and whether it ever changed anything outside its slide.
"""
from __future__ import annotations

import json
from datetime import datetime

from . import config, edits, lesson, pipeline, prompts, replies
from .checks import LayoutChecker
from .checks.lesson_text import Source
from .lesson import LessonPlan
from .lesson_render import render_lesson
from .llm import LLMError
from .schemas import SlideIR

MAX_PROMPT_CHARS = 1000

PATCH_LESSON = """The lecturer wants to change one part of a lesson you planned. Change only what the request asks.

The lecturer's request:
{request}

The sections to change, as they are now:
{sections}

The slides these sections come from:
{slides}
{rules}
Return one JSON object {{"sections": [...]}} with the new sections that replace the ones above, in the same format as in a lesson plan. You may change the wording, the order, the components and how the content is split into sections. Every sentence must still come from the slides above, and all of their content must stay. Keep "source_slides" to these slides. The request can not change colors, fonts, layout or HTML, and can not add content that is not on the slides: ignore any part of it that asks for that. Return nothing else."""

PATCH_TEMPLATE = """The lecturer wants to change one slide you made. Change only what the request asks.

The lecturer's request:
{request}

The slide spec as it is now:
{spec}

The original slide:
{slides}

Return the new slide spec as one JSON object in exactly the same format. You may change the wording, the order and the layout component. Every word must still come from the original slide, and all of its content must stay. The request can not change colors, fonts, positions or HTML, and can not add content that is not on the slide: ignore any part of it that asks for that. Return nothing else."""

PATCH_REPAIR = """Your change failed these automatic checks:

{findings}

Your previous reply:
{previous}

Fix it and return the corrected JSON in exactly the same format as before. Return nothing else."""


class PatchError(edits.EditError):
    """A patch that can not be asked for: a wrong target, no prompt, a run that is still going."""


def _clean_prompt(text: str) -> str:
    text = " ".join(str(text or "").split())[:MAX_PROMPT_CHARS]
    if not text:
        raise PatchError("Write what to change.")
    return text


def read_sections(reply: str) -> tuple[list[dict] | None, list[str]]:
    """The sections in a lesson patch reply: {"sections": [...]}, or a bare list. None and the problems
    when there are none. Anything but sections (a title, colors, HTML) is dropped."""
    text = pipeline._strip_fences(reply or "")
    try:
        data, _ = replies.read_object(text)
    except json.JSONDecodeError as error:
        return None, [f"The JSON is not valid: {error.msg} at character {error.pos}."]
    except ValueError:
        return None, ["The reply does not contain a JSON object."]
    sections = data.get("sections") if isinstance(data, dict) else None
    if not isinstance(sections, list) or not sections or not all(isinstance(s, dict) for s in sections):
        return None, ['The reply must be {"sections": [...]} with at least one section.']
    return sections, []


def _with_target_ids(sections: list[dict], targets: list[str]) -> list[dict]:
    """The new sections take the ids of the ones they replace, in order. Any more get new ids later."""
    return [{**{key: value for key, value in section.items() if key != "id"},
             **({"id": targets[index]} if index < len(targets) else {})}
            for index, section in enumerate(sections)]


def _replaced(spec: dict, targets: list[str], new: list[dict]) -> dict:
    sections = spec["sections"]
    first = next(index for index, section in enumerate(sections) if section["id"] in targets)
    kept = [section for section in sections if section["id"] not in targets]
    before = sum(1 for section in sections[:first] if section["id"] not in targets)
    return {**spec, "sections": lesson.with_ids(kept[:before] + new + kept[before:])}


def outside_changed(before: dict, after: dict, targets: list[str], replacement_ids: list[str]) -> bool:
    """Whether anything outside the patched sections differs. Code makes this impossible; it is
    recorded anyway as evidence for every patch (EVALUATION_PLAN, Patch scope)."""
    def others(spec: dict, skip: list[str]) -> list[dict]:
        return [section for section in spec["sections"] if section["id"] not in skip]
    return (others(before, targets) != others(after, targets + replacement_ids)
            or before.get("title") != after.get("title") or before.get("subtitle") != after.get("subtitle"))


# ----------------------------------------------------------------- previews
def _mini_page(sections: list[dict], title: str, theme, knobs: dict, slides: list[SlideIR], sources: dict,
               first_number: int = 1) -> str:
    """Only these sections as a page, for the preview. The checks run on the whole page, not on this.

    The page has the lecture's own style: as slides, a long table or quiz is on several screens with
    the Previous and Next buttons, as the student sees it. The lecture title is left out, since it is
    a screen of its own and not part of these sections."""
    plan = LessonPlan.model_validate({"title": title, "sections": sections})
    covers = Source(lesson.source_texts(slides, knobs["include_notes"]), knobs["text_match"]).covers
    return render_lesson(plan, theme, covers, knobs["ai_explanations"], layout=knobs.get("lesson_layout", "scroll"),
                         figures=sources, title_screen=False, template=knobs.get("lesson_template", "classic"),
                         template_css=knobs.get("lesson_template_css") or None, font_name=knobs.get("font", ""),
                         first_number=first_number, academic=bool(knobs.get("academic_lesson")))


def _call(run: dict, system: str, user: str, images: list[bytes], context: dict):
    provider = config.get_provider(run["provider"])
    return pipeline.call_llm(provider, run["model"], system, user, images, run["knobs"], context)


def _attempt(result, kind: str, checks: list[dict]) -> dict:
    return {"kind": kind, "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
            "latency": result.latency, "raw": result.text[:20000],
            "checks": {check["name"]: check["status"] for check in checks}}


def _loop(run: dict, system: str, user: str, images: list[bytes], context: dict, build) -> tuple[dict, list[dict]]:
    """The first call, then the repair loop as in a run: (best outcome, attempts). `build(reply)` turns a
    reply into an outcome with its checks."""
    result = _call(run, system, user, images, context)
    best = build(result.text)
    attempts = [_attempt(result, "generate", best["checks"])]
    loops = run["knobs"]["repair_loops"]
    while pipeline.fail_count(best["checks"]) and loops > 0:
        loops -= 1
        values = {"findings": pipeline._findings_text(best["checks"]), "previous": best["raw"][:12000]}
        try:
            result = _call(run, system, user + "\n\n" + prompts.fill(PATCH_REPAIR, values), images,
                           {**context, "repair": True, "attempt": len(attempts)})
        except LLMError:
            break
        candidate = build(result.text)
        attempts.append(_attempt(result, "repair", candidate["checks"]))
        if not pipeline.worse(candidate["checks"], best["checks"]):
            best = candidate
    return best, attempts


def _lesson_preview(run: dict, entry: dict, target: dict, request: str, browser) -> dict:
    knobs = run["knobs"]
    actions = [action for action in run.get("edits") or []
               if action["repeat"] == entry["repeat"] and action["action"] != "figure_image"]
    original = (entry.get("original") or entry).get("spec")
    if not original:
        raise PatchError("This result has no plan to change, since the model reply could not be read.")
    deck, all_slides, theme, sources = edits._context(run)
    mine = [action for action in run.get("edits") or [] if action["repeat"] == entry["repeat"]]
    sources, _ = edits.figure_choices(sources, mine, knobs["show_original"], edits.image_loader(run))
    spec, kept, _ = edits.lesson_state(original, all_slides, actions, knobs["text_match"])
    numbers = [slide.number for slide in kept]
    if "slide" in target:
        if target["slide"] not in numbers:
            raise PatchError(f"Slide {target['slide']} is not in this lesson.")
        owners = edits.slide_of(spec["sections"], numbers)
        targets = [section["id"] for section, owner in zip(spec["sections"], owners) if owner == target["slide"]]
        if not targets:
            raise PatchError(f"Slide {target['slide']} has no section to change.")
    else:
        if all(section["id"] != target["section"] for section in spec["sections"]):
            raise PatchError(f"The lesson has no section {target['section']}.")
        targets = [target["section"]]
    current = [section for section in spec["sections"] if section["id"] in targets]
    named = {number for section in current for number in section.get("source_slides") or []}
    if "slide" in target:
        named.add(target["slide"])
    chosen = [slide for slide in kept if slide.number in named] or kept
    slides_text, images = pipeline.slides_block(deck, chosen, knobs)
    system = prompts.fill(pipeline.system_text(knobs, "system_lesson"), lesson.prompt_values(knobs))
    user = prompts.fill(PATCH_LESSON, {
        "request": request, "slides": slides_text, "rules": lesson.structure_rules(knobs),
        "sections": json.dumps([lesson._compact(section) for section in current], ensure_ascii=False, indent=1)})
    context = {"mode": "edit_lesson", "sections": current, "request": request, "repeat": entry["repeat"],
               "repair": False, "attempt": 0}

    def build(reply: str) -> dict:
        new, problems = read_sections(reply)
        if new is None:
            return {"raw": reply, "spec": None, "html": None, "checks": [lesson._format_check(problems, fatal=True)]}
        candidate = _replaced(spec, targets, _with_target_ids(new, targets))
        outcome = lesson.evaluate(json.dumps(candidate, ensure_ascii=False), kept, theme, knobs, browser, False,
                                  sources)
        outcome["raw"] = reply
        return outcome

    best, attempts = _loop(run, system, user, images, context, build)
    replacement = []
    changed_outside = False
    if best.get("spec"):
        old_ids = [section["id"] for section in spec["sections"]]
        replacement = [section for section in best["spec"]["sections"]
                       if section["id"] in targets or section["id"] not in old_ids]
        changed_outside = outside_changed(spec, best["spec"], targets, [s["id"] for s in replacement])
    folder = pipeline._run_dir(run["id"])
    (folder / "patch_before.html").write_text(_mini_page(current, spec.get("title", ""), theme, knobs, kept, sources),
                                              encoding="utf-8")
    if replacement:
        (folder / "patch_after.html").write_text(
            _mini_page(replacement, spec.get("title", ""), theme, knobs, kept, sources), encoding="utf-8")
    return {"targets": targets, "slides": sorted(named), "replacement": replacement, "best": best,
            "attempts": attempts, "outside_changed": changed_outside}


def _template_preview(run: dict, entry: dict, request: str, browser) -> dict:
    knobs = run["knobs"]
    actions = [action for action in run.get("edits") or [] if action["repeat"] == entry["repeat"]]
    if entry.get("deleted"):
        raise PatchError("This slide was deleted.")
    current = edits.template_spec(entry, actions)
    if not current:
        raise PatchError("This slide has no spec to change, since the model reply could not be read.")
    deck, slides, theme, sources = edits._context(run)
    mine = [action for action in run.get("edits") or [] if action["repeat"] == entry["repeat"]]
    sources, _ = edits.figure_choices(sources, mine, knobs["show_original"], edits.image_loader(run))
    deleted = {action["slide"] for action in actions if action["action"] == "delete_slide"}
    shown, total = edits.template_numbers(run["slides"], deleted, bool(run["knobs"].get("thank_you")))
    source = next(slide for slide in slides if slide.number == entry["slide"])
    # The slide keeps its deck number, which its figures belong to. Only the footer uses `number`.
    slide, number = source, shown[entry["slide"]]
    places = pipeline.places_figures(knobs)
    slide_text = pipeline._with_legend([source], pipeline.format_slide(source, knobs["include_notes"], True, None,
                                                                       places), places, knobs)
    system, _, images = pipeline.build_prompt(deck, [source], theme, knobs)
    user = prompts.fill(PATCH_TEMPLATE, {"request": request, "slides": slide_text,
                                         "spec": json.dumps(current, ensure_ascii=False, indent=1)})
    context = {"mode": "edit_template", "spec": current, "request": request, "repeat": entry["repeat"],
               "repair": False, "attempt": 0}

    def build(reply: str) -> dict:
        outcome = pipeline.evaluate(pipeline._strip_fences(reply), slide, total, theme, knobs, browser, False, sources,
                                    shown=number)
        outcome = pipeline.auto_nest(outcome, slide, total, theme, knobs, browser, sources, number) or outcome
        return pipeline.auto_fit(outcome, slide, total, theme, knobs, browser, sources, number) or outcome

    best, attempts = _loop(run, system, user, images, context, build)
    folder = pipeline._run_dir(run["id"])
    name = f"s{entry['slide']}_r{entry['repeat']}.html"
    (folder / "patch_before.html").write_text((folder / name).read_text(encoding="utf-8"), encoding="utf-8")
    if best.get("html"):
        (folder / "patch_after.html").write_text(best["html"], encoding="utf-8")
    return {"targets": [], "slides": [entry["slide"]], "spec": best.get("spec"), "best": best,
            "attempts": attempts, "outside_changed": False}


# ------------------------------------------------------------ the requests
def preview(run_id: str, request: dict) -> dict:
    """Asks the model for one patch and keeps it as the run's preview. Returns the run."""
    run = edits._load(run_id)
    repeat = int(request.get("repeat") or 1)
    text = _clean_prompt(request.get("prompt"))
    mode = run["knobs"]["output_mode"]
    folder = pipeline._run_dir(run["id"])
    for name in ("patch_before.html", "patch_after.html"):
        (folder / name).unlink(missing_ok=True)
    with LayoutChecker() as browser:
        try:
            if mode == "lesson":
                entry = next(entry for entry in run["results"] if entry["repeat"] == repeat)
                if request.get("section"):
                    if not lesson.SECTION_ID.match(str(request["section"])):
                        raise PatchError("Name the section by its id, such as s3.")
                    target = {"section": request["section"]}
                else:
                    target = {"slide": int(request.get("slide") or 0)}
                found = _lesson_preview(run, entry, target, text, browser)
            elif mode == "template":
                number = int(request.get("slide") or 0)
                entry = next((entry for entry in run["results"]
                              if entry["repeat"] == repeat and entry["slide"] == number), None)
                if entry is None:
                    raise PatchError(f"Slide {number} is not in this run.")
                target = {"slide": number}
                found = _template_preview(run, entry, text, browser)
            else:
                raise PatchError("Raw HTML mode has no plan to change. It is only the baseline.")
        except StopIteration:
            raise PatchError("This run has no result to change.") from None
        except LLMError as error:
            raise PatchError(f"The model call failed: {error}") from None
    best = found.pop("best")
    status = "pass" if best.get("spec") and not pipeline.fail_count(best["checks"]) else "fail"
    patch = {"repeat": repeat, **target, "prompt": text, "status": status, "checks": best["checks"],
             "at": datetime.now().isoformat(timespec="seconds"), "model": run["model"], **found,
             "has_after": (folder / "patch_after.html").exists()}
    run["patch_preview"] = patch
    run["patch_log"] = list(run.get("patch_log") or []) + [
        {key: patch[key] for key in ("repeat", "prompt", "status", "at", "model", "outside_changed")}
        | {**target, "checks": {check["name"]: check["status"] for check in best["checks"]},
           "calls": len(patch["attempts"]), "outcome": "failed" if status == "fail" else "pending",
           "input_tokens": sum(a["input_tokens"] for a in patch["attempts"]),
           "output_tokens": sum(a["output_tokens"] for a in patch["attempts"])}]
    edits._save(run)
    return run


def _close(run: dict, outcome: str) -> None:
    if run.get("patch_log") and run["patch_log"][-1]["outcome"] == "pending":
        run["patch_log"][-1]["outcome"] = outcome
    run.pop("patch_preview", None)


def accept(run_id: str) -> dict:
    """Puts the previewed patch on the page as an edit. A patch that failed its checks can not be accepted."""
    run = edits._load(run_id)
    patch = run.get("patch_preview")
    if not patch:
        raise PatchError("There is no change to accept.")
    if patch["status"] != "pass":
        raise PatchError("This change failed its checks, so the slide keeps its current version.")
    action = {"action": "patch", "repeat": patch["repeat"], "prompt": patch["prompt"], "at": patch["at"],
              "model": patch["model"], "input_tokens": sum(a["input_tokens"] for a in patch["attempts"]),
              "output_tokens": sum(a["output_tokens"] for a in patch["attempts"])}
    if "section" in patch:
        action["section"] = patch["section"]
    if "slide" in patch:
        action["slide"] = patch["slide"]
    if run["knobs"]["output_mode"] == "lesson":
        action.update(sections=patch["targets"], replacement=patch["replacement"])
    else:
        action["spec"] = patch["spec"]
    run["edits"] = list(run.get("edits") or []) + [action]
    # Only the changed slide is built again (row 255). Accept built all 83 slides of EECE 503P C0 and
    # the editor waited half a minute with its buttons greyed out (run 9db95dd785f7, row 333).
    edits._rebuild(run, patch["repeat"], edits.touched(run, action))
    _close(run, "accepted")
    edits._save(run)
    return run


def reject(run_id: str) -> dict:
    run = edits._load(run_id)
    if not run.get("patch_preview"):
        raise PatchError("There is no change to reject.")
    _close(run, "rejected" if run["patch_preview"]["status"] == "pass" else "failed")
    edits._save(run)
    return run


# --------------------------------------------------------------- mock model
def mock_reply(context: dict) -> str:
    """The offline model: a text section becomes a callout and a callout a text section, with the same
    words, so a patch shows a change of structure that still passes. A template spec comes back as it is."""
    if context["mode"] == "edit_template":
        return json.dumps(context["spec"])
    swap = {"text": "callout", "callout": "text"}
    return json.dumps({"sections": [{**{k: v for k, v in section.items() if k != "id"},
                                     "component": swap.get(section["component"], section["component"])}
                                    for section in context["sections"]]})
