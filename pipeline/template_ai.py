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
import logging
import re
from pathlib import Path

from . import knobs as knob_defs
from . import config, pipeline, replies, template_check, templates
from .llm import LLMError

log = logging.getLogger("slideshift.template_ai")
_LIGHT_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_LIGHT_TEXT = re.compile(r"(?<![-\w])color\s*:\s*var\(--background\)")


def light_text_selectors(kind: str) -> list[str]:
    """The built-in look's elements with light (--background) text, because it puts them on
    --primary: give one another background and its words vanish unless the template sets its text
    colour too, which generated templates kept missing (row 236). Read from the built-in CSS, so the
    list cannot go stale. The picture badge sits on --text, so it is not one of them."""
    from . import lesson_render, render
    css = render.CSS if kind == "slides" else lesson_render.CSS
    found: list[str] = []
    for selectors, body in _LIGHT_RULE.findall(re.sub(r"/\*.*?\*/", "", css, flags=re.S)):
        if _LIGHT_TEXT.search(body) and "background:var(--text)" not in body:
            found += [" ".join(sel.split()) for sel in selectors.split(",") if sel.strip()]
    return list(dict.fromkeys(found))


def _light_text_section() -> str:
    def listed(kind: str) -> str:
        return ", ".join(f"`{sel}`" for sel in light_text_selectors(kind))
    return (
        "\n\n## Text that is light in the built-in look\n\n"
        "These elements have `--background` text because the built-in look puts them on `--primary`. "
        "If you give one of them any other background (`--background`, `--surface`, `--primary-soft`, "
        "`--accent`, `--accent-soft`, a gradient), set `color:var(--text)` on it in the same rule, "
        "or its words disappear:\n\n"
        f"- Slides: {listed('slides')}\n- Lessons: {listed('lesson')}\n\n"
        "Text on `--accent` is always `var(--text)`, never `var(--background)`: in many course palettes "
        "the second colour is light. Only text on `--primary` uses `var(--background)`.\n"
    )


RULES = (Path(__file__).with_name("template_rules.md")).read_text(encoding="utf-8") + _light_text_section()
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


# Each backslash with what follows it, read left to right so an escaped backslash stays one pair.
_ESCAPE = re.compile(r"\\(u[0-9a-fA-F]{4}|.)", re.DOTALL)
_JSON_ESCAPES = set('"/bfnrt') | {"\\"}


def _css_escapes(text: str) -> str:
    """A backslash that does not start a JSON escape, doubled: CSS escapes such as a backslash and
    2014 (a dash) or 25CF (a dot), written into the JSON string as they are in CSS (row 190)."""
    def fix(match: re.Match) -> str:
        rest = match.group(1)
        return match.group(0) if rest[0] in _JSON_ESCAPES or len(rest) == 5 else "\\\\" + rest
    return _ESCAPE.sub(fix, text)


def read_reply(text: str) -> dict:
    """The JSON object of a reply. CSS lives in a JSON string, and the model writes CSS's own
    backslashes and real line breaks into it, which strict JSON refuses (row 190): those are read
    as the CSS meant them. Raises ValueError when there is still no object."""
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object")
    try:
        data, _ = replies.read_object(text)
    except ValueError:
        data, _ = json.JSONDecoder(strict=False).raw_decode(_css_escapes(text), start)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return data


def _call(system: str, user: str, temperature: float, provider_id: str, model: str,
          context: dict, total: dict | None = None) -> tuple[dict, dict]:
    """One model call that must answer a JSON object. Returns (object, usage of the last call).
    A reply that can not be read is asked for once more (row 190); the first call is still added
    to `total`, since it was paid for."""
    provider = config.get_provider(provider_id)
    run_knobs = knob_defs.validate({"temperature": temperature, "max_tokens": 8192})
    for attempt in (1, 2):
        result = pipeline.call_llm(provider, model, system, user, [], run_knobs, context)
        usage = {"input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                 "cost": pipeline.cost_fields(provider, model, result.input_tokens, result.output_tokens, 0)["cost"]}
        try:
            return read_reply(result.text), usage
        except ValueError:
            cut = " It was cut off." if result.truncated else ""
            # The start of the reply, so the next failure can be read in the server log.
            log.warning("template reply %s not JSON%s: %r", attempt, cut, result.text[:300])
            if attempt == 2:
                raise LLMError(f"The model's reply was not the JSON asked for.{cut}") from None
            if total is not None:
                _add(total, usage)
    raise AssertionError("unreachable")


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
    data, usage = _call(system, user, 0.9, provider_id, model, {"mode": "template_idea", "kind": kind}, total)
    _add(total, usage)
    idea = " ".join(str(data.get("idea") or "").split())[:MAX_IDEA]
    if not idea:
        raise LLMError("The model did not write an idea.")
    name = " ".join(str(data.get("name") or "New template").split())[:60]
    return {"name": name, "key": _key(str(data.get("id") or ""), name, kind), "idea": idea}


NAME_IT = ('It has no name yet: also put in the JSON a "name" (two or three words a lecturer reads) and an '
           '"id" (the name in lowercase words joined by -).')


def write_css(kind: str, name: str, idea: str, provider_id: str, model: str, total: dict,
              previous: str = "", problems: list[str] | None = None) -> dict:
    """The CSS of a template, with its description. With no `name`, the model names it too
    ("name" and "key" in the result)."""
    example = templates.catalog(kind)
    example_t = next(t for t in example if t.id == EXAMPLE[kind])
    system = CSS_SYSTEM.format(rules=RULES, example_name=example_t.name, kind=kind, example_css=example_t.css.strip())
    named = f" called \"{name}\"" if name else ""
    user = f"Design one new {KIND_WORD[kind]} template{named}.\nIdea: {idea}"
    if not name:
        user += "\n" + NAME_IT
    if problems:
        user += ("\n\nYour last CSS broke these rules or failed these checks. Change only what is needed to "
                 "fix every one, and keep the rest of the look:\n- " + "\n- ".join(problems[:15])
                 + "\n\nYour last CSS:\n```css\n" + previous + "\n```")
    data, usage = _call(system, user, 0.3, provider_id, model,
                        {"mode": "template_css", "kind": kind, "repair": bool(problems), "name_it": not name},
                        total)
    _add(total, usage)
    css = str(data.get("css") or "").strip()
    if not css:
        raise LLMError("The model did not write any CSS.")
    written = {"css": css[:template_check.MAX_CSS],
               "description": " ".join(str(data.get("description") or "").split())[:240]}
    given = " ".join(str(data.get("name") or "").split())[:60]
    if not name and given:
        written |= {"name": given, "key": _key(str(data.get("id") or ""), given, kind)}
    return written


def _readable(written: dict, check: dict, kind: str) -> tuple[dict, dict]:
    """Words the model left too faint on their background get the palette colour that reads best
    there, set by code with no model call, and kept when the check then finds fewer problems. The
    model kept missing elements whose built-in text is light (row 236)."""
    if check["passed"] or not check.get("fixes"):
        return written, check
    css = template_check.readable_css(written["css"], check["fixes"])
    again = template_check.check(css, kind)
    if len(again["problems"]) < len(check["problems"]):
        return {**written, "css": css}, again
    return written, check


def generate(kind: str, provider_id: str, model: str, idea: str = "", name: str = "",
             full_check: bool = True) -> dict:
    """A new template draft: {"name", "key", "idea", "description", "css", "check", "calls",
    "input_tokens", "output_tokens", "cost"}. Raises LLMError when the model fails."""
    total = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost": None}
    if idea.strip():
        # A new template from an idea already there (Generate again, or the admin's own idea) has no
        # name yet: the model names it with its CSS. It was "New template" / new-template (row 223).
        name = " ".join(name.split())[:60]
        made = {"name": name, "key": _key("", name, kind) if name else "",
                "idea": " ".join(idea.split())[:MAX_IDEA]}
    else:
        made = write_idea(kind, provider_id, model, total)
    written = write_css(kind, made["name"], made["idea"], provider_id, model, total)
    if not made["name"]:
        named = written.pop("name", "") or "New template"
        made |= {"name": named, "key": written.pop("key", "") or _key("", named, kind)}
    problems = template_check.lint(written["css"], kind)
    if problems:                                   # one repair of the rules read from the text
        fixed = write_css(kind, made["name"], made["idea"], provider_id, model, total, written["css"], problems)
        written = {**fixed, "description": fixed["description"] or written["description"]}
    check = None
    if full_check:
        check = template_check.check(written["css"], kind)
        written, check = _readable(written, check, kind)
        if not check["passed"]:                    # one repair of what the full check found
            fixed = write_css(kind, made["name"], made["idea"], provider_id, model, total,
                              written["css"], check["problems"])
            again = template_check.check(fixed["css"], kind)
            fixed, again = _readable(fixed, again, kind)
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
    named = ({"name": "Mock Ribbon" if kind == "slides" else "Mock Notebook",
              "id": "mock-ribbon" if kind == "slides" else "mock-notebook"} if context.get("name_it") else {})
    return json.dumps({"description": "A calm look made by the offline model.", "css": css, **named})


def instructions_md() -> str:
    """The rules for making a template with any AI chat, as one Markdown file the admin downloads
    from the template editor (row 225): how to use it, the same rules and worked examples the
    generator sends the model, and an example prompt for a slide and for a lesson template."""
    examples = []
    for kind in ("slides", "lesson"):
        template = next(t for t in templates.catalog(kind) if t.id == EXAMPLE[kind])
        word = "slide" if kind == "slides" else "lesson"
        examples.append(f"### The built in {template.name} {word} template\n\n```css\n{template.css.strip()}\n```")
    prompts = []
    for kind in ("slides", "lesson"):
        word = KIND_WORD[kind]
        prompts.append(
            f"### A {word.lower()} template\n\n"
            f"> Using the SlideShift template rules above, write the CSS of one new {word} template. "
            f"Idea: {SAMPLE[kind]}\n> Reply with a name of two or three words, one sentence a lecturer "
            "reads in the template list, and the whole CSS in one css code block. Check the CSS against "
            "every hard rule and the colour rule before you answer.")
    return "\n\n".join([
        "# Make a SlideShift template with any AI chat",
        "Use this file with any AI chatbot to write a slide or lesson template for SlideShift.\n\n"
        "1. Give the chat this whole file (attach it, or paste it in).\n"
        "2. Ask for a template with one of the example prompts at the end, or with your own idea.\n"
        "3. In SlideShift, open Admin, Templates, New template. Choose Slides or Lesson, then paste the "
        "CSS, and type the name and the description.\n"
        "4. Save the draft and press Check. Publish once the check passes: only then can lecturers "
        "choose it.",
        "## The rules",
        # Without the rules file's own title and its note for developers, its headings one level down.
        re.sub(r"^(#+) ", r"#\1 ", re.sub(r"<!--.*?-->", "", RULES, flags=re.DOTALL).strip().removeprefix(
            "# SlideShift template rules").strip(), flags=re.M),
        "## Worked examples",
        *examples,
        "## Example prompts",
        *prompts,
    ]) + "\n"
