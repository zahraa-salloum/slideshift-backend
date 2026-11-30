"""Explain with an animation, on the video's ideas: one slide shown as timed builds, like PowerPoint entrance
animations (Razan, 29 November 2026). Replaces the GIF of explain.py, which drew a nested AI/ML/DL/GenAI slide
as four tiny boxes and dropped the book figure.

The scene is made by code from the slide (no model call), with what the video's worked examples showed works:
* the slide's own figure is the anchor, shown whole;
* the slide's points and equations are the parts, each appearing at its own time (1 s, then every 1.6 s);
  an equation is written as maths (board_math) under its step, like the video's board;
* a part that names a label printed on the figure circles that label when it appears (positions from the PDF);
* every word is the slide's, so the text checks read the page as any slide.

render.py draws it (layout "explained"); CSS plays the builds; a browser run by the checks or printing to PDF
sees the finished slide; pptx_export gives each part a PowerPoint entrance animation at the same time.
"""
from __future__ import annotations

import re

from . import board_math, config, readable

FIRST_AT = 1.0          # seconds before the first part appears (the figure is there from the start)
STEP_AT = 1.6           # seconds between two parts
MAX_RINGS = 3           # labels circled with one part
_SKIP_LABELS = {"the", "and", "for", "with", "from", "this", "that", "are", "was", "has", "its"}


def label_positions(deck, slide, figure) -> dict[str, tuple[float, float, float, float]]:
    """Words printed inside the figure on its PDF page: centre, width and height as shares of the figure (0..1)."""
    if figure is None or len(figure.box) != 4:
        return {}
    try:
        import pymupdf

        from . import diagrams

        pdf = diagrams.source_pdf(config.DECKS_DIR / deck.id)
        index = next((i for i, s in enumerate(deck.slides) if s.number == slide.number), None)
        if not pdf.exists() or index is None:
            return {}
        x0, y0, x1, y1 = figure.box
        fw, fh = max(1.0, x1 - x0), max(1.0, y1 - y0)
        found: dict[str, tuple[float, float, float, float]] = {}
        with pymupdf.open(pdf) as doc:
            if index >= doc.page_count:
                return {}
            page = doc[index]
            words = [(w[0], w[1], w[2], w[3], w[4]) for w in page.get_text("words")]
            if not any(x0 <= (w[0] + w[2]) / 2 <= x1 and y0 <= (w[1] + w[3]) / 2 <= y1 for w in words):
                # A figure that is a picture has no PDF words: its labels are read by OCR (local, no model),
                # so "GenAI" on the nested AI/ML/DL/GenAI picture is circled when its point appears.
                from . import ocr

                words = []
                for line in ocr.read(page, pymupdf.Rect(x0, y0, x1, y1)):
                        lx0, ly0, lx1, ly1 = line.box
                        tokens = line.text.split()
                        width = (lx1 - lx0) / max(1, len(line.text))
                        at = 0
                        for token in tokens:          # each word at its share of the line
                            start = line.text.find(token, at)
                            at = start + len(token)
                            words.append((lx0 + start * width, ly0, lx0 + at * width, ly1, token))
            for wx0, wy0, wx1, wy1, word in words:
                cx, cy = (wx0 + wx1) / 2, (wy0 + wy1) / 2
                clean = readable.clean(word).strip(".,:;()")
                if x0 <= cx <= x1 and y0 <= cy <= y1 and len(clean) >= 2 and clean.lower() not in _SKIP_LABELS:
                    found.setdefault(clean, ((cx - x0) / fw, (cy - y0) / fh, (wx1 - wx0) / fw, (wy1 - wy0) / fh))
        return found
    except Exception:  # noqa: BLE001 - no positions: the parts still build, with no circles
        return {}


def _ring(name: str, box) -> dict:
    x, y, w, h = box
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4), "name": name}


def _rings(text: str, labels: dict[str, tuple[float, float, float, float]]) -> list[dict]:
    """The labels a part is about: the one it starts with ("DL: A sub-division of ML ..." circles DL, not ML),
    otherwise every label it names, at most MAX_RINGS."""
    # Only names can be circled (a capital or a digit: GenAI, R1, VB), not the description words printed in the
    # picture ("learning", "algorithms"); OCR reads a capital I as a small l ("GenAl"), so both compare the same.
    def same(name: str) -> str:
        return name.upper().replace("L", "I")

    names = {same(name): (name, pos) for name, pos in labels.items() if re.search(r"[A-Z0-9]", name)}
    head = re.match(r"\s*([^\s:]{1,20})\s*:", text)
    if head and same(head.group(1)) in names:
        name, box = names[same(head.group(1))]
        return [_ring(name, box)]
    out = []
    words = {same(w) for w in re.findall(r"[\w]+", text)}
    for key, (name, box) in names.items():
        if key in words:
            out.append(_ring(name, box))
    return out[:MAX_RINGS]


def _texts(slide, figure_id: str, shown_lines: list[str] | None) -> list[str]:
    """The slide's lines: as the lecturer sees the slide in the editor (its checked spec, `shown_lines`), else the
    lines read from the file. The file's lines of a PDF are broken where its maths broke the text ("negative and sum
    to 1: A(m,n) =", "j escore(m,j) .", C1 slide 22) while the slide on screen is whole (29 November 2026)."""
    if shown_lines:
        return [line for line in shown_lines if line and line.strip()]
    return slide.source_texts(False, {figure_id} if figure_id else set())


def _parts(slide, figure_id: str, shown_lines: list[str] | None = None) -> list[dict]:
    """The slide's own lines as parts, in order: a line whose left side is a quantity is an equation (maths
    under its step); a line only a figure could show (labels, pieces of a formula) is left out."""
    from .illustrated_video import plain_equations, step_of

    parts = []
    for text in _texts(slide, figure_id, shown_lines):
        line = readable.clean(text)
        if not line or line == readable.clean(slide.title):
            continue
        equations = plain_equations(line)
        if equations:
            for equation in equations:
                step = step_of(line, equation)
                parts.append({"kind": "equation", "text": line, "equation": equation,
                              "mathml": board_math.mathml(equation) or "", **step})
        elif readable.speakable(line) or len(line.split()) >= 2:
            parts.append({"kind": "point", "text": line})
    return parts


ILLUSTRATIONS = ("nested", "process", "cycle", "hub", "pyramid", "timeline", "matrix", "list")
SYSTEM = """You rebuild ONE lecture slide as a new, simpler slide that explains it better, with an illustration drawn
by code. You never write slide text: every line of the slide stays exactly as it is. You only decide the
illustration, which line goes in which shape, the order shapes appear in, and a short label for each shape.

You see the slide before, this slide (its lines numbered), and the slide after, so the new slide fits the lecture.

Reply with one JSON object and nothing else:
{"illustration": "nested", "center": "", "shapes": [{"label": "AI", "lines": [4]}, {"label": "ML", "lines": [3]}]}

illustration, the one that shows how the slide's ideas relate:
- nested: types inside types (a field, its sub-field, its sub-sub-field), the widest first
- process: steps in order          - cycle: steps that repeat            - timeline: events in time order
- hub: parts, needs or kinds of one idea, with that idea in "center"   - pyramid: levels, the top level first
- matrix: exactly 4 related cases  - list: none of these fits
shapes: in the order they should appear. "lines" are the numbers of the slide lines that shape holds; every line
number is used exactly once. "label" is 1 to 4 words copied from its own lines (a name, a term).
center: for hub only, 1 to 6 words copied from the slide."""


def numbered_lines(slide, figure_id: str, shown_lines: list[str] | None = None) -> list[dict]:
    """The slide's own lines that the new slide must keep, numbered from 1 (title and figure labels left out)."""
    lines = []
    for text in _texts(slide, figure_id, shown_lines):
        line = readable.clean(text)
        if line and line != readable.clean(slide.title) and (readable.speakable(line) or len(line.split()) >= 2):
            lines.append({"n": len(lines) + 1, "text": line})
    return lines


def _context_of(deck, slide) -> str:
    """The slide before and the slide after, by title and first lines, for coherence."""
    numbers = [s.number for s in deck.slides]
    index = numbers.index(slide.number) if slide.number in numbers else -1
    rows = []
    for label, k in (("Slide before", index - 1), ("Slide after", index + 1)):
        if 0 <= k < len(deck.slides):
            other = deck.slides[k]
            first = " / ".join(readable.clean(t) for t in other.source_texts(False)[:4])
            rows.append(f"{label}: {other.title}. {first[:400]}")
    return "\n".join(rows)


def check_plan(reply: dict, lines: list[dict]) -> tuple[dict, list[str]]:
    """(the plan with every line placed exactly once, findings). A label not made of its own lines' words gets
    the first words of its line; a line the model left out becomes a shape of its own; a count the illustration
    can not draw falls back to a list."""
    from .smart import COUNTS

    findings: list[str] = []
    text = {line["n"]: line["text"] for line in lines}
    kind = reply.get("illustration") if reply.get("illustration") in ILLUSTRATIONS else "list"
    shapes, used = [], set()
    for shape in reply.get("shapes") or []:
        if not isinstance(shape, dict):
            continue
        # Each line once: not one used by an earlier shape, and not twice in this one ("lines": [2, 2]).
        own = list(dict.fromkeys(int(n) for n in shape.get("lines") or []
                                 if str(n).isdigit() and int(n) in text and int(n) not in used))
        if not own:
            continue
        used.update(own)
        words = " ".join(text[n] for n in own)
        label = " ".join(str(shape.get("label") or "").split())[:40]
        if not label or not all(w.lower() in words.lower() for w in re.findall(r"[\w]+", label)):
            if label:
                findings.append(f"label {label!r} is not words of its lines")
            head = re.match(r"\s*([^:]{1,30}):", text[own[0]])
            label = head.group(1).strip() if head else " ".join(text[own[0]].split()[:3])
        shapes.append({"label": label, "lines": own})
    for line in lines:                                   # 100% of the slide: a left-out line is added by code
        if line["n"] not in used:
            findings.append(f"line {line['n']} was left out")
            head = re.match(r"\s*([^:]{1,30}):", line["text"])
            shapes.append({"label": head.group(1).strip() if head else " ".join(line["text"].split()[:3]),
                           "lines": [line["n"]]})
    low, high = COUNTS.get(kind, (1, 99)) if kind != "nested" else (2, 5)
    if kind != "list" and not low <= len(shapes) <= high:
        findings.append(f"{kind} can not draw {len(shapes)} shapes")
        kind = "list"
    center = " ".join(str(reply.get("center") or "").split())[:60] if kind == "hub" else ""
    if kind == "hub" and (not center or not all(w.lower() in " ".join(text.values()).lower() for w in re.findall(r"\w+", center))):
        kind = "list" if not center else kind
        center = center if kind == "hub" else ""
    return {"illustration": kind, "center": center, "shapes": shapes}, findings


def plan(deck, slide, ask=None, shown_lines: list[str] | None = None) -> dict:
    """The explanation of one slide. With `ask(system, user, context)` the model reads the slide with the slides
    before and after it and plans an illustration (checked by code: every line kept once, labels from the lines);
    without it, or when its reply can not be used, the slide's parts build one by one beside its figure."""
    figure = next((f for f in slide.figures if not (f.slot or f.logo or f.cover or f.scan)), None)
    figure_id = figure.id if figure else ""
    labels = label_positions(deck, slide, figure)
    parts = _parts(slide, figure_id, shown_lines)
    for k, part in enumerate(parts):
        part["at"] = round(FIRST_AT + k * STEP_AT, 2)
        part["rings"] = _rings(part.get("equation") or part["text"], labels)
    seconds = round(FIRST_AT + max(0, len(parts) - 1) * STEP_AT + 1.5, 2)
    out = {"figure": figure_id, "parts": parts, "seconds": seconds, "builds": len(parts), "illustration": "list",
           "shapes": [], "findings": [], "input_tokens": 0, "output_tokens": 0}
    lines = numbered_lines(slide, figure_id, shown_lines)
    if ask is None or not lines or any(p["kind"] == "equation" for p in parts):
        return out                                       # a derivation keeps its board of maths
    user = (f"{_context_of(deck, slide)}\n\nThis slide: {slide.title}\n"
            + "\n".join(f"{line['n']}. {line['text']}" for line in lines)
            + (f"\nIt has a figure ({figure_id})." if figure_id else ""))
    try:
        result = ask(SYSTEM, user, {"mode": "explain_plan", "lines": lines})
        from . import replies

        reply, _ = replies.read_object(result.text)
        out["input_tokens"], out["output_tokens"] = result.input_tokens, result.output_tokens
    except Exception as error:  # noqa: BLE001 - no plan: the parts build beside the figure
        out["findings"] = [f"the plan could not be made ({str(error)[:120]})"]
        return out
    checked, findings = check_plan(reply if isinstance(reply, dict) else {}, lines)
    out["findings"] = findings
    if checked["illustration"] == "list":
        return out
    text = {line["n"]: line["text"] for line in lines}
    shapes = []
    for k, shape in enumerate(checked["shapes"]):
        body = " ".join(text[n] for n in shape["lines"])
        head = re.match(rf"\s*{re.escape(shape['label'])}\s*:\s*(.+)", body)
        shapes.append({"label": shape["label"], "text": body, "rest": head.group(1) if head else body,
                       "at": round(FIRST_AT + k * STEP_AT, 2)})
    out.update(illustration=checked["illustration"], center=checked["center"], shapes=shapes,
               times=[s["at"] for s in shapes],
               seconds=round(FIRST_AT + max(0, len(shapes) - 1) * STEP_AT + 1.5, 2), builds=len(shapes))
    return out


def items_of(explanation: dict) -> list[str]:
    """The slide text the explained layout shows, for its spec (the text checks read the page itself)."""
    if explanation.get("shapes"):
        return [shape["text"] for shape in explanation["shapes"]]
    return [part["text"] for part in explanation.get("parts") or []]
