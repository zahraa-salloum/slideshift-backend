"""How a chapter's video is made for its subject: biology shows the slides' own pictures (Razan, 2 December 2026).

For a biology or medicine deck the lecturer asked, more than once, for the video to "take the images" of the
slides and only explain or illustrate a little. The illustrated explainer did the opposite: a visual planner
drew a new illustration for every beat, a visual director on a larger model planned the scenes, a scene critic
scored them and planned the weak ones again, and AI images filled the gaps. On run 19c8f80c05de (one slide, an
EEG timeline) those calls were about 70% of the chapter's cost, and the drawn scenes still scored 2 to 3 of 5.

So for biology code changes the chapter's video settings (whatever the wizard sent) to:
* no drawing planner, no visual director, storyboard or critic, no AI images and no online lookups;
* a section with no picture of its own is drawn as one model SVG scene checked by code and a second model
  (video_svg). Without it a text slide fell back to an icon found by its words, a code window for "Neural
  Interfaces", a compass for "selective permeability", and the judges gave 44 of 48 BMEN 610 beats 1 of 5
  (Razan, 3 December 2026). A plain diagram of the slide is redrawn from its own picture; a complex
  illustration (shading, a photograph, a detailed textbook drawing) is kept as it is (video_svg.complex_picture);
* at most two explanations in the model's own words for the chapter;
* each slide whose diagram is drawn with shapes that could not be cut out (figures.not_cut_out) shows the slide
  itself, its rendered picture, as the book figure of its sections, on every beat that narrates it.
The chapter records what was changed, so the lecturer can see why its pictures are the slides.
"""
from __future__ import annotations

import base64
import re
import struct
from pathlib import Path

from .figures import LOOSE_SHAPES_WARN
from .schemas import Figure, SlideIR

BIOLOGY = frozenset({"medicine_biology", "biology_medicine"})

# The video settings a biology chapter is made with. Each one removes model calls or paid pictures.
BIOLOGY_KNOBS = {
    "video_illustrations": False,     # the per-beat drawing planner (visual_scene): the largest cost
    "video_director": False,          # the director on its own larger model; the storyboard and critic need it
    "video_storyboard": False,
    "video_critic": False,
    "video_ai_images": False,
    "video_online_art": False,
    "video_visuals": "few",
    "video_max_explanations": 2,
    "video_svg_scenes": True,         # text slides drawn as one checked SVG scene a section, under a cent each
}

SLIDE_PICTURE_NOTE = "the slide itself, because its diagram is drawn with shapes that could not be cut out"


def is_biology(profile: dict | None) -> bool:
    return bool(profile) and (profile or {}).get("subject") in BIOLOGY


def chapter_knobs(knobs: dict, profile: dict | None) -> tuple[dict, list[str]]:
    """The knobs a chapter's video is made with, and the labels of the settings biology changed."""
    if not is_biology(profile):
        return knobs, []
    changed = [key for key, value in BIOLOGY_KNOBS.items() if knobs.get(key) != value]
    return {**knobs, **BIOLOGY_KNOBS}, changed


def _png_size(path: Path) -> tuple[int, int] | None:
    head = path.read_bytes()[:24]
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    width, height = struct.unpack(">II", head[16:24])
    return (width, height) if width and height else None


def _usable(figure: Figure) -> bool:
    return not (figure.logo or figure.cover or figure.slot or figure.scan)


def needs_slide_picture(slide: SlideIR) -> bool:
    """A slide whose diagram could not be cut out (the rule of figures.not_cut_out) and that has no picture of
    its own to show: its rendered picture is the only faithful picture of the diagram."""
    return ((slide.loose_shapes or 0) >= LOOSE_SHAPES_WARN
            and not any(element.kind == "table" for element in slide.elements)
            and not any(_usable(figure) for figure in slide.figures))


def slide_pictures(slides: list[SlideIR], deck_dir: Path, sources: dict[str, dict]
                   ) -> tuple[list[SlideIR], dict[str, dict], dict[int, str]]:
    """The chapter's slides and figure sources with a slide picture added to each slide that needs one, and
    {slide number: its figure id}. The slides and sources given are not changed."""
    added: dict[int, str] = {}
    out_slides: list[SlideIR] = []
    out_sources = dict(sources)
    for slide in slides:
        path = deck_dir / slide.image if slide.image else None
        size = _png_size(path) if path and path.is_file() and needs_slide_picture(slide) else None
        if not size:
            out_slides.append(slide)
            continue
        taken = {figure.id for figure in slide.figures} | set(sources)
        index = 1
        while f"s{slide.number}f{index}" in taken:
            index += 1
        figure_id = f"s{slide.number}f{index}"
        figure = Figure(id=figure_id, file=slide.image, width=size[0], height=size[1], vision_name=slide.title,
                        vision_caption=f"Slide {slide.number}")
        out_slides.append(slide.model_copy(update={"figures": [*slide.figures, figure]}))
        # The alt text is the slide title, as for every figure (figures.sources): no new words.
        out_sources[figure_id] = {"src": "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii"),
                                  "alt": slide.title, "width": size[0], "height": size[1], "slide_picture": True,
                                  "parts": _pdf_parts(deck_dir, slide, size)}
        layers = _pdf_layers(deck_dir, slide)
        if layers and len(layers["parts"]) == len(out_sources[figure_id]["parts"]):
            # Simple enough to redraw: the stage shows the redrawn diagram, built up beat by beat.
            out_sources[figure_id]["layers"] = layers
            out_sources[figure_id]["src"] = redraw_svg(layers, set(range(len(layers["parts"]))))
        added[slide.number] = figure_id
    return out_slides, out_sources, added


# ------------------------------------------------------------------ the slide tour
# A slide shown as its own picture is walked through part by part (Razan, 2 December 2026: "if I was a student it
# would be so bad"): the slide sat small and still while the voice read its labels, and nothing showed which part
# was meant. Code finds each label on the PDF page and the coloured shape around it; the script is asked for one
# beat per part, in reading order, naming it; the stage boxes the part each beat names. No model call is added.
ROW = 12.0               # points: labels this close in height are on one row of the reading order
JOIN_GAP = 16.0          # points: two phrases on one line this close are one label ("... the SOP" "true prediction")
MAX_SHAPE = 0.2          # a coloured shape larger than this share of the page is a background, not a part


def _clean(text: str) -> str:
    return " ".join(text.split())


def _parts_points(page) -> list[dict]:
    """The labelled parts of a page in reading order, in page points: {"label", "text", "rect", "label_rect",
    "spans"}. A label and the bracketed note under it are one part; "rect" grows to the filled shape around it."""
    width, height = page.rect.width, page.rect.height
    lines = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            # One PDF line may hold a heading and a label beside it ("(b) Evaluating an alarm" "Alarm raised",
            # seizure deck): a change of font or size, or a gap, starts a new phrase.
            groups: list[list[dict]] = []
            for span in line["spans"]:
                if not span["text"].strip():
                    continue
                last = groups[-1][-1] if groups else None
                if (last and last["font"] == span["font"] and abs(last["size"] - span["size"]) < 0.5
                        and span["bbox"][0] - last["bbox"][2] < 0.6 * span["size"]):
                    groups[-1].append(span)
                else:
                    groups.append([span])
            for spans in groups:
                text = spans[0]["text"]
                for before, span in zip(spans, spans[1:]):
                    gap = span["bbox"][0] - before["bbox"][2] > 0.15 * span["size"]
                    text += (" " if gap else "") + span["text"]
                text = _clean(text)
                rect = [min(s["bbox"][0] for s in spans), min(s["bbox"][1] for s in spans),
                        max(s["bbox"][2] for s in spans), max(s["bbox"][3] for s in spans)]
                if text:
                    lines.append({"text": text, "rect": rect, "spans": spans})
    # Phrases on one line, close together, are one label.
    lines.sort(key=lambda item: (round(item["rect"][1]), item["rect"][0]))
    joined: list[dict] = []
    for item in lines:
        last = joined[-1] if joined else None
        if (last and abs(last["rect"][1] - item["rect"][1]) < 3 and 0 <= item["rect"][0] - last["rect"][2] < JOIN_GAP):
            last["text"] += " " + item["text"]
            last["rect"] = [last["rect"][0], min(last["rect"][1], item["rect"][1]), item["rect"][2],
                            max(last["rect"][3], item["rect"][3])]
            last["spans"] += item["spans"]
        else:
            joined.append({"text": item["text"], "rect": list(item["rect"]), "spans": list(item["spans"])})
    # A bracketed note right under a label belongs to it: "Interictal" over "(far from any seizure)".
    parts: list[dict] = []
    for item in joined:
        x0, y0, x1, y1 = item["rect"]
        owner = next((part for part in parts if item["text"].startswith("(") and 0 <= y0 - part["rect"][1] < 16
                      and min(x1, part["rect"][2]) > max(x0, part["rect"][0])), None)
        if owner:
            owner["text"] += " " + item["text"]
            owner["rect"] = [min(owner["rect"][0], x0), owner["rect"][1], max(owner["rect"][2], x1),
                             max(owner["rect"][3], y1)]
            owner["spans"] += item["spans"]
        else:
            parts.append({"label": item["text"], "text": item["text"], "rect": [x0, y0, x1, y1],
                          "spans": list(item["spans"])})
    for part in parts:
        part["label_rect"] = list(part["rect"])
    try:
        shapes = [list(drawing["rect"]) for drawing in page.get_drawings()
                  if drawing.get("fill") is not None and drawing.get("rect") is not None]
    except Exception:  # noqa: BLE001 - a page whose drawings can not be read keeps its label boxes
        shapes = []
    for part in parts:
        x0, y0, x1, y1 = part["rect"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        around = [r for r in shapes if r[0] <= cx <= r[2] and r[1] <= cy <= r[3]
                  and (r[2] - r[0]) * (r[3] - r[1]) < MAX_SHAPE * width * height]
        if around:
            r = min(around, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
            part["rect"] = [min(x0, r[0]), min(y0, r[1]), max(x1, r[2]), max(y1, r[3])]
    parts.sort(key=lambda part: (round(part["rect"][1] / ROW), part["rect"][0]))
    return parts


def _shares(rect: list[float], width: float, height: float) -> list[float]:
    return [round(rect[0] / width, 4), round(rect[1] / height, 4),
            round((rect[2] - rect[0]) / width, 4), round((rect[3] - rect[1]) / height, 4)]


def page_parts(page) -> list[dict]:
    """The labelled parts of a slide page in reading order: {"label", "text", "box": [x, y, w, h] as shares of the
    page}."""
    width, height = page.rect.width, page.rect.height
    return [{"label": part["label"], "text": part["text"], "box": _shares(part["rect"], width, height)}
            for part in _parts_points(page)]


# A diagram is redrawn by code (Razan, 2 December 2026: "better to redraw it, except if it was so hard or complex
# like biology"): a page of a few lines, rectangles and labels is drawn again from the PDF's own shapes, exact, and
# built up part by part as the voice explains it. A page with a photo, or mostly curves (an anatomy drawing), or
# too many shapes is too complex to redraw well: it is shown as the slide's picture with the explained part boxed.
MAX_REDRAW_ITEMS = 120
MAX_CURVE_SHARE = 0.25
GHOST = 0.13              # how a part not explained yet is shown: faint, so the student sees where the tour goes
MAX_TOUR_EXPLAINS = 6      # explanations a diagram tour may add: one per part, at most this many
NEAR = 30.0               # points: a line or arrow this close to a label belongs to that label's part


def _rgb(color) -> str:
    if color is None:
        return "none"
    if isinstance(color, int):
        return f"#{color:06x}"
    return "#" + "".join(f"{max(0, min(255, round(c * 255))):02x}" for c in color[:3])


def _path(items, closed: bool = False) -> str:
    """An SVG path of a PDF drawing. Pieces that join (one ends where the next starts) are one outline, so a filled
    arrow head drawn as line pieces is filled, not a set of lines with no area."""
    out = []
    at = None
    for item in items:
        op = item[0]
        if op in ("l", "c"):
            start = item[1]
            if at is None or abs(at.x - start.x) > 0.01 or abs(at.y - start.y) > 0.01:
                out.append(f"M{start.x:.2f} {start.y:.2f}")
            if op == "l":
                out.append(f"L{item[2].x:.2f} {item[2].y:.2f}")
                at = item[2]
            else:
                b, c, d = item[2:5]
                out.append(f"C{b.x:.2f} {b.y:.2f} {c.x:.2f} {c.y:.2f} {d.x:.2f} {d.y:.2f}")
                at = d
            continue
        at = None
        if op == "re":
            r = item[1]
            out.append(f"M{r.x0:.2f} {r.y0:.2f}H{r.x1:.2f}V{r.y1:.2f}H{r.x0:.2f}Z")
        elif op == "qu":
            q = item[1]
            out.append(f"M{q.ul.x:.2f} {q.ul.y:.2f}L{q.ur.x:.2f} {q.ur.y:.2f}L{q.lr.x:.2f} {q.lr.y:.2f}"
                       f"L{q.ll.x:.2f} {q.ll.y:.2f}Z")
    if closed and out and not out[-1].endswith("Z"):
        out.append("Z")
    return "".join(out)


def _distance(rect: list[float], other: list[float]) -> float:
    dx = max(other[0] - rect[2], rect[0] - other[2], 0.0)
    dy = max(other[1] - rect[3], rect[1] - other[3], 0.0)
    return (dx * dx + dy * dy) ** 0.5


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def page_layers(page) -> dict | None:
    """The page as vector layers for a redraw: {"size", "base", "parts": [svg elements per part]}, or None when
    the page is too complex to redraw (a picture on it, mostly curves, or many shapes)."""
    try:
        if page.get_images() or page.rotation:
            return None
        drawings = page.get_drawings()
    except Exception:  # noqa: BLE001 - a page that can not be read is not redrawn
        return None
    ops = [item[0] for drawing in drawings for item in drawing["items"]]
    if not ops or len(drawings) > MAX_REDRAW_ITEMS or sum(op == "c" for op in ops) > MAX_CURVE_SHARE * len(ops):
        return None
    parts = _parts_points(page)
    if not parts:
        return None
    base: list[str] = []
    layers: list[list[str]] = [[] for _ in parts]
    for drawing in drawings:
        d = _path(drawing["items"], closed=bool(drawing.get("closePath")) or drawing.get("fill") is not None)
        if not d:
            continue
        fill, stroke = drawing.get("fill"), drawing.get("color")
        element = (f'<path d="{d}" fill="{_rgb(fill)}" fill-opacity="{drawing.get("fill_opacity") or 1:.2f}" '
                   f'stroke="{_rgb(stroke)}" stroke-width="{drawing.get("width") or 1:.2f}" '
                   f'stroke-opacity="{drawing.get("stroke_opacity") or 1:.2f}"/>')
        rect = list(drawing["rect"])
        owner = None
        inside: list[int] = []
        if fill is not None:
            # A filled shape is the part whose label is inside it; a shape around several labels is the background.
            inside = [i for i, part in enumerate(parts)
                      if rect[0] <= (part["label_rect"][0] + part["label_rect"][2]) / 2 <= rect[2]
                      and rect[1] <= (part["label_rect"][1] + part["label_rect"][3]) / 2 <= rect[3]]
            owner = inside[0] if len(inside) == 1 else None
        if owner is None and not inside:
            # A line, an arrow or a small mark goes with the label it is next to ("Seizure onset", "time").
            near = min(range(len(parts)), key=lambda i: _distance(rect, parts[i]["label_rect"]))
            owner = near if _distance(rect, parts[near]["label_rect"]) <= NEAR else None
        (layers[owner] if owner is not None else base).append(element)
    for index, part in enumerate(parts):
        for span in part["spans"]:
            x, y = span["origin"]
            weight = "700" if span.get("flags", 0) & 16 or "bold" in span.get("font", "").casefold() else "400"
            family = ("DejaVu Serif, Georgia, serif" if "serif" in span.get("font", "").casefold()
                      and "sans" not in span.get("font", "").casefold() else "DejaVu Sans, Segoe UI, Arial, sans-serif")
            # Each piece of text keeps its width on the slide, whatever font the viewer has: nothing shifts.
            wide = max(1.0, span["bbox"][2] - span["bbox"][0])
            layers[index].append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{span["size"]:.2f}" '
                                 f'font-family="{family}" font-weight="{weight}" textLength="{wide:.2f}" '
                                 f'lengthAdjust="spacingAndGlyphs" fill="{_rgb(span.get("color", 0))}">'
                                 f'{_escape(span["text"])}</text>')
    return {"size": [page.rect.width, page.rect.height], "base": base, "parts": layers}


def redraw_svg(layers: dict, shown: set[int]) -> str:
    """The redrawn diagram as one SVG data URI: the parts in `shown` drawn in full, the others faint."""
    width, height = layers["size"]
    body = "".join(layers["base"])
    for index, layer in enumerate(layers["parts"]):
        opacity = "1" if index in shown else str(GHOST)
        body += f'<g opacity="{opacity}">{"".join(layer)}</g>'
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.2f} {height:.2f}" '
           f'width="{width * 2:.0f}" height="{height * 2:.0f}">{body}</svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def _pdf_parts(deck_dir: Path, slide: SlideIR, size: tuple[int, int]) -> list[dict]:
    """The parts of the slide's page, when the slide picture is that whole page (same shape)."""
    from . import diagrams
    try:
        import pymupdf
        pdf = diagrams.source_pdf(deck_dir)
        if not pdf.is_file():
            return []
        with pymupdf.open(pdf) as document:
            if not 1 <= slide.number <= len(document):
                return []
            page = document[slide.number - 1]
            if page.rotation or abs(page.rect.width / page.rect.height - size[0] / size[1]) > 0.02 * size[0] / size[1]:
                return []
            return page_parts(page)
    except Exception:  # noqa: BLE001 - no parts: the slide is shown whole, as before
        return []


def _pdf_layers(deck_dir: Path, slide: SlideIR) -> dict | None:
    """The slide's page as vector layers for a redraw, or None (complex, or no PDF)."""
    from . import diagrams
    try:
        import pymupdf
        pdf = diagrams.source_pdf(deck_dir)
        if not pdf.is_file():
            return None
        with pymupdf.open(pdf) as document:
            if not 1 <= slide.number <= len(document):
                return None
            return page_layers(document[slide.number - 1])
    except Exception:  # noqa: BLE001 - not redrawn: the slide picture is shown instead
        return None


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.casefold())


def mentions(said: str, label: str) -> bool:
    """Whether the voice names this part: a short label as whole words, a long one by most of its words."""
    words, heard = _words(label), _words(said)
    if not words:
        return False
    if len(words) <= 3:
        return any(heard[i:i + len(words)] == words for i in range(len(heard) - len(words) + 1))
    content = [word for word in words if len(word) > 2]
    return bool(content) and sum(word in heard for word in content) >= 0.6 * len(content)


def tour_labels(sources: dict[str, dict]) -> list[str]:
    """The labels of every slide shown as its own picture, in reading order, for the script prompt."""
    return [part["label"] for source in sources.values() if source.get("slide_picture")
            for part in source.get("parts") or []]


def tour_spots(said_by_beat: list[str], parts: list[dict]) -> list[list[dict]]:
    """For each beat, the boxes of the parts it names: the new ones, then the ones named before (past, faint).
    A label printed twice (SPH in both panels) is matched in reading order: the first one not explained yet."""
    explained: list[int] = []
    out = []
    for said in said_by_beat:
        new = []
        for index, part in enumerate(parts):
            if index in explained or index in new or not mentions(said, part["label"]):
                continue
            # A copy printed earlier that was not explained before this beat goes first.
            twin = next((j for j, other in enumerate(parts) if j < index and other["label"] == part["label"]
                         and j not in explained), None)
            if twin is None:
                new.append(index)
        spots = [{"x": parts[i]["box"][0], "y": parts[i]["box"][1], "w": parts[i]["box"][2], "h": parts[i]["box"][3],
                  "past": True} for i in explained[-6:] if i not in new]
        spots += [{"x": parts[i]["box"][0], "y": parts[i]["box"][1], "w": parts[i]["box"][2], "h": parts[i]["box"][3],
                   "past": False} for i in new]
        explained += new
        out.append(spots)
    return out


def plain_heading(heading: str) -> str:
    """A tour heading without the slide reader's sub/superscript marks: a small label printed beside a panel title
    was read as its subscript ("(b) Evaluating an alarm_{Alarm raised}", seizure deck) and must not be shown."""
    return " ".join(re.sub(r"[_^]\{[^}]*\}", "", heading).split()) or heading


def tour_objectives(beats: list[dict], labels: list[str]) -> list[dict]:
    """Each tour beat's scene objective names the diagram part it introduces.

    A tour's beats all cite the slide's one claim, so the scene check took them for one objective said again and
    joined or dropped them (seizure deck, 2 December 2026: 7 parts, 5 beats, one beat left out). A beat that brings
    in a new part is a new step; a beat that names no new part keeps its objective, so a true repeat is still caught.
    """
    seen: set[str] = set()
    out = []
    for beat in beats:
        scene = beat.get("scene")
        said = f"{beat.get('say') or ''} {beat.get('explain') or ''}"
        new = [label for label in dict.fromkeys(labels) if label not in seen and mentions(said, label)]
        seen.update(new)
        if scene and new and not mentions(scene.get("objective") or "", new[0]):
            beat = {**beat, "scene": {**scene, "objective": f"{scene.get('objective') or 'Read the diagram'}: "
                                                            f"{', '.join(new)}"}}
        out.append(beat)
    return out


MAX_NEW_PARTS = 2         # parts one tour beat may bring in; four in one sentence lost the student


def tour_check(beats: list[dict], labels: list[str]) -> dict:
    """Whether the tour gives each diagram part room: a beat bringing in more than MAX_NEW_PARTS parts
    at once (seizure deck, beat 4: Excluded, SPH, Ictal and Seizure onset in one sentence), or a part
    never named, fails, so the repair is asked to give each part its own beat."""
    seen: set[str] = set()
    findings = []
    unique = list(dict.fromkeys(labels))
    for n, beat in enumerate(beats, 1):
        said = f"{beat.get('say') or ''} {beat.get('explain') or ''}"
        new = [label for label in unique if label not in seen and mentions(said, label)]
        seen.update(new)
        if len(new) > MAX_NEW_PARTS:
            # No "beat" key: drop_failing_beats would leave the crowded beat out, and its parts with it.
            findings.append({"kind": "tour_crowded",
                             "detail": f"Beat {n} brings in {len(new)} parts of the diagram at once "
                                       f"({', '.join(new)}): give each its own beat, saying what it is and "
                                       "why it matters."})
    if missing := [label for label in unique if label not in seen]:
        findings.append({"kind": "tour_missing",
                         "detail": "These parts of the diagram are never named: " + ", ".join(missing)
                                   + ". Name each in its own beat, in reading order."})
    return {"name": "tour_parts", "label": "Each diagram part explained", "status": "fail" if findings else "pass",
            "summary": f"{len(findings)} problem(s) with the diagram walk-through" if findings else
                       f"All {len(unique)} parts named, at most {MAX_NEW_PARTS} new parts a beat",
            "findings": findings}


TOUR_PROMPT = """

This chapter's slide is a diagram, shown on screen. The screen boxes each part of it when the voice names that
part. Walk the student through the diagram part by part, in this reading order:
{labels}
Every part in the list must be named in some beat: give each part its own beat (two small neighbouring parts may
share one), and do not stop before the last part. Each beat's scene objective names the part it explains. In each
beat, say the part's name exactly as the slide prints it, so the screen can box it, then what it means and why it
matters for the slide's point, like a teacher pointing at the board. Never just read the labels aloud. Do not open
with a welcome; start with the diagram. When a part needs something the slide does not print, for example what an
abbreviation such as SPH or SOP stands for or how two parts relate in time, put it in that beat's explain field,
which the lecturer approves; use explain in up to {explains} beats, one for each part that needs it."""


def attach(spec: dict, added: dict[int, str]) -> dict:
    """The plan with each slide picture listed on the narrated sections made from its slide."""
    if not added:
        return spec
    sections = []
    for section in spec.get("sections") or []:
        ids = [added[n] for n in section.get("source_slides") or [] if n in added]
        if ids and section.get("component") != "quiz":
            section = {**section, "figures": list(dict.fromkeys([*(section.get("figures") or []), *ids]))}
        sections.append(section)
    return {**spec, "sections": sections}


def check(changed: list[str], added: dict[int, str]) -> dict:
    """The chapter's note that it was made the biology way: pass, it is how the lecturer asked for it."""
    parts = ["Biology deck: the video shows the slides' own pictures and draws little"]
    if added:
        parts.append(f"slide(s) {', '.join(map(str, sorted(added)))} show {SLIDE_PICTURE_NOTE}")
    if changed:
        parts.append("switched off or limited: " + ", ".join(changed))
    return {"name": "subject_video", "label": "Biology video", "status": "pass", "summary": "; ".join(parts) + ".",
            "findings": []}
