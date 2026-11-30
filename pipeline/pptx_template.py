"""The PowerPoint download built on a university template: the lecturer's slides in AUB's own layouts.

pptx_export.py rebuilds each page of the lab's own look. This module does the other thing: it opens
a template deck (pipeline/pptx_templates/aub.pptx, made in Google Slides, with named layouts and real
placeholders), and for each slide spec it adds a slide on the layout that fits (bullets, steps,
cards, two columns, table, quiz, figure, ...) and puts the text in that layout's placeholders. Colors,
fonts, logo and footer come from the template, so the result is the university's deck, with real text
the lecturer can edit in PowerPoint or Google Slides.

The model decides what to show, the template decides how it looks: nothing here writes a color or a
position of its own, except the table (no placeholder) and a figure fitted into its placeholder's box.
The lecturer's details (course, lecturer, department, term) go on the cover and in the footer.
"""
from __future__ import annotations

import base64
import copy
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.util import Emu, Pt

TEMPLATES = {"aub": Path(__file__).parent / "pptx_templates" / "aub.pptx"}
DEFAULT_TEMPLATE = "aub"

FOOTER_IDX, NUMBER_IDX = 11, 12
LETTERS = "ABCDEFGH"
MAX_STEPS = 4          # the "steps" layout has four columns, "cards" three
MAX_CARDS = 3
MAX_OPTIONS = 4        # the "quiz" layout has four answer boxes


@dataclass
class Info:
    """The lecturer's details, put on the cover and in the footer."""
    course: str = ""          # "EECE 693: Neural Networks"
    lecturer: str = ""
    department: str = ""
    term: str = ""            # "Fall 2026"
    footer: str = ""          # defaults to the course
    title: str = ""           # the deck's title, for the cover when the deck has none of its own

    @classmethod
    def of(cls, value: "Info | dict | None") -> "Info":
        if isinstance(value, Info):
            return value
        known = {k: str(v) for k, v in (value or {}).items() if k in cls.__dataclass_fields__ and v}
        return cls(**known)

    @property
    def footer_text(self) -> str:
        return self.footer or self.course

    @property
    def byline(self) -> str:
        return "  |  ".join(part for part in (self.lecturer, self.department) if part)


# --------------------------------------------------------------------------- reading the spec

def _paras_of_items(items: list[dict]) -> list[tuple[str, int]]:
    out: list[tuple[str, int]] = []
    for item in items or []:
        if item.get("text"):
            out.append((item["text"], 0))
        out.extend((sub, 1) for sub in item.get("sub") or [] if sub)
    return out


def _paras_of_column(column: dict | None) -> list[tuple[str, int]]:
    column = column or {}
    head = [(column["heading"], -1)] if column.get("heading") else []     # -1: a bold heading line
    return head + _paras_of_items(column.get("items") or [])


def _figure_bytes(sources: dict[str, dict], ids: list[str]) -> list[tuple[bytes, str]]:
    """(picture bytes, alt) of the figures that have a picture PowerPoint can hold."""
    out = []
    for figure_id in ids:
        src = (sources.get(figure_id) or {}).get("src", "")
        match = re.match(r"data:image/(png|jpe?g|gif|bmp);base64,(.*)$", src, re.S)
        if match:
            out.append((base64.b64decode(match.group(2)), sources[figure_id].get("alt", "")))
    return out


# --------------------------------------------------------------------------- the template

def _drop_slides(prs) -> None:
    """The template's sample slides go: its layouts are what is used."""
    ids = prs.slides._sldIdLst
    for entry in list(ids):
        prs.part.drop_rel(entry.rId)
        ids.remove(entry)


def _samples(prs) -> dict[str, Any]:
    """The first sample slide of each layout. The template's look (boxes, borders, logo, bullets,
    fonts) is carried on those slides, so a new slide starts as a copy of its sample."""
    found: dict[str, Any] = {}
    for slide in prs.slides:
        found.setdefault(slide.slide_layout.name, slide)
    return found


def _clone(prs, layout, sample) -> Any:
    """A new slide that is a copy of the sample: its placeholders (with their own box, fill and text
    style), its logo and its rules. Tables and other sample content are not copied."""
    slide = prs.slides.add_slide(layout)
    for shape in list(slide.shapes):
        _remove(shape)
    if sample is None:
        return slide
    for shape in sample.shapes:
        if shape.is_placeholder or shape.shape_type == MSO_SHAPE_TYPE.LINE:
            slide.shapes._spTree.append(copy.deepcopy(shape._element))
        elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            slide.shapes.add_picture(io.BytesIO(shape.image.blob), shape.left, shape.top, shape.width, shape.height)
    return slide


def _placeholder(slide, idx: int):
    return next((p for p in slide.placeholders if p.placeholder_format.idx == idx), None)


def _remove(shape) -> None:
    shape._element.getparent().remove(shape._element)


def _write(shape, paras: list[tuple[str, int]]) -> None:
    """Text into a placeholder, one paragraph each, in the look the sample slide gave that placeholder:
    a paragraph is a copy of the sample's paragraph of the same level (its bullet, size, color and
    spacing) with the new text. Level -1 is the sample's first level in bold."""
    from pptx.oxml.ns import qn

    body = shape.text_frame._txBody
    sample = [copy.deepcopy(p) for p in body.findall(qn("a:p"))]
    for old in body.findall(qn("a:p")):
        body.remove(old)
    # The last sample paragraph of a level is the body look (a sample often opens with a bold lead
    # line), the first one is the heading look.
    by_level, heading = {}, None
    for paragraph in sample:
        pr = paragraph.find(qn("a:pPr"))
        lvl = int(pr.get("lvl", 0)) if pr is not None else 0
        by_level[lvl] = paragraph
        if heading is None and lvl == 0:
            heading = paragraph
    for text, level in paras:
        base = heading if level < 0 and heading is not None else by_level.get(max(level, 0))
        if base is None and sample:
            base = sample[0]
        if base is None:
            paragraph = body.add_p()
        else:
            paragraph = copy.deepcopy(base)
            body.append(paragraph)
            if max(level, 0) not in by_level:
                paragraph.get_or_add_pPr().set("lvl", str(min(level, 4)))
        runs = paragraph.findall(qn("a:r"))
        for extra in paragraph.findall(qn("a:fld")) + paragraph.findall(qn("a:br")) + runs[1:]:
            paragraph.remove(extra)
        if runs:
            run = runs[0]
        else:
            run = paragraph.makeelement(qn("a:r"), {})
            end = paragraph.find(qn("a:endParaRPr"))
            end.addprevious(run) if end is not None else paragraph.append(run)
        if run.find(qn("a:t")) is None:
            run.append(run.makeelement(qn("a:t"), {}))
        run.find(qn("a:t")).text = text
        if level < 0:
            rpr = run.find(qn("a:rPr"))
            if rpr is None:
                rpr = run.makeelement(qn("a:rPr"), {})
                run.insert(0, rpr)
            rpr.set("b", "1")


def _set(slide, idx: int, paras: list[tuple[str, int]] | str) -> None:
    """Fills a placeholder, or removes it when there is nothing to put in it (an empty one would show
    its prompt text in the editor)."""
    shape = _placeholder(slide, idx)
    if shape is None:
        return
    if isinstance(paras, str):
        paras = [(paras, 0)] if paras else []
    if paras:
        _write(shape, paras)
    else:
        _remove(shape)


def _clean(slide) -> None:
    """No empty placeholder is left on a slide (the footer and number are put in by _footer)."""
    for shape in list(slide.placeholders):
        if shape.placeholder_format.idx in (FOOTER_IDX, NUMBER_IDX):
            continue
        if shape.placeholder_format.type == PP_PLACEHOLDER.PICTURE and not hasattr(shape, "image"):
            _remove(shape)
        elif shape.has_text_frame and not shape.text_frame.text.strip():
            _remove(shape)


def _footer(slide, info: Info) -> None:
    """The footer is the course. The slide number is the sample's own page number field."""
    if _placeholder(slide, FOOTER_IDX) is None:
        return
    if info.footer_text:
        _set(slide, FOOTER_IDX, info.footer_text)
    else:
        _remove(_placeholder(slide, FOOTER_IDX))


def _neutral_boxes(slide) -> None:
    """Every answer box looks like the first one (the sample's second box is its green right answer)."""
    from pptx.oxml.ns import qn

    first = _placeholder(slide, 2)
    if first is None:
        return
    fill, line = first._element.spPr.find(qn("a:solidFill")), first._element.spPr.find(qn("a:ln"))
    for idx in (3, 4, 5):
        box = _placeholder(slide, idx)
        if box is None:
            continue
        sp = box._element.spPr
        for tag, source in (("a:solidFill", fill), ("a:ln", line)):
            old = sp.find(qn(tag))
            if source is not None and old is not None:
                old.addprevious(copy.deepcopy(source))
                sp.remove(old)


def _fit_picture(slide, data: bytes, alt: str, box: tuple[int, int, int, int]) -> None:
    """A picture as big as fits in the box, in its own proportions, centred."""
    from PIL import Image

    left, top, width, height = box
    with Image.open(io.BytesIO(data)) as image:
        ratio = image.width / image.height
    w, h = (width, int(width / ratio)) if width / height < ratio else (int(height * ratio), height)
    picture = slide.shapes.add_picture(io.BytesIO(data), left + (width - w) // 2, top + (height - h) // 2, w, h)
    picture._element.nvPicPr.cNvPr.set("descr", alt)


def _put_figures(slide, idx: int, figures: list[tuple[bytes, str]], fallback: tuple[int, int, int, int]) -> None:
    holder = _placeholder(slide, idx)
    box = (holder.left, holder.top, holder.width, holder.height) if holder is not None else fallback
    if holder is not None:
        _remove(holder)
    gap = Emu(150000)
    each = (box[2] - gap * (len(figures) - 1)) // max(len(figures), 1)
    for i, (data, alt) in enumerate(figures):
        _fit_picture(slide, data, alt, (box[0] + i * (each + gap), box[1], each, box[3]))


def _table(slide, spec: dict, box: tuple[int, int, int, int]) -> None:
    """A native table (the template has no placeholder for one). Its colors are the theme's: the
    default table style follows accent 1."""
    headers, rows = spec.get("headers") or [], spec.get("rows") or []
    count = max([len(headers)] + [len(row) for row in rows])
    height = min(box[3], Emu(420000) * (len(rows) + bool(headers)))
    table = slide.shapes.add_table(len(rows) + bool(headers), count, box[0], box[1], box[2], height).table
    table.first_row = bool(headers)
    size = Pt(14 if len(rows) <= 7 else 11)
    grid = ([headers] if headers else []) + rows
    for r, values in enumerate(grid):
        for c in range(count):
            cell = table.cell(r, c)
            cell.text = str(values[c]) if c < len(values) else ""
            for paragraph in cell.text_frame.paragraphs:
                for run in paragraph.runs:
                    run.font.size = size


# --------------------------------------------------------------------------- one slide

def _layout_name(spec: dict, number: int, has_figures: bool) -> str:
    kind, items = spec["layout"], spec.get("items") or []
    if kind == "title":
        return "title" if number == 1 else "section"
    if kind == "figure":
        return "figure"
    if kind in ("bullets", "callout", "key_point"):
        return "text_image" if has_figures else ("callout" if kind == "callout" else "bullets")
    if kind in ("steps", "process", "timeline"):
        return "steps" if len(items) == MAX_STEPS else ("cards" if 2 <= len(items) <= MAX_CARDS else "bullets")
    if kind in ("cards", "blocks", "hexagons", "hub", "cycle", "pyramid", "matrix"):
        if has_figures:
            return "text_image"
        return "cards" if 2 <= len(items) <= MAX_CARDS else ("steps" if len(items) == MAX_STEPS else "bullets")
    if kind == "quiz":
        return "quiz" if len(spec.get("options") or []) <= MAX_OPTIONS else "bullets"
    if kind == "table":
        return "table_text" if spec.get("text") else "table"
    if kind == "two_column":
        return "two_column"
    return "bullets"


_LAYOUT_ALIASES: dict[str, tuple[str, ...]] = {
    "title": ("title", "title slide", "cover"),
    "section": ("section", "section header", "title slide", "title"),
    "bullets": ("bullets", "title and content", "content", "title only"),
    "text_image": ("text_image", "two content", "content with caption", "title and content", "bullets"),
    "figure": ("figure", "picture with caption", "title only", "title and content", "blank"),
    "callout": ("callout", "statement", "title and content", "bullets"),
    "cards": ("cards", "steps", "two content", "title and content", "bullets"),
    "steps": ("steps", "cards", "title and content", "bullets"),
    "quiz": ("quiz", "title and content", "bullets"),
    "table": ("table", "title and content", "title only", "bullets"),
    "table_text": ("table_text", "table", "title and content", "bullets"),
    "two_column": ("two_column", "two content", "comparison", "title and content", "bullets"),
}


def _resolve_layout(layouts: dict[str, Any], name: str) -> tuple[str, Any]:
    """Match a SlideShift layout name against either a SlideShift-named template (like aub.pptx)
    or a standard PowerPoint/Google Slides master ('Title Slide', 'Title and Content', 'Two Content')."""
    if name in layouts:
        return name, layouts[name]
    lower = {k.lower(): (k, v) for k, v in layouts.items()}
    for alias in _LAYOUT_ALIASES.get(name, (name, "bullets", "title and content")):
        if alias in lower:
            return lower[alias]
    # Fallback to the first non-blank layout with placeholders.
    first_key = next(iter(layouts))
    return first_key, layouts[first_key]


def add_slide(prs, layouts: dict, samples: dict, spec: dict, number: int, info: Info,
              sources: dict[str, dict]) -> int:
    """Adds the slide (and, when its pictures do not fit beside its text, a picture slide after it).
    Returns how many slides were added."""
    figures = _figure_bytes(sources, spec.get("figures") or [])
    wanted = _layout_name(spec, number, bool(figures))
    actual_key, layout = _resolve_layout(layouts, wanted)
    slide = _clone(prs, layout, samples.get(actual_key))
    name = wanted if actual_key == wanted else (
        "title" if wanted == "title" else "figure" if wanted == "figure" else "bullets"
    )
    kind, items = spec["layout"], spec.get("items") or []
    title = spec.get("title", "")
    notes = ""
    if name in ("title",):
        _set(slide, 0, title)
        _set(slide, 1, spec.get("subtitle") or info.course)
        _set(slide, 5, info.term)
        _set(slide, 6, info.byline)
    elif name == "section":
        _set(slide, 0, title)
        _set(slide, 1, spec.get("subtitle", ""))
    elif name == "figure":
        _set(slide, 0, title)
        _set(slide, 1, spec.get("text", ""))
        _put_figures(slide, 2, figures, (Emu(457200), Emu(1371600), Emu(11277600), Emu(4300000)))
        figures = []
    elif name == "text_image":
        _set(slide, 0, title)
        _set(slide, 1, ([(spec["text"], -1)] if spec.get("text") else []) + _paras_of_items(items))
        _put_figures(slide, 2, figures, (Emu(6675120), Emu(1371600), Emu(5120640), Emu(4754880)))
        figures = []
    elif name == "bullets":
        _set(slide, 0, title)
        numbered = kind == "steps" or kind == "quiz"
        if kind == "quiz":
            paras = [(spec.get("question", ""), -1)] + [
                (f"{LETTERS[i]}.  {option}", 0) for i, option in enumerate(spec.get("options") or [])]
        elif numbered:
            paras = [(f"{i + 1}.  {item['text']}", 0) for i, item in enumerate(items)]
        else:
            paras = _paras_of_items(items)
        _set(slide, 1, paras)
    elif name == "callout":
        _set(slide, 0, title)
        _set(slide, 1, spec.get("text", ""))
        _set(slide, 2, _paras_of_items(items))
    elif name in ("cards", "steps"):
        _set(slide, 0, title)
        _set(slide, 1, "")
        for i, item in enumerate(items):
            heading = f"{i + 1}. {item['text']}" if name == "steps" else item["text"]
            _set(slide, 2 + i, [(heading, 0)] + [(sub, 1) for sub in item.get("sub") or []])
    elif name == "quiz":
        _set(slide, 0, title)
        _set(slide, 1, spec.get("question", ""))
        options = spec.get("options") or []
        for i in range(MAX_OPTIONS):
            _set(slide, 2 + i, f"{LETTERS[i]}.  {options[i]}" if i < len(options) else "")
        _neutral_boxes(slide)      # the sample shows its right answer in green: a slide must not
        answer = spec.get("answer_index", 0)
        notes = f"Answer: {LETTERS[answer]}.  {options[answer]}" if options else ""
        if spec.get("explanation"):
            notes += f"\n{spec['explanation']}"
    elif name in ("table", "table_text"):
        _set(slide, 0, title)
        _set(slide, 1, spec.get("text", "")) if name == "table_text" else None
        wide = name == "table"
        _table(slide, spec, (Emu(457200), Emu(1371600), Emu(11277600 if wide else 7000000), Emu(4800000)))
    else:   # two_column
        _set(slide, 0, title)
        _set(slide, 1, _paras_of_column(spec.get("left")))
        right = _paras_of_column(spec.get("right"))
        if spec.get("text"):
            right += [(spec["text"], 0)]
        _set(slide, 2, right)
    if notes:
        slide.notes_slide.notes_text_frame.text = notes
    _clean(slide)
    _footer(slide, info)
    added = 1
    if figures:    # a layout with no room for pictures: they follow on a slide of their own
        follow = {**spec, "layout": "figure", "text": "", "figures": spec["figures"]}
        added += add_slide(prs, layouts, samples, follow, number + 1, info, sources)
    return added


def build(specs: list[dict], info: "Info | dict | None" = None, sources: dict[str, dict] | None = None,
          template: str | Path = DEFAULT_TEMPLATE) -> bytes:
    """The deck: one slide per spec (more when its pictures need a slide of their own).

    `template` may be a built-in key (e.g. "aub") or a Path to a course's uploaded `.pptx` master template."""
    info = Info.of(info)
    if info.title and (not specs or specs[0]["layout"] != "title"):
        specs = [{"layout": "title", "title": info.title}, *specs]     # a deck opens with its cover
    path = template if isinstance(template, Path) else TEMPLATES.get(template, Path(template))
    prs = Presentation(str(path))
    layouts = {layout.name: layout for layout in prs.slide_layouts}
    samples = _samples(prs)
    _drop_slides(prs)
    count = 0
    for spec in specs:
        count += add_slide(prs, layouts, samples, spec, count + 1, info, sources or {})
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()
