"""Creative slides: new slides written from the text of a deck, with AI pictures.

1. plan(): one model call reads every line of the chosen slides, each with an id ("12.3" is the
   third line of slide 12), and plans new slides: a title, the ids of its lines, the deck's figures
   that go with them, and for at most N slides what an AI picture on it would show. Code checks
   the plan: unknown and repeated ids are dropped, and pictures above the lecturer's number too.
2. derive(): the plan becomes a deck of its own, saved next to the original. Each new slide holds
   only the lines it was given, with their bullet levels, its figures, and a "slot" figure where its
   AI picture goes. The template pipeline then writes and checks each new slide from that, as for
   any slide: lost text and added text are measured against the lines the slide was given.
3. A line on no new slide is kept in run["creative"]["lines"] with no slide. The editor lists it and
   can add it to a slide (edits.py, add_line) or leave it out on purpose (leave_line).

The old slides' titles are headings, not content: the new slides have titles of their own, so an
old title on no new slide is not counted as left out. The new titles are the planning call's.
"""
from __future__ import annotations

import json
import shutil
import uuid
from typing import Callable

from . import config, images, replies
from .llm import LLMError, LLMResult
from .schemas import Deck, Figure, Paragraph, SlideElement, SlideIR

PLAN_MAX_TOKENS = 16384          # a 70 slide deck plans to about 40 new slides, a few thousand tokens
MAX_TITLE_CHARS = 120
MAX_SUBJECT_CHARS = 200
SLOT_SIZE = (1024, 768)          # until a picture is chosen, its size is not known

PLAN_SYSTEM = """You plan a new lecture deck from the text of an existing one. You never write slide content: you only decide which lines go on which new slide, in what order, with a short title.

Every line of the old deck has an id, such as 12.3 (the third line of slide 12). Lines that start with "-" are bullets, and more indentation is a sub-bullet.

Reply with one JSON object and nothing else:
{"slides": [{"title": "a short title", "lines": ["12.1", "12.2"], "figures": ["s12f1"], "picture": ""}]}

How to plan:
- {text_rule}
- Each line id goes on one slide at most. Keep lines in an order that teaches well. A sub-bullet goes on the same slide as its bullet.
- Put the lines about one idea on one slide, from any old slides. Split an old slide that holds several ideas. A slide holds 2 to 7 lines.
- {count_rule}
- Each title is short (at most 8 words) and uses the words of the lecture.
- {figure_rule}
- {picture_rule}"""

TEXT_RULES = {
    "most": "Use every line. Leave a line out only when it repeats another line word for word.",
    "main": "Use the lines that carry the main points. You may leave out details, side remarks and long examples.",
}
FIGURE_RULE = ("A figure id (such as s12f1) stands for a picture, chart or diagram of the old slide. Put each one on "
               "the new slide that has the lines it belongs to, at most once. A slide holds at most one figure.")
NO_FIGURES = 'Leave "figures" empty on every slide.'
PICTURE_RULE = ('"picture" says in at most 15 words what a new picture on that slide would show, for slides where a '
                "picture helps students: a thing, a person, a place or a scene. Give a picture to at most {budget} "
                "slides after the first, fewer when fewer need one, and never to a slide with a figure. The first "
                "slide is the cover and keeps its picture empty. A picture shows no text, "
                'numbers, charts or diagrams. Leave "picture" empty on every other slide.')
NO_PICTURES = 'Leave "picture" empty on every slide.'

PLAN_USER = """The old deck has {slides} slides and {lines} lines. Plan the new slides.

{deck}"""

REPAIR_USER = """Your plan could not be used: {problem}

Reply again with the whole plan as one JSON object, as described.

{deck}"""


# ------------------------------------------------------------------ lines
def source_lines(deck: Deck, numbers: list[int]) -> list[dict]:
    """Every line of the chosen slides that the new slides should keep: each paragraph of the
    text, and each table as one line. Titles and notes are not lines (see the module notes)."""
    lines: list[dict] = []
    for slide in deck.slides:
        if slide.number not in numbers:
            continue
        count = 0
        for element in slide.elements:
            if element.kind in ("title", "notes"):
                continue
            if element.kind == "table":
                parts = [(element.text, 0, False)] if element.text.strip() else []
            else:
                parts = [(p.text, p.level, p.bullet) for p in element.paragraphs] or \
                        [(text, 0, False) for text in element.text.splitlines()]
            for text, level, bullet in parts:
                if not text.strip():
                    continue
                count += 1
                lines.append({"id": f"{slide.number}.{count}", "slide": slide.number, "text": text.strip(),
                              "kind": element.kind, "level": level, "bullet": bullet,
                              "figure": element.figure, "from_picture": element.from_picture})
    return lines


def _owned_figures(deck: Deck, numbers: list[int]) -> dict[str, tuple[int, Figure]]:
    """{figure id: (old slide, figure)} of the figures the planner may place: not the logo, the
    cover's pictures or a scanned page, which say nothing a new slide needs."""
    return {figure.id: (slide.number, figure) for slide in deck.slides if slide.number in numbers
            for figure in slide.figures if not (figure.logo or figure.cover or figure.scan)}


def deck_text(deck: Deck, numbers: list[int], lines: list[dict], figures: dict[str, tuple[int, Figure]]) -> str:
    """The old deck as the planning call sees it: each slide's title, its lines with ids, its figures."""
    by_slide: dict[int, list[dict]] = {}
    for line in lines:
        by_slide.setdefault(line["slide"], []).append(line)
    blocks = []
    for slide in deck.slides:
        if slide.number not in numbers:
            continue
        rows = [f"=== Slide {slide.number}: {slide.title or '(no title)'} ==="]
        for line in by_slide.get(slide.number, []):
            text = " | ".join(line["text"].splitlines()) if line["kind"] == "table" else line["text"]
            mark = "[table] " if line["kind"] == "table" else ("  " * min(line["level"], 2) + "- " if line["bullet"]
                                                               else "  " * min(line["level"], 2))
            rows.append(f"{line['id']} {mark}{text}")
        own = [figure_id for figure_id, (number, _) in figures.items() if number == slide.number]
        if own:
            rows.append("[figures] " + ", ".join(own))
        blocks.append("\n".join(rows))
    return "\n\n".join(blocks)


# ------------------------------------------------------------------ the plan
def system_prompt(knobs: dict, slides: int) -> str:
    wanted = knobs.get("creative_slides") or 0
    # The wizard's target is a floor: 80% of the chosen slides or more (run_settings.creative_slide_target).
    count_rule = (f"Plan at least {wanted} new slides, more if the text needs them." if wanted else
                  "Choose the number of slides yourself: about one slide per idea. Start with a title slide.")
    budget = knobs.get("creative_pictures") or 0
    return (PLAN_SYSTEM.replace("{text_rule}", TEXT_RULES[knobs.get("creative_text") or "most"])
            .replace("{count_rule}", count_rule)
            .replace("{figure_rule}", FIGURE_RULE if knobs.get("creative_own_pictures") != "drop" else NO_FIGURES)
            .replace("{picture_rule}", PICTURE_RULE.replace("{budget}", str(budget)) if budget else NO_PICTURES))


def parse_plan(text: str, lines: list[dict], figures: dict[str, tuple[int, Figure]], budget: int,
               own_pictures: bool) -> tuple[list[dict], list[str]]:
    """(new slides, notes) from the planning reply. Each new slide is {"title", "lines", "figures",
    "picture"}. With no usable slide the list is empty and the notes say why."""
    try:
        data, _ = replies.read_object(text.strip().strip("`"))
    except (ValueError, json.JSONDecodeError):
        return [], ["The reply does not contain a JSON object."]
    rows = data.get("slides") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not rows:
        return [], ['The JSON has no "slides" list.']
    known = {line["id"]: line for line in lines}
    used_lines: set[str] = set()
    used_figures: set[str] = set()
    notes: list[str] = []
    plan: list[dict] = []
    pictures = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        ids = []
        for line_id in row.get("lines") or []:
            line_id = str(line_id).strip()
            if line_id not in known:
                notes.append(f"Line {line_id[:20]} is not a line of the deck, so it was left out.")
            elif line_id in used_lines:
                notes.append(f"Line {line_id} was planned twice; it stays on its first slide.")
            else:
                used_lines.add(line_id)
                ids.append(line_id)
        placed = []
        for figure_id in (row.get("figures") or []) if own_pictures else []:
            figure_id = str(figure_id).strip()
            if figure_id in figures and figure_id not in used_figures and not placed:
                used_figures.add(figure_id)
                placed.append(figure_id)
        if not ids and not placed:
            continue
        title = " ".join(str(row.get("title") or "").split())[:MAX_TITLE_CHARS]
        if not title:
            title = known[ids[0]]["text"][:60] if ids else "Figure"
        subject = " ".join(str(row.get("picture") or "").split())[:MAX_SUBJECT_CHARS]
        # The first new slide is the cover: course, chapter, lecturer and logo, never a picture, so
        # the allowed pictures go to content slides (row 247).
        if subject and (placed or pictures >= budget or not plan):
            notes.append(f"No AI picture for \"{title}\": " + ("it is the cover." if not plan else
                                                             "it has a figure." if placed else
                                                             f"the most allowed is {budget}."))
            subject = ""
        pictures += bool(subject)
        plan.append({"title": title, "lines": ids, "figures": placed, "picture": subject})
    if not plan:
        return [], ["No new slide in the plan has a line or a figure of the deck."]
    return plan, notes


def fallback_plan(deck: Deck, numbers: list[int], lines: list[dict], figures: dict[str, tuple[int, Figure]],
                  own_pictures: bool) -> list[dict]:
    """One new slide for each old slide, used when no plan could be read: the run still gives the
    lecturer every line, and says the plan failed."""
    plan = []
    for slide in deck.slides:
        if slide.number not in numbers:
            continue
        ids = [line["id"] for line in lines if line["slide"] == slide.number]
        own = [figure_id for figure_id, (number, _) in figures.items() if number == slide.number][:1]
        if ids or (own and own_pictures):
            plan.append({"title": slide.title or (lines[0]["text"][:60] if ids else "Figure"), "lines": ids,
                         "figures": own if own_pictures else [], "picture": ""})
    return plan


Ask = Callable[[str, str, dict], LLMResult]


def plan(deck: Deck, numbers: list[int], knobs: dict, ask: Ask) -> tuple[list[dict], dict]:
    """(new slides, record of the planning step). `ask(system, user, context)` is one model call."""
    lines = source_lines(deck, numbers)
    own = knobs.get("creative_own_pictures") != "drop"
    figures = _owned_figures(deck, numbers)
    budget = int(knobs.get("creative_pictures") or 0)
    system = system_prompt(knobs, len(numbers))
    text = deck_text(deck, numbers, lines, figures if own else {})
    user = PLAN_USER.replace("{slides}", str(len(numbers))).replace("{lines}", str(len(lines))).replace("{deck}", text)
    record = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "latency": 0.0, "notes": [], "fallback": False,
              "error": ""}
    context = {"mode": "creative_plan", "lines": lines, "figures": list(figures) if own else [], "budget": budget,
               "knobs": {key: knobs.get(key) for key in ("creative_text", "creative_slides")}}
    planned: list[dict] = []
    problems: list[str] = []
    for attempt in range(2):
        prompt = user if attempt == 0 else (REPAIR_USER.replace("{problem}", problems[0]).replace("{deck}", text))
        try:
            result = ask(system, prompt, {**context, "attempt": attempt})
        except LLMError as error:
            record["error"] = str(error)
            break
        record["calls"] += 1
        record["input_tokens"] += result.input_tokens
        record["output_tokens"] += result.output_tokens
        record["latency"] = round(record["latency"] + result.latency, 3)
        planned, problems = parse_plan(result.text, lines, figures, budget, own)
        if planned:
            record["notes"] = problems[:20]
            break
    if not planned:
        record["fallback"] = True
        record["notes"] = (problems or [record["error"] or "The plan could not be read."])[:5]
        planned = fallback_plan(deck, numbers, lines, figures, own)
    return planned, record


# ------------------------------------------------------------------ the new deck
def slot_id(number: int) -> str:
    return f"s{number}a1"


def _elements(number: int, title: str, lines: list[dict]) -> list[SlideElement]:
    """The new slide's text: its title, then its lines. Lines that follow each other and came from
    the same kind of text (plain text, the text of one picture) share one element, so bullet levels
    nest as on the old slides. A table stays one element."""
    elements = [SlideElement(id=f"c{number}t", kind="title", text=title)]
    group: list[dict] = []

    def close() -> None:
        if group:
            paragraphs = [Paragraph(text=line["text"], level=line["level"], bullet=line["bullet"]) for line in group]
            elements.append(SlideElement(id=f"c{number}e{len(elements)}", kind="text",
                                         text="\n".join(line["text"] for line in group), paragraphs=paragraphs,
                                         figure=group[0]["figure"], from_picture=group[0]["from_picture"]))
            group.clear()

    for line in lines:
        if line["kind"] == "table":
            close()
            elements.append(SlideElement(id=f"c{number}e{len(elements)}", kind="table", text=line["text"]))
            continue
        if group and (group[0]["figure"], group[0]["from_picture"]) != (line["figure"], line["from_picture"]):
            close()
        group.append(line)
    close()
    return elements


def derive(deck: Deck, planned: list[dict], lines: list[dict]) -> Deck:
    """The new slides as a deck of their own, saved in the decks folder with the figures they use."""
    known = {line["id"]: line for line in lines}
    figures = {figure.id: figure for slide in deck.slides for figure in slide.figures}
    slides = []
    for number, row in enumerate(planned, start=1):
        own = [figures[figure_id].model_copy(update={"cover": False, "logo": False})
               for figure_id in row["figures"] if figure_id in figures]
        if row["picture"]:
            own.append(Figure(id=slot_id(number), file=f"ai/{slot_id(number)}.png", width=SLOT_SIZE[0],
                              height=SLOT_SIZE[1], slot=True))
        slides.append(SlideIR(number=number, title=row["title"],
                              elements=_elements(number, row["title"], [known[i] for i in row["lines"]]),
                              figures=own))
    new = Deck(id=uuid.uuid4().hex[:12], name=f"{deck.name} (creative)", kind=deck.kind, slides=slides,
               suggested_theme=deck.suggested_theme, theme_source=deck.theme_source)
    folder = config.DECKS_DIR / new.id
    folder.mkdir(parents=True, exist_ok=True)
    for slide in slides:
        for figure in slide.figures:
            source = config.DECKS_DIR / deck.id / figure.file
            if figure.slot or not source.exists():
                continue
            (folder / figure.file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, folder / figure.file)
    (folder / "deck.json").write_text(new.model_dump_json(), encoding="utf-8")
    return new


def record(deck: Deck, planned: list[dict], lines: list[dict], step: dict, budget: int) -> dict:
    """run["creative"]: where every line went, where each new slide came from, the planning step."""
    placed = {line_id: number for number, row in enumerate(planned, start=1) for line_id in row["lines"]}
    owners = {figure.id: slide.number for slide in deck.slides for figure in slide.figures}
    rows = []
    for number, row in enumerate(planned, start=1):
        old = sorted({int(line_id.split(".")[0]) for line_id in row["lines"]}
                     | {owners[figure_id] for figure_id in row["figures"] if figure_id in owners})
        rows.append({"number": number, "title": row["title"], "from": old, "picture": row["picture"],
                     "slot": slot_id(number) if row["picture"] else ""})
    return {"source_deck_id": deck.id, "budget": budget, "plan": step, "slides": rows,
            "lines": [{"id": line["id"], "slide": line["slide"], "text": line["text"],
                       "new": placed.get(line["id"])} for line in lines]}


# ------------------------------------------------------------------ after the run
def resolved(edits: list[dict]) -> dict[str, int | None]:
    """{line id: the new slide it was added to, or None when the lecturer left it out on purpose}."""
    done: dict[str, int | None] = {}
    for action in edits:
        if action.get("action") == "add_line":
            done[str(action["line"])] = int(action["slide"])
        elif action.get("action") == "leave_line":
            done[str(action["line"])] = None
    return done


def left_out(run: dict) -> list[dict]:
    """The lines on no new slide that the lecturer has not decided about yet, each with the new
    slide it fits best: the one holding most lines of the same old slide or, when none does, of the
    nearest old slide (the one before first)."""
    info = run.get("creative") or {}
    done = resolved([a for a in run.get("edits") or [] if a.get("repeat", 1) == 1])
    lines = info.get("lines") or []
    counts: dict[int, dict[int, int]] = {}
    for line in lines:
        if line.get("new"):
            counts.setdefault(line["slide"], {}).setdefault(line["new"], 0)
            counts[line["slide"]][line["new"]] += 1
    best = {old: max(near, key=near.get) for old, near in counts.items()}

    def nearest(old: int) -> int | None:
        for distance in range(0, 1000):
            for candidate in (old - distance, old + distance):
                if candidate in best:
                    return best[candidate]
            if old - distance < min(best, default=old) and old + distance > max(best, default=old):
                return None
        return None

    return [{**line, "suggested": nearest(line["slide"])} for line in lines
            if not line.get("new") and line["id"] not in done]


def kept_count(run: dict) -> tuple[int, int]:
    """(lines on a new slide, lines in all), with the lines the lecturer added back."""
    info = run.get("creative") or {}
    lines = info.get("lines") or []
    added = {line_id for line_id, slide in resolved(run.get("edits") or []).items() if slide}
    return sum(1 for line in lines if line.get("new") or line["id"] in added), len(lines)


def line_text(run: dict, line_id: str) -> dict | None:
    return next((line for line in (run.get("creative") or {}).get("lines") or [] if line["id"] == line_id), None)


def added_lines(edits: list[dict], number: int) -> list[str]:
    """The texts of the left out lines the lecturer added to new slide `number`, in order."""
    return [str(action["text"]) for action in edits
            if action.get("action") == "add_line" and int(action.get("slide") or 0) == number]


LIST_LAYOUTS = ("bullets", "steps", "callout", "two_column", "cards", "key_point")


def add_to_spec(spec: dict, text: str) -> dict:
    """The slide spec with `text` as one more point at the end of its list. Raises ValueError for a
    layout with no list (a title, a table, a quiz or a figure slide)."""
    layout = str(spec.get("layout") or "")
    if layout not in LIST_LAYOUTS:
        raise ValueError(f"This slide uses the {layout or 'unknown'} layout, which has no list to add a line to. "
                         "Add it to a slide with bullets or steps.")
    if layout == "two_column":
        right = dict(spec.get("right") or {})
        return {**spec, "right": {**right, "items": [*(right.get("items") or []), {"text": text}]}}
    return {**spec, "items": [*(spec.get("items") or []), {"text": text}]}


def with_added(slide: SlideIR, texts: list[str]) -> SlideIR:
    """The new slide with lines added back by the lecturer, so the checks read them as its own."""
    if not texts:
        return slide
    extra = SlideElement(id=f"c{slide.number}add", kind="text", text="\n".join(texts),
                         paragraphs=[Paragraph(text=text, bullet=True) for text in texts])
    return slide.model_copy(update={"elements": [*slide.elements, extra]})


def picture_prompt(run: dict, figure_id: str) -> str | None:
    """The prompt the AI picture of a creative slot is made from, or None for any other figure."""
    info = run.get("creative") or {}
    row = next((row for row in info.get("slides") or [] if row.get("slot") == figure_id), None)
    if row is None:
        return None
    knobs = run.get("knobs") or {}
    return images.creative_prompt(row["title"], row["picture"], knobs.get("picture_theme") or "match",
                                  knobs.get("picture_theme_text") or "", (run.get("theme") or {}))


# ------------------------------------------------------------------ the mock model
def mock_plan(context: dict) -> str:
    """The offline model's plan: the lines of two short old slides together, one slide otherwise,
    and a picture on the first slides after the cover with no figure, up to the number allowed."""
    lines = context.get("lines") or []
    by_slide: dict[int, list[dict]] = {}
    for line in lines:
        by_slide.setdefault(line["slide"], []).append(line)
    figures = context.get("figures") or []
    budget = int(context.get("budget") or 0)
    slides, waiting = [], []
    for number, own in by_slide.items():
        waiting += own
        if len(waiting) < 3 and number != max(by_slide):
            continue
        old = {line["slide"] for line in waiting}
        slides.append({"title": waiting[0]["text"][:40], "lines": [line["id"] for line in waiting],
                       "figures": [f for f in figures if any(f.startswith(f"s{n}f") for n in old)][:1],
                       "picture": ""})
        waiting = []
    for row in slides[1:]:                       # the first slide is the cover (row 247)
        if budget and not row["figures"]:
            row["picture"] = f"a scene about {row['title'].lower()}"
            budget -= 1
    return json.dumps({"slides": slides})
