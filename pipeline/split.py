"""Split dense pages: a page that holds more than one slide can show becomes several slides.

Slides mode keeps the deck's order, one slide per page. A book or lecture-notes PDF breaks that: an atom
chapter of 4 pages holds about 30 points, and 4 slides can only show them in tiny text. So, before the
slides are written (pipeline._execute, slides mode only, not creative):

1. Code finds the dense pages: more words than the knob split_dense_words, or more than MAX_LINES lines.
   Other pages are not touched and go to the model as before.
2. For each dense page, one model call plans its slides (the model decides what goes together): a short
   title and the ids of the page's lines for each slide, the page's figures with their lines. The same line
   ids and plan reader as creative slides (creative.py), so the model never writes slide text.
3. Code checks the plan: unknown or repeated ids are dropped (creative.parse_plan), a line left out is put
   on the slide that holds the line before it, so no line of the page is lost, a slide over the word limit
   is a finding, and a title whose words are not on the page gets the page title. One repair with the
   findings; if the reply still can not be used, code cuts the page at line boundaries.
4. The result is a deck of its own (as creative.derive): each part of a page shows the page's picture as
   its original, so the editor shows the same page beside each of its slides.

Each new slide is then written and checked like any slide: lost text and added text against its lines.
run["split"] records which page became which slides, how each plan ended, and the tokens spent.
"""
from __future__ import annotations

import math
import re
import shutil
import uuid
from typing import Callable

from . import config, creative
from .llm import LLMError, LLMResult
from .schemas import Deck, Figure, Item, SlideIR, SlideSpec

MAX_LINES = 14            # a page with more lines than this is dense whatever its word count
PART_WORDS = 75           # a teaching slide read at a large size: 165 made slides of small text (Razan,
                          # 4 December 2026, row 479); with 3 to 8 lines a slide is still never a micro-slide
STOP = set("the a an of and or to in on at for with is are was were be this that these those it its as by from "
           "into than then each".split())

SYSTEM = """A page of a lecture or a book holds more than one slide can show. Split it into slides. You never write
slide content: you only decide which lines go on which slide, in the page's order, with a short title.

Every line of the page has an id, such as 7.3 (the third line of page 7). Lines that start with "-" are
bullets, and more indentation is a sub-bullet.

Reply with one JSON object and nothing else:
{"slides": [{"title": "a short title", "lines": ["7.1", "7.2"], "figures": ["s7f1"]}]}

How to split:
- Use every line exactly once, in the page's order. A sub-bullet stays on the slide of its bullet.
- Put the lines about one idea on one slide: a definition with its example, a table with the line that
  introduces it. Start a new slide where the page starts a new idea.
- Fill each slide: about {words} words and 3 to 8 lines. Make as FEW slides as that allows; never a slide
  with one or two short lines when they fit on the slide before or after.
- Each title is at most 8 words, made of the page's own words (a heading of the page is a good title).
- A figure id (such as s7f1) is a picture of the page: put it on the slide with the lines it belongs to,
  at most once. A slide holds at most one figure."""

USER = """Split page {page} into slides. It has {lines} lines and about {count} words.

{page_text}"""

REPAIR = """Your split was refused by these checks. Fix every one and send the whole split again:
- {findings}

The page again:
{page_text}"""

Ask = Callable[[str, str, dict], LLMResult]
# Fits(title, line texts, figure ids) -> whether that slide fits at a readable size, measured in the browser.
Fits = Callable[[str, list[str], list[str]], bool]
DEFAULT_LIMIT = 90       # the PDF to slides mode splits pages with more words than this (run_settings, row 479)
MAX_HALVING = 3          # split only overflowing parts, with a hard depth limit per input slide
WHOLE_PDF_MAX_PAGES = 10 # review the whole PDF at once up to this many pages for a cohesive deck outline

DECK_SYSTEM = """You are an expert educational presentation designer planning slides from a WHOLE lecture or
exercise-sheet PDF. Do NOT summarize away content and do NOT fragment one problem across 8-9 sparse slides.
Your job is to group the document's exact lines and figures into cohesive, classroom-ready teaching slides.

Every line has an id like 2.4 (fourth line of page 2). Lines starting with "-" are bullets.

Reply with one JSON object and nothing else:
{"slides": [{"title": "a clear unique title", "lines": ["1.1", "1.2"], "figures": ["s1f1"]}]}

Stage 1 — Understand the whole PDF first:
- Identify every exercise, problem statement, given data, formula, calculation sequence, table, and final result.
- Keep related steps, sub-parts, and derivations together so every slide teaches one complete, coherent idea.

Stage 2 — Plan a concise, pedagogically structured deck:
- Use EVERY meaningful line once in document order. Never drop intermediate steps, equations, or final answers.
- Group each exercise or topic into roughly 2 to 4 well-filled slides (about {words} words max per slide):
  * e.g. Slide A: Exercise problem statement, given values & initial setup
  * e.g. Slide B: Grouped step-by-step calculations & intermediate steps
  * e.g. Slide C: Completed probability/summary table, marginal/conditional results & final answer
- Aim for roughly 2 to 4 slides per dense PDF page (e.g. a 4-page exercise sheet -> ~10 to 15 rich slides,
  NEVER 30+ tiny slides). NEVER create a slide with just 1 or 2 short lines when they belong on an adjacent slide.
- Give EVERY slide a distinct, descriptive pedagogical title (at most 8 words, using words from the document) —
  e.g. "Exercise 1: Problem & Joint Probabilities", "Exercise 2: Normalization Constant k".
  NEVER repeat the same title across consecutive slides and NEVER use "(cont.)" or a filename.
- Pair each figure id (e.g. s1f1, s2f1) with the exact lines that introduce or explain it (at most one figure
  per slide)."""

DECK_USER = """Review this entire {pages}-page PDF and organize it into a cohesive slide deck ({lines} lines, about {count} words).

{deck_text}"""


def words(text: str) -> int:
    return len(re.findall(r"\w+", str(text)))


LONG_LINE = 40           # a paragraph longer than this is cut at sentence ends, so slides can share it


def page_lines(deck: Deck, number: int) -> list[dict]:
    """The page's lines (creative.source_lines), a long paragraph cut into pieces of whole sentences: a book
    paragraph of 150 words could not go on any one slide. Ids are numbered again in order (7.1, 7.2...)."""
    out: list[dict] = []
    for line in creative.source_lines(deck, [number]):
        pieces = [line["text"]]
        if line["kind"] != "table" and words(line["text"]) > LONG_LINE:
            sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(])", line["text"])
            pieces = [""]
            for sentence in sentences:
                if pieces[-1] and words(pieces[-1]) + words(sentence) > LONG_LINE:
                    pieces.append("")
                pieces[-1] = (pieces[-1] + " " + sentence).strip()
        for piece in pieces:
            out.append({**line, "id": f"{number}.{len(out) + 1}", "text": piece})
    return out


SLIDE_SHAPE = 1.2       # a page this much wider than tall (4:3 is 1.33, 16:9 is 1.78) is a slide, not a book page


def slide_shaped(deck: Deck, number: int) -> bool:
    """The page is shaped like a slide: a deck saved as PDF from PowerPoint. Read from the page's picture made at
    upload (it keeps the page's shape); a portrait page (A4, letter: a book, notes) is not."""
    slide = next((s for s in deck.slides if s.number == number), None)
    if slide is None or not slide.image:
        return False
    try:
        from PIL import Image

        with Image.open(config.DECKS_DIR / deck.id / slide.image) as picture:
            width, height = picture.size
    except OSError:
        return False
    return width >= SLIDE_SHAPE * height


def is_pdf(deck: Deck) -> bool:
    return str(getattr(deck.kind, "value", deck.kind)).lower() == "pdf"


def is_dense(deck: Deck, number: int, limit: int) -> bool:
    """A PDF page shaped like a book page with more words than `limit` (0: never) or more than MAX_LINES lines.
    A slide is never split: a PowerPoint slide, or a PDF page shaped like one (a deck saved as PDF). It was made
    as one slide, and stays one."""
    if limit <= 0 or not is_pdf(deck) or slide_shaped(deck, number):
        return False
    lines = page_lines(deck, number)
    slide = next(s for s in deck.slides if s.number == number)
    separate_visuals = sum(bool(figure.vision_kind) for figure in slide.figures) >= 2
    return separate_visuals or sum(words(line["text"]) for line in lines) > limit or len(lines) > MAX_LINES


def estimate(deck: Deck, number: int, limit: int) -> int:
    """About how many slides a page becomes, by code, before any model call (shown when the lecturer chooses
    pages): 1, or its words over PART_WORDS for a dense page."""
    if not is_dense(deck, number, limit):
        return 1
    lines = page_lines(deck, number)
    return max(2, math.ceil(sum(words(line["text"]) for line in lines) / PART_WORDS))


MAX_TITLE_WORDS = 12


def _usable_title(title: str) -> bool:
    text = str(title or "").strip()
    if not text or re.search(r"\.(?:pdf|pptx?)$", text, re.I):
        return False
    # A sentence is not a title: "4. Generated pictures are read by OCR. A picture with a word ..." was one
    # (Razan's document, run 3ae743a6645f, slide 4, row 480).
    count = len(text.split())
    if count > MAX_TITLE_WORDS or (re.match(r"\d+[.)]\s", text) and count > 6):
        return False
    return bool(re.search(r"[A-Za-z]{3,}", text))


_TOKEN = re.compile(r"[a-z0-9.$%]+")


def _words_already_placed(figure: Figure, placed_words: set[str]) -> bool:
    """A drawn crop whose own words are lines already on the page's slides, such as a table rebuilt as a
    table: left off, not given a slide of its own titled "Slide" (Razan's document, run f3cf561fe836,
    slide 13 repeated slide 12's table, row 477)."""
    tokens = set(_TOKEN.findall(" ".join(figure.labels).casefold()))
    return figure.drawn and len(tokens) >= 6 and len(tokens & placed_words) >= 0.8 * len(tokens)


def _fallback_title(row: dict, text: dict[str, str], page_title: str, figures: dict | None = None) -> str:
    if _usable_title(page_title):
        return page_title
    for fid in row.get("figures") or []:
        if figures and fid in figures:
            fig = figures[fid][1]
            for cand in (fig.vision_caption, fig.vision_name):
                if _usable_title(cand):
                    return cand[:60]
    for line_id in row.get("lines") or []:
        cand = text.get(line_id, "").strip()
        if _usable_title(cand):
            return cand[:60]
    return "Slide"


def _title_on_page(title: str, page: str) -> bool:
    ws = [w for w in re.findall(r"[a-z]{3,}", title.lower()) if w not in STOP]
    known = page.lower()
    return bool(ws) and sum(w[:5] in known for w in ws) / len(ws) >= 0.6


def _introduces_formula(left: str, right: str) -> bool:
    """Recognize a display equation immediately after its introductory line."""
    return left.rstrip().endswith(":") and bool(re.match(
        r"^\s*(?:\$|\\\()?[\w·^_{},()\[\]/ ]{1,38}\s*(?:=|≈|≡|≤|≥)", right,
    ))


def check(planned: list[dict], lines: list[dict], page_title: str, limit: int,
          figures: dict | None = None) -> tuple[list[dict], list[str]]:
    """(the plan with every line placed, findings for the model). A left-out line goes on the slide that holds
    the line before it (the first slide when it is the first line), lines keep the page's order, and a title
    not made of the page's words becomes the page title. Findings: a slide over `limit` words, lines left out."""
    order = {line["id"]: k for k, line in enumerate(lines)}
    text = {line["id"]: line["text"] for line in lines}
    page = page_title + " " + " ".join(text.values())
    findings: list[str] = []
    placed = {line_id for row in planned for line_id in row["lines"]}
    missing = [line["id"] for line in lines if line["id"] not in placed]
    if missing:
        findings.append(f"Lines {', '.join(missing[:12])} are on no slide: use every line.")
    rows = [dict(row, lines=list(row["lines"])) for row in planned]
    for line_id in missing:
        before = [r for r in rows if any(order[i] < order[line_id] for i in r["lines"])]
        target = max(before, key=lambda r: max(order[i] for i in r["lines"])) if before else rows[0]
        target["lines"].append(line_id)
    # Avoid a dangling explanation on one slide and its equation on the next.
    owners = {line_id: row for row in rows for line_id in row["lines"]}
    for before, after in zip(lines, lines[1:]):
        left, right = owners[before["id"]], owners[after["id"]]
        if left is not right and _introduces_formula(before["text"], after["text"]):
            right["lines"].remove(after["id"])
            left["lines"].append(after["id"])
            owners[after["id"]] = left
            findings.append(f"Keep the equation on line {after['id']} with its introduction on line {before['id']}.")
    for k, row in enumerate(rows):
        row["lines"].sort(key=order.get)
        count = sum(words(text[i]) for i in row["lines"])
        if count > limit:
            findings.append(f"Slide {k + 1} ({row['title'][:40]}) has {count} words, at most {limit}: split it.")
        if not _usable_title(row["title"]) or not _title_on_page(row["title"], page):
            row["title"] = _fallback_title(row, text, page_title, figures)
    placed_words = {word for row in rows for i in row["lines"] for word in _TOKEN.findall(text.get(i, "").casefold())}
    # A crop whose words the plan placed as lines, on this slide or another, is shown once, as those lines: a
    # table crop sat small under the text of slide 15 and again rebuilt on slide 16 (run 3ae743a6645f, row 480).
    for row in rows:
        row["figures"] = [figure_id for figure_id in row["figures"] if not (
            figures and figure_id in figures and _words_already_placed(figures[figure_id][1], placed_words))]
    used_figures = {figure_id for row in rows for figure_id in row["figures"]}
    for figure_id in figures or {}:
        if figure_id in used_figures or _words_already_placed(figures[figure_id][1], placed_words):
            continue
        findings.append(f"Figure {figure_id} is on no slide: show it beside its related lines.")
        title = _fallback_title({"lines": [], "figures": [figure_id]}, text, page_title, figures)
        rows.append({"title": title, "lines": [], "figures": [figure_id], "picture": ""})
    rows = [row for row in rows if row["lines"] or row["figures"]]
    rows.sort(key=lambda r: min((order[i] for i in r["lines"]), default=len(order)))
    # No title found: the slide continues the last slide with lines from its figure's page ("Slide" on a
    # figure of its own, row 480). A figure's slide is sorted last, so the slide before it was the deck's
    # last one: "Cost Breakdown (cont.)" over the backprop figure (run 5a81794c7cae, slides 6 and 11).
    def page_of(line_id: str) -> str:
        return line_id.split(".", 1)[0]

    for k, row in enumerate(rows):
        if row["title"] != "Slide":
            continue
        pages = {str(figures[f][0]) for f in row["figures"] if figures and f in figures}
        same = [other for other in rows if other is not row and other["title"] != "Slide"
                and any(page_of(i) in pages for i in other["lines"])]
        before = same[-1] if same else (rows[k - 1] if k and rows[k - 1]["title"] != "Slide" else None)
        if before is not None:
            row["title"] = before["title"].removesuffix(" (cont.)") + " (cont.)"
    # Never mix two different Exercise/Problem headers on the same split slide: split cleanly at each new Exercise header!
    ex_hdr = re.compile(r"^\s*(?:exercise|problem)\s+(\d+)\b", re.IGNORECASE)
    isolated_rows: list[dict] = []
    for row in rows:
        r_lines = row["lines"]
        split_at: list[int] = []
        seen_ex: str | None = None
        for idx, lid in enumerate(r_lines):
            m_ex = ex_hdr.match(text.get(lid, ""))
            if m_ex:
                ex_num = m_ex.group(1)
                if seen_ex is not None and ex_num != seen_ex and idx > 0:
                    split_at.append(idx)
                elif seen_ex is None and idx > 0:
                    # A new Exercise header starting mid-slide after previous exercise's trailing lines!
                    split_at.append(idx)
                seen_ex = ex_num
        if not split_at:
            isolated_rows.append(row)
            continue
        cuts = [0] + split_at + [len(r_lines)]
        for ci in range(len(cuts) - 1):
            chunk_ids = r_lines[cuts[ci]:cuts[ci + 1]]
            if not chunk_ids:
                continue
            first_txt = text.get(chunk_ids[0], "").strip()
            m_ex = ex_hdr.match(first_txt)
            chunk_title = first_txt[:60] if m_ex else row["title"]
            isolated_rows.append({
                "title": chunk_title,
                "lines": chunk_ids,
                "figures": row["figures"] if ci == 0 else [],
                "picture": row.get("picture", "") if ci == 0 else "",
            })
    return isolated_rows, findings


def cut(lines: list[dict], figures: list[str], page_title: str, limit: int) -> list[dict]:
    """The page cut by code, when no plan could be used: lines in order, a new slide before the limit, the
    page's figures on the first slide. Titles "Page title (1 of 3)"."""
    parts: list[list[str]] = [[]]
    count = 0
    for line in lines:
        n = words(line["text"])
        if parts[-1] and (count + n > limit or len(parts[-1]) >= 8) and not (line["level"] and line["bullet"]):
            parts.append([])
            count = 0
        parts[-1].append(line["id"])
        count += n
    assignments = [(ids, figures[:1] if k == 0 else []) for k, ids in enumerate(parts)]
    assignments.extend(([], [figure_id]) for figure_id in figures[1:])
    total = len(assignments)
    title = page_title or "Page"
    return [{"title": f"{title} ({k + 1} of {total})" if total > 1 else title, "lines": ids,
             "figures": owned, "picture": ""} for k, (ids, owned) in enumerate(assignments)]



def overflow(rows: list[dict], lines: list[dict], limit: int) -> int:
    """How far a plan is from fitting: the words over `limit` summed over its slides."""
    text = {line["id"]: line["text"] for line in lines}
    return sum(max(0, sum(words(text.get(i, "")) for i in row["lines"]) - limit) for row in rows)


def _half_title(title: str, first: str, second: str, page_titles: dict[str, str] | None) -> str:
    """The second half's title: its own page's title when it starts on another page than the first half, else
    "... (cont.)"."""
    page = second.split(".", 1)[0]
    if page_titles and page != first.split(".", 1)[0] and _usable_title(page_titles.get(page, "")):
        return page_titles[page]
    return f"{title} (cont.)"


def halves(row: dict, text: dict[str, str], page_titles: dict[str, str] | None = None) -> list[dict]:
    """A slide cut in two at the line nearest half its words (a sub-bullet stays with its bullet's side);
    the figure stays on the first half. The second half is titled "... (cont.)", or by its own page's title
    (`page_titles`, by page number) when the cut falls between two pages; a cut at a page break is preferred."""
    ids = row["lines"]
    total = sum(words(text[i]) for i in ids)
    best, best_distance, run_ = None, float("inf"), 0
    for k in range(1, len(ids)):
        run_ += words(text[ids[k - 1]])
        if _introduces_formula(text[ids[k - 1]], text[ids[k]]):
            continue
        distance = abs(run_ - total / 2)
        if page_titles and ids[k - 1].split(".", 1)[0] != ids[k].split(".", 1)[0]:
            distance /= 2          # a page break is a natural place to cut
        if distance < best_distance:
            best = k
            best_distance = distance
    if best is None:
        return [row]
    title = row["title"].removesuffix(" (cont.)")
    second = _half_title(title, ids[0], ids[best], page_titles)
    return [{**row, "lines": ids[:best]}, {"title": second, "lines": ids[best:], "figures": [], "picture": ""}]


def fit(rows: list[dict], lines: list[dict], fits: Fits | None, limit: int,
        page_titles: dict[str, str] | None = None) -> tuple[list[dict], int]:
    """(the slides, how many were cut). A slide over `limit` words, or one that does not fit at a readable size
    when `fits` measures it, is cut in two by code, again until it fits (at most MAX_HALVING times)."""
    text = {line["id"]: line["text"] for line in lines}
    out, cuts = [], 0

    def ok(row):
        if sum(words(text[i]) for i in row["lines"]) > limit:
            return False
        return fits is None or fits(row["title"], [text[i] for i in row["lines"]], list(row["figures"]))

    def place(row, depth):
        nonlocal cuts
        if len(row["lines"]) < 2 or depth >= MAX_HALVING or ok(row):
            out.append(row)
            return
        parts = halves(row, text, page_titles)
        if len(parts) == 1:
            out.append(row)
            return
        if len(row["lines"]) <= 3 and sum(words(text[i]) for i in row["lines"]) <= limit:
            # When splitting already short content, both candidate slides must fit.
            # An overflow that the cut cannot resolve should not produce sparse fragments.
            if all(ok(part) for part in parts):
                out.extend(parts)
                cuts += 1
            else:
                out.append(row)
            return
        cuts += 1
        for part in parts:
            place(part, depth + 1)
    for row in rows:
        place(row, 0)
    return out, cuts


def _captioned_visuals(lines: list[dict], figures: dict[str, tuple[int, Figure]]) -> list[dict]:
    """Keep stand-alone captioned photos or charts with the headings printed above them."""
    if len(figures) < 2 or sum(words(line["text"]) for line in lines) > 30:
        return []
    items = list(figures.items())
    captions = [figure.vision_caption for _, (_, figure) in items]
    if any(not caption for caption in captions) or len(set(captions)) != len(captions):
        return []
    if any(figure.vision_kind not in ("photo", "chart", "illustration") for _, (_, figure) in items):
        return []
    plan = [{"title": heading, "lines": [], "figures": [key], "picture": ""}
            for heading, (key, _) in zip(captions, items)]
    targets = {caption.casefold(): index for index, caption in enumerate(captions)}
    current = 0
    for line in lines:
        current = targets.get(line["text"].strip().casefold(), current)
        plan[current]["lines"].append(line["id"])
    return plan


def plan_page(deck: Deck, slide: SlideIR, limit: int, ask: Ask, fits: Fits | None = None, *,
              teaching_focus: str = "") -> tuple[list[dict], dict]:
    """(the page's slides, the record of its planning). At most two model calls."""
    lines = page_lines(deck, slide.number)
    figures = creative._owned_figures(deck, [slide.number])
    visual_slides = _captioned_visuals(lines, figures)
    if visual_slides:
        return visual_slides, {"page": slide.number, "calls": 0, "input_tokens": 0, "output_tokens": 0,
                               "status": "matched source figures to captions", "findings": [], "error": "",
                               "cut_to_fit": 0}
    page_text = creative.deck_text(deck, [slide.number], lines, figures)
    visual_context = [f"{key}: {figure.vision_kind}, {figure.vision_name}" for key, (_, figure) in figures.items()
                      if figure.vision_kind]
    if visual_context:
        page_text += "\n\nSource visual descriptions:\n" + "\n".join(visual_context)
    target = PART_WORDS
    system = SYSTEM.replace("{words}", str(target))
    if teaching_focus:
        system += "\n\n" + TEACHING_SPLIT
        page_text += "\n\nTeaching focus:\n" + teaching_focus
    user = (USER.replace("{page}", str(slide.number)).replace("{lines}", str(len(lines)))
            .replace("{count}", str(sum(words(line["text"]) for line in lines))).replace("{page_text}", page_text))
    record = {"page": slide.number, "calls": 0, "input_tokens": 0, "output_tokens": 0, "status": "first time",
              "findings": [], "error": ""}
    context = {"mode": "split_plan", "lines": lines, "figures": list(figures), "words": target}
    findings: list[str] = []
    best: list[dict] = []
    for attempt in range(2):
        prompt = user if attempt == 0 else REPAIR.replace("{findings}", "\n- ".join(findings[:12])).replace(
            "{page_text}", page_text)
        try:
            result = ask(system, prompt, {**context, "attempt": attempt})
        except LLMError as error:
            record["error"] = str(error)[:300]
            break
        record["calls"] += 1
        record["input_tokens"] += result.input_tokens
        record["output_tokens"] += result.output_tokens
        planned, notes = creative.parse_plan(result.text, lines, figures, 0, True)
        if not planned:
            findings = notes or ["The reply could not be read."]
            record["findings"].append(findings[:10])
            continue
        rows, findings = check(planned, lines, slide.title, round(target * 1.3), figures)
        record["findings"].append(findings[:10])
        if not best or overflow(rows, lines, round(target * 1.3)) <= overflow(best, lines, round(target * 1.3)):
            best = rows
        if not findings:
            record["status"] = "first time" if attempt == 0 else "repaired"
            break
    else:
        if best:      # the last plan had findings code fixed (left-out lines placed); too long slides cut below
            record["status"] = "kept with findings"
    if not best:
        record["status"] = "cut by code"
        best = cut(lines, list(figures), slide.title, target)
    best, record["cut_to_fit"] = fit(best, lines, fits, round(target * 1.3))
    return best, record


TEACHING_SPLIT = (
    "Use the source-anchored teaching guidance to decide where a new slide is useful. "
    "Introduce a new term with a meaningful observation or example before the formal explanation. "
    "Give a beginner an extra slide when moving from a diagram to an equation, or when a mechanism "
    "has a distinct intermediate state. Use a separate group for a figure-led explanation and a "
    "separate group for a worked calculation when they would compete for the slide. "
    "Assign a contiguous group of original source lines to each step and preserve the figure and line coverage."
)


def plan_deck(deck: Deck, numbers: list[int], limit: int, ask: Ask, fits: Fits | None = None, *,
              teaching_focus: str = "") -> tuple[dict[int, list[dict]] | None, list[dict]]:
    """Review the whole PDF first in one holistic call so slide titles, groupings, and figure placements
    form one coherent presentation instead of disconnected per-page splits."""
    selected = [s for s in deck.slides if s.number in numbers]
    if not (2 <= len(selected) <= WHOLE_PDF_MAX_PAGES):
        return None, []
    all_lines: list[dict] = []
    all_figures: dict[str, tuple[int, Figure]] = {}
    page_blocks: list[str] = []
    for slide in selected:
        plines = page_lines(deck, slide.number)
        pfigs = creative._owned_figures(deck, [slide.number])
        all_lines.extend(plines)
        all_figures.update(pfigs)
        block = f"=== Page {slide.number} ===\n" + creative.deck_text(deck, [slide.number], plines, pfigs)
        vctx = [f"{k}: {fig.vision_kind}, {fig.vision_name}" for k, (_, fig) in pfigs.items() if fig.vision_kind]
        if vctx:
            block += "\nVisuals on page:\n" + "\n".join(vctx)
        page_blocks.append(block)
    if not all_lines:
        return None, []
    deck_text = "\n\n".join(page_blocks)
    target = PART_WORDS
    system = DECK_SYSTEM.replace("{words}", str(target))
    if teaching_focus:
        system += "\n\n" + TEACHING_SPLIT
        deck_text += "\n\nTeaching focus:\n" + teaching_focus
    user = (DECK_USER.replace("{pages}", str(len(selected)))
            .replace("{lines}", str(len(all_lines)))
            .replace("{count}", str(sum(words(line["text"]) for line in all_lines)))
            .replace("{deck_text}", deck_text))
    record = {"page": 0, "calls": 0, "input_tokens": 0, "output_tokens": 0, "status": "whole pdf",
              "findings": [], "error": "", "cut_to_fit": 0}
    context = {"mode": "split_plan", "lines": all_lines, "figures": list(all_figures), "words": target}
    findings: list[str] = []
    best: list[dict] = []
    for attempt in range(2):
        prompt = user if attempt == 0 else REPAIR.replace("{findings}", "\n- ".join(findings[:12])).replace(
            "{page_text}", deck_text)
        try:
            result = ask(system, prompt, {**context, "attempt": attempt})
        except LLMError as error:
            record["error"] = str(error)[:300]
            break
        record["calls"] += 1
        record["input_tokens"] += result.input_tokens
        record["output_tokens"] += result.output_tokens
        planned, notes = creative.parse_plan(result.text, all_lines, all_figures, 0, True)
        if not planned:
            findings = notes or ["The reply could not be read."]
            record["findings"].append(findings[:10])
            continue
        rows, findings = check(planned, all_lines, deck.name, round(target * 1.3), all_figures)
        record["findings"].append(findings[:10])
        # The repair is kept only when it is not worse: a repair put the whole 6 page PDF on one slide of 884 words,
        # which code then cut into halves all titled "Academic Review Statistics (cont.)" (run cf9b9e48c3f7).
        if not best or overflow(rows, all_lines, round(target * 1.3)) <= overflow(best, all_lines, round(target * 1.3)):
            best = rows
        if not findings:
            record["status"] = "whole pdf first time" if attempt == 0 else "whole pdf repaired"
            break
    if not best:
        return None, []
    titles = {str(slide.number): slide.title for slide in selected}
    best, record["cut_to_fit"] = fit(best, all_lines, fits, round(target * 1.3), titles)
    # Map each planned slide back to its primary source PDF page so original-page previews match accurately.
    by_page: dict[int, list[dict]] = {s.number: [] for s in selected}
    for row in best:
        if row["lines"]:
            src_page = int(row["lines"][0].split(".", 1)[0])
        elif row["figures"] and row["figures"][0] in all_figures:
            src_page = all_figures[row["figures"][0]][0]
        else:
            src_page = selected[0].number
        by_page.setdefault(src_page, []).append(row)
    return by_page, [record]


def derive(deck: Deck, numbers: list[int], plans: dict[int, list[dict]]) -> tuple[Deck, dict[int, list[int]]]:
    """The deck with each dense page replaced by its slides, numbered again from 1; pages not split are
    copied as they are. Returns (the new deck, {page: its new slide numbers})."""
    figures = {figure.id: figure for slide in deck.slides for figure in slide.figures}
    all_known = {line["id"]: line for slide in deck.slides if slide.number in numbers
                 for line in page_lines(deck, slide.number)}
    slides: list[SlideIR] = []
    became: dict[int, list[int]] = {}
    for slide in deck.slides:
        if slide.number not in numbers:
            continue
        if slide.number not in plans:
            slides.append(slide.model_copy(update={"number": len(slides) + 1}))
            became[slide.number] = [len(slides)]
            continue
        first = True
        for row in plans[slide.number]:
            number = len(slides) + 1
            own = [figures[f].model_copy(update={"cover": False, "logo": False}) for f in row["figures"] if f in figures]
            title = own[0].vision_caption if not row["lines"] and own and own[0].vision_caption else row["title"]
            slides.append(SlideIR(number=number, title=title, worked_stage=row.get("worked_stage", ""),
                                  elements=creative._elements(number, title, [all_known[i] for i in row["lines"] if i in all_known]),
                                  figures=own, image=slide.image, notes=slide.notes if first else "",
                                  pictures_read=slide.pictures_read, picture_read=slide.picture_read))
            became.setdefault(slide.number, []).append(number)
            first = False
    new = Deck(id=uuid.uuid4().hex[:12], name=deck.name, kind=deck.kind, slides=slides,
               suggested_theme=deck.suggested_theme, theme_source=deck.theme_source)
    source, folder = config.DECKS_DIR / deck.id, config.DECKS_DIR / new.id
    folder.mkdir(parents=True, exist_ok=True)
    files = {s.image for s in slides if s.image} | {f.file for s in slides for f in s.figures if not f.slot}
    for name in files:
        if (source / name).exists():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, folder / name)
    (folder / "deck.json").write_text(new.model_dump_json(), encoding="utf-8")
    return new, became


_PAGE_STAMP = re.compile(
    r"^(?:page\s+\d+(?:\s*(?:of|/)\s*\d+)?|\d+\s*/\s*\d+|©\s*\d{4}\b.*|copyright\s+©?\s*\d{4}\b.*)$",
    re.IGNORECASE,
)


def strip_boilerplate(deck: Deck, numbers: list[int]) -> None:
    """Remove repeated PDF running headers/footers (e.g. 'Page 5 of 9', repeated course/author stamps
    appearing on >= 2 pages) before splitting so slides never carry raw textbook page footers."""
    selected = [s for s in deck.slides if s.number in numbers]
    if len(selected) < 2:
        return
    counts: dict[str, int] = {}
    for slide in selected:
        seen_page: set[str] = set()
        for el in slide.elements:
            if el.kind != "text":
                continue
            for p in el.paragraphs:
                norm = " ".join(p.text.split()).casefold()
                if norm and len(norm) <= 60 and norm not in seen_page:
                    counts[norm] = counts.get(norm, 0) + 1
                    seen_page.add(norm)
    repeated = {k for k, n in counts.items() if n >= 2 and not _SOLUTION_LABEL.fullmatch(k) and not re.search(r"[=≈≡]|^\(\d+\)", k)}
    for slide in selected:
        kept_els = []
        for el in slide.elements:
            if el.kind != "text" or not el.paragraphs:
                kept_els.append(el)
                continue
            kept_p = [
                p for p in el.paragraphs
                if not _PAGE_STAMP.fullmatch(p.text.strip())
                and " ".join(p.text.split()).casefold() not in repeated
            ]
            if kept_p:
                kept_els.append(el.model_copy(update={"paragraphs": kept_p,
                                                      "text": "\n".join(p.text for p in kept_p)}))
        slide.elements = kept_els


_SOLUTION_LABEL = re.compile(r"(?:worked\s+)?solution\s*:?", re.IGNORECASE)
_NUMERICAL_RESULT = re.compile(r"[^=]{1,32}=\s*[+\-\u2212]?\s*\d+(?:[.,]\d+)?(?:\s+[\w/\u00b0]+)?\s*[.]?")


def is_worked_example(slide: SlideIR) -> bool:
    """Identify split worked stages and explicitly marked unsplit calculations."""
    if slide.worked_stage:
        return True
    lines = slide.source_texts(False)
    marker = next((index for index, line in enumerate(lines) if _SOLUTION_LABEL.fullmatch(line.strip())), None)
    return marker is not None and any("=" in line for line in lines[marker + 1:])


def _worked_page(deck: Deck, page: SlideIR) -> list[dict]:
    """A marked numerical exercise with complete original equation crops has a source order."""
    lines = page_lines(deck, page.number)
    figures = list(creative._owned_figures(deck, [page.number]).values())
    if not 1 <= len(figures) <= 2 or any(figure.vision_kind != "equation" for _, figure in figures):
        return []
    if any(line["kind"] == "table" for line in lines):
        return []
    marker = next((i for i, line in enumerate(lines) if _SOLUTION_LABEL.fullmatch(line["text"])), 0)
    if marker < 2 or marker + 2 >= len(lines) or not _NUMERICAL_RESULT.fullmatch(lines[-1]["text"]):
        return []
    problem = lines[:marker]
    if words(problem[0]["text"]) <= 5 and not problem[0]["text"].rstrip().endswith(("?", ":")):
        title, problem = problem[0]["text"], problem[1:]
    else:
        title = "The problem"
    equations = sorted((figure for _, figure in figures), key=lambda figure: figure.box[1] if figure.box else 0)
    parts = [
        ("problem", title, problem, []),
        ("derivation", "From the principle to the equation", lines[marker + 1:-1], [equations[0].id]),
    ]
    if len(equations) == 2:
        parts.append(("substitution", "Substitute the given values", [], [equations[1].id]))
    parts.append(("result", "The result", lines[-1:], []))
    return [{"worked_stage": stage, "title": heading, "lines": [line["id"] for line in body],
             "figures": images, "picture": ""} for stage, heading, body, images in parts]


def worked_spec(slide: SlideIR, allowed: list[str]) -> SlideSpec | None:
    """Use the selected presentation template with content organised by the exercise's stage."""
    if not slide.worked_stage:
        return None
    body: list[str] = []
    for line in slide.source_texts(False):
        if not line.strip() or line == slide.title:
            continue
        if body and re.match(r"[a-z]", line) and not body[-1].endswith((".", ":", "?", "!")):
            body[-1] += " " + line
        else:
            body.append(line)
    figures = [figure.id for figure in slide.figures if figure.vision_kind == "equation"]
    common = {"title": slide.title, "worked_stage": slide.worked_stage}
    if figures and "figure" in allowed:
        return SlideSpec(layout="figure", text="\n".join(body), figures=figures, **common)
    if slide.worked_stage == "result" and "callout" in allowed:
        return SlideSpec(layout="callout", text="\n".join(body), **common)
    if slide.worked_stage == "problem" and "callout" in allowed and body and re.match(
        r"(?:calculate|find|determine|compute|what|how)\b", body[-1], re.IGNORECASE
    ):
        return SlideSpec(layout="callout", text=body[-1],
                         items=[Item(text=line, bullet=False) for line in body[:-1]], **common)
    if "bullets" in allowed:
        return SlideSpec(layout="bullets", figures=figures,
                         items=[Item(text=line, bullet=False) for line in body], **common)
    return None


FIGURE_APART_WORDS = 60    # a presentation page with more words than this beside its figures gets a figure slide


def figures_apart(deck: Deck, numbers: list[int], protected: set[int]) -> dict[int, list[dict]]:
    """A presentation kept whole ("Keep my content"): a page whose figures share it with a table or more than
    FIGURE_APART_WORDS words becomes two slides, its text (as the model lays it out) and then its figures alone, at
    full size. Kept on one slide, the 9 step pipeline and its diagram overflowed and two charts under a table were
    cut off (run 0a89555df3b7, Razan, 5 December 2026)."""
    plans: dict[int, list[dict]] = {}
    for slide in deck.slides:
        if slide.number not in numbers or slide.number in protected:
            continue
        lines = page_lines(deck, slide.number)
        page_words = {word for line in lines for word in _TOKEN.findall(line["text"].casefold())}
        # A table cut out as a picture is already the page's table: shown again it repeated the review and the
        # cost tables on a slide of their own (run a5e8e35747a1, slides 6 and 15).
        own = [f for f in slide.figures if not (f.cover or f.logo or f.slot) and not _table_picture(f, page_words)]
        # A table cut out as a picture whose words are not on the page is the page's table: it stays with the text
        # (the review table of run 285795486bb0, page 3); charts and diagrams go to their own slide.
        tables = [f.id for f in own if _table_like(f)]
        figures = [f.id for f in own if f.id not in tables]
        if not figures or not lines:
            continue
        table = bool(tables) or any(line.get("kind") == "table" for line in lines)
        if not table and sum(words(line["text"]) for line in lines) <= FIGURE_APART_WORDS:
            continue
        # The labels of a diagram are read as lines of the page too ("1 Read the PDF CODE"): they are on the
        # figure's slide, so the text slide leaves them out (run a5e8e35747a1, slides 3 and 7). Read from every
        # diagram: figure recovery marks the same diagram drawn in one run and an illustration in the next.
        labels = {word for f in own if f.id in figures for word in _TOKEN.findall(" ".join(f.labels).casefold())}
        text = [line for line in lines if not _diagram_label(line["text"], labels)] or lines
        # Steps the diagram already names ("1. CODE Read the PDF. The PDF is read...") are the diagram: the page
        # becomes the diagram, large, with the lines it does not show (Razan: "keep the image instead").
        named = [line for line in text if _named_step(line["text"], labels)]
        if len(named) >= 3 and len(named) >= 0.6 * sum(bool(STEP.match(line["text"])) for line in text):
            rest = [line["id"] for line in text if line not in named]
            plans[slide.number] = [{"title": slide.title, "lines": rest, "figures": figures, "picture": ""}]
            continue
        plans[slide.number] = [{"title": slide.title, "lines": [line["id"] for line in text], "figures": tables,
                                "picture": ""},
                               {"title": slide.title, "lines": [], "figures": figures, "picture": ""}]
    return plans


def _table_like(figure: Figure) -> bool:
    """A crop drawn with lines and words but no picture kind: a table cut out as a picture."""
    return figure.drawn and not figure.vision_kind and len(figure.labels) >= 2


STEP = re.compile(r"^\s*\d{1,2}[.)]\s+")


def _named_step(text: str, labels: set[str]) -> bool:
    """A numbered step whose name (up to its first full stop) is written in the diagram."""
    if not labels or not STEP.match(text):
        return False
    name = STEP.sub("", text).split(".")[0]
    tokens = _TOKEN.findall(name.casefold())
    return bool(tokens) and len(tokens) <= DIAGRAM_LABEL_WORDS and all(token in labels for token in tokens)


DIAGRAM_LABEL_WORDS = 8


def _table_picture(figure: Figure, page_words: set[str]) -> bool:
    """A drawn crop that is no diagram (no vision kind) and whose words are on the page: a table's picture."""
    tokens = set(_TOKEN.findall(" ".join(figure.labels).casefold()))
    return (figure.drawn and not figure.vision_kind and len(tokens) >= 2
            and len(tokens & page_words) >= 0.8 * len(tokens))


def _diagram_label(text: str, labels: set[str]) -> bool:
    """A short line made only of a drawn diagram's own words."""
    tokens = _TOKEN.findall(text.casefold())
    return bool(tokens) and len(tokens) <= DIAGRAM_LABEL_WORDS and all(token in labels for token in tokens)


def split(deck: Deck, numbers: list[int], limit: int, ask: Ask, fits: Fits | None = None, *,
          worked_examples: bool = False, pedagogy: dict | None = None,
          protected_pages: set[int] | None = None, keep_figures_apart: bool = False) -> tuple[Deck | None, dict]:
    """(the new deck, or None when no page needs it; the record for run["split"]). Reviews the whole PDF
    holistically when 2 to WHOLE_PDF_MAX_PAGES dense pages are selected; otherwise plans per page."""
    from .pedagogical_planner import lesson_focus

    if is_pdf(deck):
        strip_boilerplate(deck, numbers)
    protected = protected_pages or set()
    presentation = (pedagogy or {}).get("archetype") == "project_presentation"
    if presentation:
        # A presentation keeps one slide per page: the slide shows its main points beside a big visual and the
        # rest goes to the speaker notes word for word (export.deck_notes). Two long pages made the whole PDF
        # planner split all four selected pages into eight "(cont.)" slides (run a35f8619016d, 3 December 2026).
        apart = figures_apart(deck, numbers, protected) if keep_figures_apart else {}
        if not apart:
            return None, {}
        new, became = derive(deck, numbers, apart)
        pages = [{"page": n, "calls": 0, "input_tokens": 0, "output_tokens": 0, "status": "figures on their own slide",
                  "findings": [], "error": "", "cut_to_fit": 0, "slides": became.get(n, [])} for n in apart]
        return new, {"source_deck_id": deck.id, "limit": limit, "pages": pages,
                     "became": {str(k): v for k, v in became.items()}, "input_tokens": 0, "output_tokens": 0}

    selected = [slide for slide in deck.slides if slide.number in numbers]
    content = [slide for slide in selected if slide.number not in protected]
    plans: dict[int, list[dict]] = {}
    pages: list[dict] = []
    if worked_examples and limit > 0 and is_pdf(deck):
        for slide in content:
            rows = [] if slide_shaped(deck, slide.number) else _worked_page(deck, slide)
            if not rows:
                continue
            plans[slide.number] = rows
            pages.append({"page": slide.number, "calls": 0, "input_tokens": 0, "output_tokens": 0,
                          "status": "worked exercise from the source", "findings": [], "error": "", "cut_to_fit": 0})
    remaining = [slide for slide in content if slide.number not in plans]
    dense_pages = [slide for slide in remaining if is_dense(deck, slide.number, limit)]
    whole_plans = {}
    # The whole-document planner can mix adjacent pages. Keep section breaks between their own content.
    crosses_divider = bool(remaining) and any(remaining[0].number < number < remaining[-1].number
                                               for number in protected)
    if (len(dense_pages) >= 2 and is_pdf(deck) and len(remaining) <= WHOLE_PDF_MAX_PAGES
            and not crosses_divider and not any(slide_shaped(deck, s.number) for s in remaining)):
        whole_plans, whole_records = plan_deck(
            deck, [slide.number for slide in remaining], limit, ask, fits,
            teaching_focus=lesson_focus(pedagogy, remaining),
        )
        if whole_plans:
            plans.update(whole_plans)
            pages.extend(whole_records)
    if not whole_plans:
        for slide in remaining:
            if is_dense(deck, slide.number, limit):
                plans[slide.number], record = plan_page(
                    deck, slide, limit, ask, fits, teaching_focus=lesson_focus(pedagogy, [slide]),
                )
                pages.append(record)
            elif fits is not None and is_pdf(deck) and not slide_shaped(deck, slide.number):
                lines = page_lines(deck, slide.number)
                whole = [{"title": slide.title, "lines": [line["id"] for line in lines],
                          "figures": list(creative._owned_figures(deck, [slide.number])), "picture": ""}]
                rows, cuts = fit(whole, lines, fits, 10**6)
                if cuts:
                    plans[slide.number] = rows
                    pages.append({"page": slide.number, "calls": 0, "input_tokens": 0, "output_tokens": 0,
                                  "status": "did not fit: cut by code", "findings": [], "error": "", "cut_to_fit": cuts})
    if not plans:
        return None, {}
    new, became = derive(deck, numbers, plans)
    for record in pages:
        if record["page"] == 0:
            record["slides"] = [n for nums in became.values() for n in nums]
        else:
            record["slides"] = became.get(record["page"], [])
    return new, {"source_deck_id": deck.id, "limit": limit, "pages": pages, "became": {str(k): v for k, v in became.items()},
                 "input_tokens": sum(p["input_tokens"] for p in pages), "output_tokens": sum(p["output_tokens"] for p in pages)}


def mock_plan(context: dict) -> str:
    """The mock provider's split: every few lines a new slide, titled by its first words."""
    import json

    lines = context.get("lines") or []
    rows, current, count = [], [], 0
    for line in lines:
        n = words(line["text"])
        if current and count + n > int(context.get("words") or PART_WORDS):
            rows.append(current)
            current, count = [], 0
        current.append(line)
        count += n
    if current:
        rows.append(current)
    figures = list(context.get("figures") or [])
    return json.dumps({"slides": [{"title": " ".join(r[0]["text"].split()[:4]), "lines": [x["id"] for x in r],
                                   "figures": figures[:1] if k == 0 else []} for k, r in enumerate(rows)]})
