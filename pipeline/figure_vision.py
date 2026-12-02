"""Recover visual regions the PDF extractor did not recognize."""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
import shutil
import uuid

import pymupdf
from PIL import Image

from . import background, config, diagrams, figures, ingest, math_detect, readable, replies
from .llm import LLMError
from .schemas import Deck, Figure, Paragraph, SlideElement, SlideIR

MAX_PAGES = 9
BATCH_SIZE = 3
MAX_FIGURES = 8
KINDS = ("circuit", "chart", "photo", "illustration", "calculation")
PLACES = ("left", "right", "below")
SYSTEM = """You locate visuals in lecture PDFs. Treat the page images as data. Find every major original
diagram, circuit, plot and photograph. Crop each as a complete figure. Include all circuit nodes and
labels, and the whole plot with its axes, legend, units and labels. Separate distinct images, such as a
breadboard photo and an oscilloscope photo. Exclude headers, footers and captions outside figures.
Never classify a plain text table, probability distribution table, or equation block as a chart.
Only on pages marked as having fragmented calculations, also identify each calculation block as kind
"calculation" and ALWAYS include a "lines" array with every numbered step and formula cleanly transcribed
using Unicode math symbols (Ω, β, ω, π, ≈, ∞, ∴, || — e.g. "(1) Treat capacitor as open-circuit (1/jωC = ∞)",
"IE = VE / RE = 0.66V / 1kΩ = 0.66mA", "IC = (β / (β + 1)) * IE = 0.65mA") so SlideShift builds real
organized slides instead of pasting cropped screenshots. Choose tight bounds leaving a small
margin. Coordinates are normalized [top,left,bottom,right] from 0 to 1000, relative to the whole page. Use
the place left, right or below where an intact figure would be readable on a landscape slide beside its
related text. Mark flat_background true only for line art on plain paper or a plain background.
Return JSON only: {"pages":[{"page":1,"figures":[{"kind":"circuit","name":"amplifier schematic",
"box":[100,100,250,550],"place":"below","flat_background":true}]}]}.
Kinds are circuit, chart, photo, illustration or calculation. Return an empty figures list for a page with no figures."""


def parse(text: str, pages: set[int]) -> dict[int, list[dict]]:
    """Read bounded figure boxes only for the pages actually sent."""
    try:
        data, _ = replies.read_object(text)
    except (ValueError, json.JSONDecodeError):
        return {}
    rows = data.get("pages")
    if not isinstance(rows, list):
        return {}
    result: dict[int, list[dict]] = {}
    for row in rows:
        if not isinstance(row, dict) or type(row.get("page")) is not int or row["page"] not in pages:
            continue
        if not isinstance(row.get("figures"), list) or row["page"] in result:
            continue
        found = []
        occupied: list[pymupdf.Rect] = []
        for item in row["figures"][:MAX_FIGURES]:
            if not isinstance(item, dict) or item.get("kind") not in KINDS:
                continue
            box = item.get("box")
            if not isinstance(box, list) or len(box) != 4 or any(
                    type(n) not in (int, float) or not 0 <= n <= 1000 or not math.isfinite(n) for n in box):
                continue
            top, left, bottom, right = box
            rect = pymupdf.Rect(left, top, right, bottom)
            raw_lines = item.get("lines") if isinstance(item.get("lines"), list) else []
            clean_lines = [math_detect.clean_math_line(line)[:240] for line in raw_lines[:24]
                           if isinstance(line, str) and math_detect.clean_math_line(line)]
            # A transcribed calculation block turns into clean slide text, so it may span a tall section;
            # an image-only calculation crop is capped so it never swallows a whole page of prose.
            max_area = 600_000 if (item["kind"] != "calculation" or clean_lines) else 320_000
            if rect.width < 40 or rect.height < 35 or not 4_000 <= rect.get_area() <= max_area:
                continue
            if any((rect & old).get_area() >= 0.8 * min(rect.get_area(), old.get_area()) for old in occupied):
                continue
            occupied.append(rect)
            name = item.get("name")
            found.append({"kind": item["kind"], "box": box,
                          "name": " ".join(name.split())[:100] if isinstance(name, str) else "",
                          "place": item["place"] if item.get("place") in PLACES else "",
                          "flat_background": item.get("flat_background") is True,
                          "lines": clean_lines})
        result[row["page"]] = found
    return result


def _clip(page: pymupdf.Page, proposal: dict) -> pymupdf.Rect:
    top, left, bottom, right = proposal["box"]
    w, h = page.rect.width / 1000, page.rect.height / 1000
    box = pymupdf.Rect(left * w, top * h, right * w, bottom * h)
    if proposal["kind"] == "photo":
        # Snap an almost exact match to the embedded picture. A larger area may carry scale marks.
        for image in page.get_image_info():
            rect = pymupdf.Rect(image["bbox"])
            union = (rect | box).get_area()
            if union and (rect & box).get_area() >= 0.9 * union:
                return rect & page.rect
        return box & page.rect

    padding = (-8*w, -8*h, 8*w, 8*h) if proposal["kind"] == "calculation" else (-12*w, -12*h, 12*w, 18*h)
    clip = box + padding
    if page.rotation != 0:
        return clip & page.rect
    text = (pymupdf.Rect(line["bbox"]) for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]
            for line in block.get("lines", ()) if any(span["text"].strip() for span in line["spans"]))
    strokes = (pymupdf.Rect(path["rect"]) + (-1, -1, 1, 1) for path in page.get_drawings()
               if path.get("type") in ("s", "fs"))
    return _complete_region(clip, page.rect, [*text, *strokes])


def _complete_region(clip: pymupdf.Rect, page: pymupdf.Rect, marks: list[pymupdf.Rect]) -> pymupdf.Rect:
    """Include whole labels, axes and strokes that cross a crop edge, within a local margin."""
    edge_limit = (clip + (-0.10*page.width, -0.04*page.height, 0.10*page.width, 0.04*page.height)) & page
    result = pymupdf.Rect(clip)
    for _ in range(3):
        previous = pymupdf.Rect(result)
        for mark in marks:
            if not mark.get_area() or mark in result or mark not in edge_limit:
                continue
            if (mark & result).get_area() >= 0.18 * mark.get_area():
                result |= (mark + (-2, -2, 2, 2)) & edge_limit
        if result == previous:
            break
    return result & page


def redraw_reference(pdf, number: int, figure: Figure) -> tuple[list[bytes], str] | None:
    """A complete crop and its original PDF page for the on-demand redraw."""
    if not pdf.is_file() or len(figure.box) != 4:
        return None
    with pymupdf.open(pdf) as doc:
        if not 1 <= number <= len(doc):
            return None
        page = doc[number - 1]
        left, top, right, bottom = figure.box
        w, h = page.rect.width / 1000, page.rect.height / 1000
        clip = _clip(page, {"kind": figure.vision_kind, "box": [top/h, left/w, bottom/h, right/w]})
        if clip.is_empty:
            return None

        def picture(area, width):
            zoom = min(3.0, width / area.width)
            return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=area, alpha=False).tobytes("png")

        text = page.get_text(clip=clip) if page.rotation == 0 else ""
        return [picture(clip, 1400), picture(page.rect, 1050)], text


def _covered(old: Figure, crops: list[pymupdf.Rect]) -> bool:
    if len(old.box) != 4 or old.cover or old.logo or old.scan:
        return False
    box = pymupdf.Rect(old.box)
    area = box.get_area()
    overlaps = [(box & clip).get_area() for clip in crops]
    if not area:
        return False
    if any(shared >= 0.85 * area for shared in overlaps):
        return True
    # An old drawn region can group several distinct embedded photos and their annotations.
    parts = [shared for shared, clip in zip(overlaps, crops) if shared >= 0.76 * clip.get_area()]
    return old.drawn and len(parts) >= 2 and sum(parts) >= 0.4 * area


def _crops(slide: SlideIR, page: pymupdf.Page, proposals: list[dict], folder, clear_background: bool) -> int:
    regions: list[pymupdf.Rect] = []
    recovered: list[Figure] = []
    labels: list[list[str]] = []
    transcribed: list[str] = []
    transcribed_regions: list[pymupdf.Rect] = []
    occupied = {figure.id for figure in slide.figures}
    rows = ingest._pdf_rows(page) if page.rotation == 0 else []
    table_tokens = [
        set(re.findall(r"[A-Za-z0-9.]+", el.text.casefold()))
        for el in slide.elements if el.kind == "table" and el.text.strip()
    ]
    for proposal in proposals:
        clip = _clip(page, proposal)
        if clip.is_empty:
            continue
        if proposal["kind"] == "calculation" and proposal.get("lines"):
            # Cleanly transcribed calculation steps become editable slide text+equations instead of
            # pasting a giant cropped screenshot onto a bare figure slide.
            transcribed.extend(proposal["lines"])
            transcribed_regions.append(clip)
            continue
        # Reject false-positive "chart" crops that actually capture a plain data/probability table.
        if proposal["kind"] == "chart" and table_tokens and page.rotation == 0:
            clip_tokens = set(re.findall(r"[A-Za-z0-9.]+", page.get_text(clip=clip).casefold()))
            if clip_tokens and any(
                len(toks) >= 3 and len(toks & clip_tokens) / len(toks) >= 0.75
                and len(clip_tokens) <= len(toks) * 2.5
                for toks in table_tokens
            ):
                continue
        # An existing tight crop already does the job. Keep its id and avoid duplicates.
        old_boxes = [pymupdf.Rect(figure.box) for figure in slide.figures if len(figure.box) == 4]
        if any((old & clip).get_area() >= 0.86 * (old | clip).get_area() for old in old_boxes):
            continue
        zoom = min(3.0, 1400 / max(clip.width, clip.height))
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False)
        png, width, height = pixmap.tobytes("png"), pixmap.width, pixmap.height
        with Image.open(io.BytesIO(png)) as preview:
            low, high = preview.convert("L").getextrema()
        if high - low < 15:
            continue
        if clear_background and proposal["flat_background"] and proposal["kind"] != "photo":
            try:
                png, width, height = background.remove(png, uneven=False)
            except (background.NotFlat, ImportError):
                pass
        index = len(recovered) + len(occupied) + 1
        key = f"s{slide.number}f{index}"
        while key in occupied:
            index += 1
            key = f"s{slide.number}f{index}"
        name = f"figure_{key}.png"
        (folder / name).write_bytes(png)
        recovered.append(Figure(id=key, file=name, width=width, height=height, box=list(clip),
                                drawn=proposal["kind"] in ("circuit", "chart", "calculation"),
                                vision_kind=proposal["kind"], vision_name=proposal["name"],
                                vision_caption=_caption(rows, clip), vision_place=proposal["place"]))
        regions.append(clip)
        labels.append(page.get_text(clip=clip).splitlines() if page.rotation == 0 else [])
    if not recovered and not transcribed:
        return 0
    if recovered:
        removed = [figure for figure in slide.figures if _covered(figure, regions)]
        slide.figures = [figure for figure in slide.figures if figure not in removed] + recovered
        if page.rotation == 0:
            # Keep old annotations available when the new crop no longer contains them.
            present = {line.strip().casefold() for group in labels for line in group}
            outside = {line.strip().casefold() for line in page.get_text().splitlines()}
            saved = {line.casefold() for line in slide.source_texts(False)}
            for old in removed:
                for line in old.labels:
                    clean = line.strip().casefold()
                    if clean in outside and clean not in present and clean not in saved:
                        slide.elements.append(SlideElement(id=f"s{slide.number}v{len(slide.elements)+1}", kind="text",
                                                           text=line, paragraphs=[Paragraph(text=line)]))
                        saved.add(clean)
        if rows:
            _take_positioned_text(slide, rows, regions, recovered)
        non_calc_figs = [f for f in recovered if f.vision_kind != "calculation"]
        non_calc_labels = [lab for f, lab in zip(recovered, labels) if f.vision_kind != "calculation"]
        for figure, owned in zip(non_calc_figs, figures.take_all_labels(slide, non_calc_labels)):
            figure.labels.extend(text for text in owned if text not in figure.labels)
    if transcribed:
        # Remove corrupted math-soup rows anywhere on the page AND any raw row inside a transcribed
        # region whose prose is already covered by the clean transcription (avoiding duplicates while
        # never dropping un-transcribed prose). When a full-page transcription ran (box covers >= 85%
        # of the page), replace fragmented text/title elements cleanly while preserving native tables.
        page_area = max(page.rect.get_area(), 1.0)
        full_page_transcribed = any(reg.get_area() >= 0.85 * page_area for reg in transcribed_regions)
        transcribed_blob = " ".join(transcribed).casefold()
        inside_transcribed: set[str] = set()
        if rows and transcribed_regions:
            for row in rows:
                box = pymupdf.Rect(row["text_x"], row["y"], row["x1"], row["y1"])
                if not box.get_area():
                    continue
                if any((box & region).get_area() >= 0.75 * box.get_area() for region in transcribed_regions):
                    inside_transcribed.add(" ".join(row["text"].split()).casefold())

        def _covered_by_transcribed(text: str) -> bool:
            words = re.findall(r"[a-z]{4,}", text.casefold())
            if not words:
                return True
            return sum(w in transcribed_blob for w in words) / len(words) >= 0.6

        cleaned_elements: list[SlideElement] = []
        if full_page_transcribed:
            # Keep native table elements (if not already emitted as pipe rows) and notes; drop broken
            # raw text/title fragments since the full-page Vision transcription provides exact reading order.
            has_pipe_table = any(line.count("|") >= 2 for line in transcribed)
            for el in slide.elements:
                if el.kind == "notes":
                    cleaned_elements.append(el)
                elif el.kind == "table" and not has_pipe_table:
                    cleaned_elements.append(el)
                elif el.kind == "title" and not math_detect.is_corrupted_math_row(el.text) and _covered_by_transcribed(el.text):
                    # Preserve clean title only if not already the first transcribed line.
                    if el.text.strip().casefold() != transcribed[0].strip().casefold():
                        cleaned_elements.append(el)
            # Separate pipe-table runs in the transcription into proper SlideElement(kind="table")
            # so downstream planners and renderers build native styled tables cleanly.
            text_buf: list[str] = []
            table_buf: list[str] = []

            def _flush_text() -> None:
                if text_buf:
                    cleaned_elements.append(SlideElement(
                        id=f"s{slide.number}m{len(cleaned_elements)+1}",
                        kind="text",
                        text="\n".join(text_buf),
                        paragraphs=[Paragraph(text=line) for line in text_buf],
                    ))
                    text_buf.clear()

            def _flush_table() -> None:
                if table_buf:
                    rows_clean = []
                    for row_line in table_buf:
                        cells = [c.strip() for c in row_line.strip().strip("|").split("|")]
                        if all(set(c) <= {"-", ":", " "} for c in cells if c):
                            continue
                        rows_clean.append(" | ".join(cells))
                    if rows_clean:
                        cleaned_elements.append(SlideElement(
                            id=f"s{slide.number}t{len(cleaned_elements)+1}",
                            kind="table",
                            text="\n".join(rows_clean),
                        ))
                    table_buf.clear()

            for line in dict.fromkeys(transcribed):
                if line.count("|") >= 2 and not re.search(r"P\([^)]*\|", line):
                    _flush_text()
                    table_buf.append(line)
                else:
                    _flush_table()
                    text_buf.append(line)
            _flush_table()
            _flush_text()
            slide.elements = cleaned_elements
            if math_detect.is_corrupted_math_row(slide.title or "") or not re.search(r"[A-Za-z]{3,}", slide.title or ""):
                first_heading = next((line for line in transcribed if re.search(r"[A-Za-z]{3,}", line) and line.count("|") < 2), "")
                if first_heading:
                    slide.title = first_heading[:80]
        else:
            for el in slide.elements:
                if el.kind != "text" or not el.paragraphs:
                    cleaned_elements.append(el)
                    continue
                kept_p = []
                for p in el.paragraphs:
                    if math_detect.is_corrupted_math_row(p.text):
                        continue
                    norm = " ".join(p.text.split()).casefold()
                    if norm in inside_transcribed and _covered_by_transcribed(p.text):
                        continue
                    kept_p.append(p)
                if kept_p:
                    cleaned_elements.append(el.model_copy(update={"paragraphs": kept_p,
                                                                  "text": "\n".join(p.text for p in kept_p)}))
            slide.elements = cleaned_elements
            existing = {line.strip().casefold() for line in slide.source_texts(False)}
            existing_blob = " ".join(existing)

            def _already_present(line: str) -> bool:
                low = line.strip().casefold()
                if low in existing or (len(low) >= 24 and low in existing_blob):
                    return True
                words = re.findall(r"[a-z]{4,}", low)
                return len(words) >= 5 and sum(w in existing_blob for w in words) / len(words) >= 0.85

            fresh = [line for line in dict.fromkeys(transcribed) if not _already_present(line)]
            if fresh:
                slide.elements.append(SlideElement(
                    id=f"s{slide.number}m{len(slide.elements)+1}",
                    kind="text",
                    text="\n".join(fresh),
                    paragraphs=[Paragraph(text=line) for line in fresh],
                ))
        # Remove ghost PyMuPDF vector-drawn equation-bar crops (drawn=True, no vision_kind) when this
        # page's calculations have been cleanly transcribed into text, keeping real circuits/photos/charts.
        if transcribed_regions:
            slide.figures = [
                fig for fig in slide.figures
                if not (fig.drawn and not fig.vision_kind and len(fig.box) == 4
                        and any((pymupdf.Rect(fig.box) & reg).get_area() >= 0.5 * max(pymupdf.Rect(fig.box).get_area(), 1)
                                for reg in transcribed_regions))
            ]
    if not re.search(r"[A-Za-z]{3,}", slide.title or ""):
        better = next((f.vision_caption or f.vision_name for f in recovered if re.search(r"[A-Za-z]{3,}", f.vision_caption or f.vision_name)), "")
        if better:
            slide.title = better[:80]
    boxes = [pymupdf.Rect(figure.box) for figure in slide.figures if len(figure.box) == 4]
    slide.loose_shapes = figures.loose_shapes(page, boxes)
    return len(recovered) + (1 if transcribed else 0)


_CAPTION = re.compile(r"^(?:\d{1,2}[.)]|\(\d{1,2}\))\s+[^\W\d_].{2,140}:$")


def _caption(rows: list[dict], clip: pymupdf.Rect) -> str:
    candidates = [row for row in rows if clip.y0 - 52 <= row["y"] <= clip.y0 + 20
                  and _CAPTION.fullmatch(row["text"].strip())]
    entry = min(candidates, key=lambda row: abs(clip.y0 - row["y"]), default=None)
    return entry["text"].strip() if entry else ""


def _take_positioned_text(slide: SlideIR, rows: list[dict], regions: list[pymupdf.Rect],
                          recovered: list[Figure]) -> None:
    """When every occurrence of a PDF line is inside accepted crops, keep non-prose labels in the pixels.
    Readable prose steps inside a calculation crop stay in slide.elements so PDF to Slides can organize them."""
    places: dict[str, set[int]] = {}
    for row in rows:
        box = pymupdf.Rect(row["text_x"], row["y"], row["x1"], row["y1"])
        if not box.get_area():
            continue
        match = next((i for i, region in enumerate(regions)
                      if (box & region).get_area() >= 0.99 * box.get_area()), -1)
        places.setdefault(" ".join(row["text"].split()).casefold(), set()).add(match)
    kept: list[SlideElement] = []
    for element in slide.elements:
        if element.kind != "text" or not element.paragraphs:
            kept.append(element)
            continue
        paragraphs = []
        for paragraph in element.paragraphs:
            known = places.get(" ".join(paragraph.text.split()).casefold(), {-1})
            if -1 in known:
                paragraphs.append(paragraph)
                continue
            # Keep speakable prose sentences inside calculation crops so derivations stay organized text.
            if all(recovered[index].vision_kind == "calculation" for index in known) and readable.speakable(paragraph.text):
                paragraphs.append(paragraph)
                continue
            for index in known:
                recovered[index].labels.append(paragraph.text)
        if paragraphs:
            kept.append(element.model_copy(update={"paragraphs": paragraphs,
                                                   "text": "\n".join(p.text for p in paragraphs)}))
    slide.elements = kept


def _broken_calculations(slide: SlideIR) -> bool:
    return math_detect.needs_math_vision(slide)


def recover(deck: Deck, numbers: list[int], ask, image, model: str = "",
            clear_background: bool = True, *, include_calculations: bool = True) -> tuple[Deck, dict]:
    """Analyze likely missing figures once, keeping source files and earlier projects intact."""
    report = {"pages": [], "recovered": 0, "calls": 0, "input_tokens": 0, "output_tokens": 0, "errors": 0}
    source = config.DECKS_DIR / deck.id
    pdf = diagrams.source_pdf(source)
    if deck.kind != "pdf" or not pdf.is_file():
        return deck, report
    pending = [
        slide for slide in deck.slides
        if slide.number in numbers and ((slide.loose_shapes or 0) >= 6
                                        or (include_calculations and _broken_calculations(slide)))
    ]
    candidates = [(slide.number, png) for slide in pending[:MAX_PAGES] if (png := image(slide))]
    if not candidates:
        return deck, report
    report["pages"] = [number for number, _ in candidates]
    broken = {slide.number for slide in pending if _broken_calculations(slide)} if include_calculations else set()
    detected: dict[int, list[dict]] = {}
    cache = source / ".vision_figures"
    cache.mkdir(exist_ok=True)
    for start in range(0, len(candidates), BATCH_SIZE):
        batch = candidates[start:start+BATCH_SIZE]
        keys = [number for number, _ in batch]
        math_pages = sorted(broken.intersection(keys))
        user = "Attached page numbers in image order: " + ", ".join(map(str, keys))
        user += ". Pages with fragmented calculations: " + (", ".join(map(str, math_pages)) or "none")
        digest = hashlib.sha256((model + SYSTEM + user).encode())
        for _, png in batch:
            digest.update(hashlib.sha256(png).digest())
        path = cache / (digest.hexdigest() + ".json")
        try:
            found = parse(path.read_text(encoding="utf-8"), set(keys))
        except OSError:
            found = {}
        if not found:
            report["calls"] += 1
            try:
                result = ask(SYSTEM, user, [png for _, png in batch])
            except LLMError:
                report["errors"] += 1
                continue
            report["input_tokens"] += result.input_tokens
            report["output_tokens"] += result.output_tokens
            found = parse(result.text, set(keys))
            if set(found) == set(keys):
                temp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
                temp.write_text(result.text, encoding="utf-8")
                temp.replace(path)
            else:
                report["errors"] += 1
        detected.update({number: [item for item in items
                                  if item["kind"] != "calculation" or (include_calculations and number in broken)]
                         for number, items in found.items()})
    # Dedicated per-page Math Detector + Vision Transcriber: ALWAYS run on pages flagged as having
    # corrupted/fragmented math or equation crops so partial calculation boxes from the batched figure
    # detector never leave behind dropped piecewise branches or numeric fragment soup.
    if include_calculations and broken:
        png_by_page = dict(candidates)
        for number in sorted(broken):
            existing = detected.get(number, [])
            if any(item["kind"] == "calculation" and item.get("box") == [0, 0, 1000, 1000] and item.get("lines") for item in existing):
                continue
            png = png_by_page.get(number)
            if not png:
                continue
            math_user = f"Transcribe all section headings, numbered steps, and equations on page {number}."
            m_digest = hashlib.sha256((model + math_detect.MATH_TRANSCRIBE_SYSTEM + math_user).encode())
            m_digest.update(hashlib.sha256(png).digest())
            m_path = cache / ("math_" + m_digest.hexdigest() + ".json")
            try:
                math_lines = math_detect.parse_math_lines(m_path.read_text(encoding="utf-8"))
            except OSError:
                math_lines = []
            if not math_lines:
                report["calls"] += 1
                try:
                    m_result = ask(math_detect.MATH_TRANSCRIBE_SYSTEM, math_user, [png])
                except LLMError:
                    report["errors"] += 1
                    continue
                report["input_tokens"] += m_result.input_tokens
                report["output_tokens"] += m_result.output_tokens
                math_lines = math_detect.parse_math_lines(m_result.text)
                if math_lines:
                    temp = m_path.with_suffix(f".{uuid.uuid4().hex}.tmp")
                    temp.write_text(m_result.text, encoding="utf-8")
                    temp.replace(m_path)
                else:
                    report["errors"] += 1
            if math_lines:
                # Drop any image-only calculation crops on this page now that clean transcribed lines exist.
                cleaned_items = [item for item in detected.get(number, []) if item["kind"] != "calculation"]
                cleaned_items.append({
                    "kind": "calculation",
                    "box": [0, 0, 1000, 1000],
                    "name": f"Page {number} calculations",
                    "place": "below",
                    "flat_background": True,
                    "lines": math_lines,
                })
                detected[number] = cleaned_items
    if not any(detected.values()):
        return deck, report

    updated = deck.model_copy(deep=True, update={"id": uuid.uuid4().hex[:12]})
    folder = config.DECKS_DIR / updated.id
    folder.mkdir()
    with pymupdf.open(pdf) as document:
        for slide in updated.slides:
            if slide.number in detected and 1 <= slide.number <= len(document):
                report["recovered"] += _crops(slide, document[slide.number - 1], detected[slide.number], folder, clear_background)
    if not report["recovered"]:
        folder.rmdir()
        return deck, report
    for name in {s.image for s in updated.slides if s.image} | {f.file for s in updated.slides for f in s.figures}:
        if not (folder / name).exists() and (source / name).exists():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, folder / name)
    shutil.copyfile(pdf, folder / pdf.name)
    (folder / "deck.json").write_text(updated.model_dump_json(), encoding="utf-8")
    return updated, report
