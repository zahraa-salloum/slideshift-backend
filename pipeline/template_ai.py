"""Generate a template with the text model, in two steps, then check it like any other.

1. write_idea   the model reads the rules (template_rules.md) and the templates there are already,
                and writes one new idea: {"name", "id", "idea"}, a few sentences on the title, the
                markers, the steps, tables, cover (slides) or the components and the navigation
                (lessons). A little warmer, so ideas differ from one call to the next.
2. write_css    the model reads the rules, a built in template of the same kind as a worked example,
                and the idea, and writes {"description", "css"}. Cool and close to the rules.

generate() runs both (or only the second, with the admin's own idea), then:
  the rule check on the text (template_check.lint): broken rules go back to the model once,
  the full check (template_check.check): three palettes, three widths for a lecture, and
  its problems go back to the model once more if it fails.
It never saves or publishes anything: the admin gets a draft to look at, change and publish.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import knobs as knob_defs
from . import config, pipeline, replies, template_check, templates
from .llm import LLMError

RULES = (Path(__file__).with_name("template_rules.md")).read_text(encoding="utf-8")
EXAMPLE = {"slides": "horizon", "lesson": "studio"}
KIND_WORD = {"slides": "SLIDE", "lesson": "LESSON"}
MAX_IDEA = 1200

IDEA_SYSTEM = """You design visual templates for SlideShift, a tool that turns lecture slides into clean
slides and interactive lectures. You follow the rules below exactly.

{rules}

Your task now is only to propose ONE new {kind_word} template idea. Do not write CSS.
Reply with one JSON object and nothing else:
{{"name": "one or two words", "id": "lowercase-id", "idea": "..."}}

The idea is 3 to 6 plain sentences, like this example of a good idea:
"{sample}"
It must look clearly different from every template that exists already, keep to the rules (only the
colour variables, no words added, nothing hidden), and work with any course colours, a dark palette
too.{phone}"""

SAMPLE = {
    "slides": "Each title sits on a diagonal ribbon that starts at the left edge and ends in a point, "
              "hollow round markers for bullets, steps as numbers inside outlined circles, tables with "
              "only thin lines (no filled header), and a cover split diagonally in two colours.",
    "lesson": "Feels like a clean study notebook. Section numbers as large faded numerals, cards with a "
              "dashed --line border, key points with small dash markers, the timeline as a vertical "
              "dotted line, and navigation as two round arrow buttons at the bottom corners with the "
              "count in a small pill in the middle and a thin progress line.",
}

CSS_SYSTEM = """You write the CSS of visual templates for SlideShift. You follow the rules below exactly.

{rules}

## A worked example: the built in {example_name} {kind} template

```css
{example_css}
```

Reply with one JSON object and nothing else:
{{"description": "one sentence a lecturer reads in the template list", "css": "the CSS layer"}}
Put the whole CSS in the "css" string (newlines as \\n). No comments that are not CSS comments, no
HTML, no JavaScript. Before you answer, check the CSS against every hard rule and the colour rule."""


def _call(system: str, user: str, temperature: float, provider_id: str, model: str,
          context: dict) -> tuple[dict, dict]:
    """One model call that must answer a JSON object. Returns (object, usage)."""
    provider = config.get_provider(provider_id)
    run_knobs = knob_defs.validate({"temperature": temperature, "max_tokens": 8192})
    result = pipeline.call_llm(provider, model, system, user, [], run_knobs, context)
    usage = {"input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
             "cost": pipeline.cost_fields(provider, model, result.input_tokens, result.output_tokens, 0)["cost"]}
    try:
        data, _ = replies.read_object(result.text)
    except ValueError as error:
        raise LLMError("The model's reply was not the JSON asked for.") from error
    if not isinstance(data, dict):
        raise LLMError("The model's reply was not the JSON asked for.")
    return data, usage


def _add(total: dict, usage: dict) -> None:
    total["calls"] += 1
    total["input_tokens"] += int(usage["input_tokens"] or 0)
    total["output_tokens"] += int(usage["output_tokens"] or 0)
    if usage["cost"] is not None:
        total["cost"] = (total["cost"] or 0) + usage["cost"]


def _key(value: str, name: str, kind: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "-", (value or name or "").lower()).strip("-")[:40]
    key = key if re.match(r"^[a-z]", key) else f"t-{key}".strip("-")[:40]
    base, number = key or "template", 2
    while templates.known(kind, key) or key in templates.LEGACY:
        key = f"{base}-{number}"[:40]
        number += 1
    return key


def write_idea(kind: str, provider_id: str, model: str, total: dict) -> dict:
    existing = "\n".join(f"- {t.name}: {t.description}" for t in templates.catalog(kind))
    system = IDEA_SYSTEM.format(rules=RULES, kind_word=KIND_WORD[kind], sample=SAMPLE[kind],
                                phone=" It must look good on a 390 px phone." if kind == "lesson" else "")
    user = f"The {kind} templates there are already:\n{existing}\n\nPropose one new {KIND_WORD[kind]} template."
    data, usage = _call(system, user, 0.9, provider_id, model, {"mode": "template_idea", "kind": kind})
    _add(total, usage)
    idea = " ".join(str(data.get("idea") or "").split())[:MAX_IDEA]
    if not idea:
        raise LLMError("The model did not write an idea.")
    name = " ".join(str(data.get("name") or "New template").split())[:60]
    return {"name": name, "key": _key(str(data.get("id") or ""), name, kind), "idea": idea}


def write_css(kind: str, name: str, idea: str, provider_id: str, model: str, total: dict,
              previous: str = "", problems: list[str] | None = None) -> dict:
    example = templates.catalog(kind)
    example_t = next(t for t in example if t.id == EXAMPLE[kind])
    system = CSS_SYSTEM.format(rules=RULES, example_name=example_t.name, kind=kind, example_css=example_t.css.strip())
    user = f"Design one new {KIND_WORD[kind]} template called \"{name}\".\nIdea: {idea}"
    if problems:
        user += ("\n\nYour last CSS broke these rules or failed these checks. Change only what is needed to "
                 "fix every one, and keep the rest of the look:\n- " + "\n- ".join(problems[:15])
                 + "\n\nYour last CSS:\n```css\n" + previous + "\n```")
    data, usage = _call(system, user, 0.3, provider_id, model,
                        {"mode": "template_css", "kind": kind, "repair": bool(problems)})
    _add(total, usage)
    css = str(data.get("css") or "").strip()
    if not css:
        raise LLMError("The model did not write any CSS.")
    return {"css": css[:template_check.MAX_CSS],
            "description": " ".join(str(data.get("description") or "").split())[:240]}


def generate(kind: str, provider_id: str, model: str, idea: str = "", name: str = "",
             full_check: bool = True) -> dict:
    """A new template draft: {"name", "key", "idea", "description", "css", "check", "calls",
    "input_tokens", "output_tokens", "cost"}. Raises LLMError when the model fails."""
    total = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost": None}
    if idea.strip():
        name = " ".join((name or "New template").split())[:60]
        made = {"name": name, "key": _key("", name, kind), "idea": " ".join(idea.split())[:MAX_IDEA]}
    else:
        made = write_idea(kind, provider_id, model, total)
    written = write_css(kind, made["name"], made["idea"], provider_id, model, total)
    problems = template_check.lint(written["css"], kind)
    if problems:                                   # one repair of the rules read from the text
        fixed = write_css(kind, made["name"], made["idea"], provider_id, model, total, written["css"], problems)
        written = {**fixed, "description": fixed["description"] or written["description"]}
    check = None
    if full_check:
        check = template_check.check(written["css"], kind)
        if not check["passed"]:                    # one repair of what the full check found
            fixed = write_css(kind, made["name"], made["idea"], provider_id, model, total,
                              written["css"], check["problems"])
            again = template_check.check(fixed["css"], kind)
            if len(again["problems"]) <= len(check["problems"]):
                written = {**fixed, "description": fixed["description"] or written["description"]}
                check = again
    return {**made, **written, "check": check, **total}


def mock_reply(context: dict) -> str:
    """The offline model: an idea, then the CSS of a small but valid template."""
    kind = context.get("kind", "slides")
    if context.get("mode") == "template_idea":
        return json.dumps({"name": "Mock Ribbon" if kind == "slides" else "Mock Notebook",
                           "id": "mock-ribbon" if kind == "slides" else "mock-notebook",
                           "idea": SAMPLE[kind]})
    css = (".content>h1{border-bottom:6px solid var(--accent);padding-bottom:8px}\n"
           "ul li::before{border-radius:50%;background:transparent;border:2px solid var(--accent)}"
           if kind == "slides" else
           ".card{border:2px dashed var(--line);background:transparent}\n"
           ".points>li::before{width:10px;height:2px;border-radius:0}")
    return json.dumps({"description": "A calm look made by the offline model.", "css": css})
