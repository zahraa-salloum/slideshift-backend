"""Read a PDF or PPTX deck into SlideIR objects plus one image per slide.

This step is fully deterministic. No model is involved.
"""
from __future__ import annotations

import os
import re
import unicodedata
import shutil
import subprocess
import time
import zipfile
from collections import Counter
from itertools import combinations
from pathlib import Path

import pymupdf

from . import config, figures, ocr
from .schemas import Deck, Figure, Paragraph, SlideElement, SlideIR, Theme

RENDER_WIDTH = 1600
_SOFFICE_PATHS = [
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
]

# Opens the file read only in PowerPoint and saves a PDF copy (format 32).
# PowerPoint is only closed if it had nothing else open, so a deck the user
# is working on is never touched.
_POWERPOINT_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
$before = $app.Presentations.Count
$deck = $app.Presentations.Open($env:SLIDESHIFT_IN, $true, $false, $false)
$deck.SaveAs($env:SLIDESHIFT_OUT, 32)
$deck.Close()
if ($before -eq 0 -and $app.Presentations.Count -eq 0) { $app.Quit() }
"""


# Row 258 (EENG447 Lecture 2, slide 10): PowerPoint could not save the deck as a PDF because of one
# EMF picture (an old equation), while each slide still exported as a picture. On a copy of the deck,
# every picture of the slides listed in SLIDESHIFT_SLIDES is put back as a PNG of itself, same place
# and size, and the copy is saved as a PDF. The uploaded file is never changed.
_POWERPOINT_RETRY = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
$before = $app.Presentations.Count
$deck = $app.Presentations.Open($env:SLIDESHIFT_IN, $false, $false, $false)
foreach ($number in $env:SLIDESHIFT_SLIDES.Split(',')) {
  $slide = $deck.Slides.Item([int]$number)
  foreach ($picture in @($slide.Shapes | Where-Object { $_.Type -eq 13 })) {
    $left = $picture.Left; $top = $picture.Top; $width = $picture.Width; $height = $picture.Height
    $picture.Copy()
    Start-Sleep -Milliseconds 200
    $png = $slide.Shapes.PasteSpecial(6)
    $png.LockAspectRatio = 0
    $png.Left = $left; $png.Top = $top; $png.Width = $width; $png.Height = $height
    while ($png.ZOrderPosition -gt $picture.ZOrderPosition + 1) { $png.ZOrder(3) }
    $picture.Delete()
  }
}
$deck.SaveAs($env:SLIDESHIFT_OUT, 32)
$deck.Saved = $true
$deck.Close()
if ($before -eq 0 -and $app.Presentations.Count -eq 0) { $app.Quit() }
"""


def vector_picture_slides(path: Path) -> list[int]:
    """The slides, in show order, that use an EMF or WMF picture (row 258)."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            order = re.findall(r'<p:sldId [^>]*r:id="([^"]+)"', archive.read("ppt/presentation.xml").decode("utf-8", "ignore"))
            rels = archive.read("ppt/_rels/presentation.xml.rels").decode("utf-8", "ignore")
            targets = {rid: target for rid, target in re.findall(r'Id="([^"]+)"[^>]*Target="([^"]+)"', rels)}
            found = []
            for number, rid in enumerate(order, start=1):
                slide = "ppt/" + targets.get(rid, "").lstrip("/").removeprefix("ppt/")
                rel = slide.replace("slides/", "slides/_rels/") + ".rels"
                if rel in names and re.search(r'Target="[^"]+\.(emf|wmf)"', archive.read(rel).decode("utf-8", "ignore"), re.I):
                    found.append(number)
            return found
    except (zipfile.BadZipFile, KeyError, OSError):
        return []


def _powerpoint_reason(stderr: str) -> str:
    """PowerPoint's own words, without PowerShell's line and position noise."""
    first = (stderr or "").strip().splitlines()[0] if (stderr or "").strip() else ""
    words = re.sub(r"^[\w.]+\s*:\s*", "", first).strip()
    return words[:160] or "it gave no reason"


def _clean(text: str) -> str:
    return re.sub(r"[ \t]+", " ", text).strip()


# Superscripts and subscripts. Read as plain text, "K = 10³" became "K = 103" and "2x10⁸ m/sec"
# became "2x108": a different number, and the checks passed because the source read the same way
# (CENG415 ch1 slides 20 and 36, row 178). A raised or lowered piece is written with Unicode
# superscript or subscript characters when every character of it has one. The text checks compare
# words after NFKC, which turns them back into plain characters, so either way of writing matches.
_SUPER = str.maketrans("0123456789+-=()ni", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ")
# Subscripts only for digits and signs (H₂O, x₁): only some letters have a subscript form, so
# "d" + "trans" and "d" + "proc" would come out unlike each other. Lowered letters stay plain.
_SUB = str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")


def raised(text: str, up: bool) -> str:
    """`text` as superscript (`up`) or subscript characters, or unchanged when one has none."""
    table = _SUPER if up else _SUB
    letters = text.strip()
    if letters and all(ord(char) in table for char in letters):
        return text.translate(table)
    return text


# Symbol fonts. PowerPoint keeps a Wingdings or Symbol character as a private use character (U+F0xx)
# or as a plain letter that only that font draws as a symbol. Shown in any other font it is a box:
# "Node receives complete packet before forwarding □ next slide" on CENG415 ch1 slide 21 was a
# Wingdings arrow, and the model left the line out in four runs (row 185). The common ones become
# their Unicode characters; a private use character with no match is left out.
_WINGDINGS = {0x6C: "●", 0x6E: "■", 0x71: "❑", 0x76: "❖", 0x9F: "•", 0xA7: "▪", 0xA8: "◻", 0xD8: "➢",
              0xDF: "←", 0xE0: "→", 0xE1: "↑", 0xE2: "↓", 0xE8: "➔", 0xF0: "⇨", 0xFB: "✗", 0xFC: "✓",
              0xFE: "☑"}
_SYMBOL = {0x22: "∀", 0x24: "∃", 0x44: "Δ", 0x46: "Φ", 0x47: "Γ", 0x4C: "Λ", 0x50: "Π", 0x51: "Θ", 0x53: "Σ",
           0x57: "Ω", 0x58: "Ξ", 0x59: "Ψ", 0x61: "α", 0x62: "β", 0x63: "χ", 0x64: "δ", 0x65: "ε", 0x66: "φ",
           0x67: "γ", 0x68: "η", 0x69: "ι", 0x6B: "κ", 0x6C: "λ", 0x6D: "μ", 0x6E: "ν", 0x70: "π", 0x71: "θ",
           0x72: "ρ", 0x73: "σ", 0x74: "τ", 0x75: "υ", 0x77: "ω", 0x78: "ξ", 0x79: "ψ", 0x7A: "ζ", 0xA3: "≤",
           0xA5: "∞", 0xAB: "↔", 0xAC: "←", 0xAD: "↑", 0xAE: "→", 0xAF: "↓", 0xB1: "±", 0xB3: "≥", 0xB4: "×",
           0xB6: "∂", 0xB7: "•", 0xB8: "÷", 0xB9: "≠", 0xBA: "≡", 0xBB: "≈", 0xC7: "∩", 0xC8: "∪", 0xCE: "∈",
           0xD6: "√", 0xD8: "¬", 0xD9: "∧", 0xDA: "∨", 0xDB: "⇔", 0xDC: "⇐", 0xDE: "⇒", 0xE5: "∑", 0xF2: "∫"}


def _symbol_table(font: str | None) -> dict | None:
    name = (font or "").lower()
    return _WINGDINGS if "wingdings" in name else _SYMBOL if name.startswith("symbol") else None


def symbol_text(text: str, font: str | None, symbol_font: str | None = None) -> str:
    """`text` with the characters of a Wingdings or Symbol font written as Unicode. `font` is the font
    of the text; `symbol_font` (PowerPoint's "sym") draws only its private use characters."""
    letters = _symbol_table(font)
    symbols = _symbol_table(symbol_font) or letters
    out = []
    for char in text:
        code = ord(char)
        private = 0xF000 <= code <= 0xF0FF
        table = symbols if private else letters
        if table is not None and (private or code < 0x100):
            fallback = "" if private or table is _WINGDINGS else char
            out.append(table.get(code & 0xFF, fallback) if not char.isspace() else char)
        elif private:
            # No font given: Wingdings is by far the most common source, then Symbol's signs.
            out.append(_WINGDINGS.get(code & 0xFF) or (_SYMBOL.get(code & 0xFF, "") if code & 0xFF >= 0xA0 else ""))
        else:
            out.append(char)
    return "".join(out)


# Row 259 (EENG447 Lecture 2): a text box with an equation is stored inside mc:AlternateContent, the
# real box in mc:Choice and a picture of it in mc:Fallback for old readers. python-pptx only walks the
# shapes right under the slide, so 8 of 12 slides lost their whole body text: three were made title
# slides, and on others the text the model read from the slide picture failed as added text.
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_A14_MATH = "{http://schemas.microsoft.com/office/drawing/2010/main}m"
_MATH = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


def unwrap_alternate(tree) -> int:
    """Puts each mc:AlternateContent's chosen content (mc:Choice, else mc:Fallback) in its place, so the
    shapes in it are read like any other. Returns how many were unwrapped."""
    count = 0
    for wrapper in list(tree.iter(_MC + "AlternateContent")):
        chosen = wrapper.find(_MC + "Choice")
        if chosen is None:
            chosen = wrapper.find(_MC + "Fallback")
        parent = wrapper.getparent()
        if parent is None:
            continue
        at = parent.index(wrapper)
        for offset, child in enumerate(list(chosen) if chosen is not None else []):
            parent.insert(at + offset, child)
        parent.remove(wrapper)
        count += 1
    return count


def _math_group(text: str) -> str:
    return text if len(text) <= 1 or re.fullmatch(r"[\w.,]+", text) else f"({text})"


def omml_text(node) -> str:
    """An Office equation as one line of text: λ/2 = c/(2f) = 3×10⁸/(2×5×10³) = 30 km. Letters in
    math italic (𝜆, 𝑘𝐻𝑧) become plain ones, so they match what the model reads off the slide."""
    tag = node.tag.replace(_MATH, "") if isinstance(node.tag, str) else ""

    def part(name: str) -> str:
        found = node.find(_MATH + name)
        return omml_text(found) if found is not None else ""

    if tag == "t":
        # Invisible math marks (function application, invisible times) are dropped.
        return re.sub("[⁡-⁤]", "", unicodedata.normalize("NFKC", node.text or ""))
    if tag.endswith("Pr"):
        return ""
    if tag == "f":
        return f"{_math_group(part('num'))}/{_math_group(part('den'))}"
    if tag in ("sSup", "sSub", "sSubSup"):
        text = part("e")
        for name, up in (("sub", False), ("sup", True)):
            if node.find(_MATH + name) is not None:
                inner = part(name)
                written = raised(inner, up)
                text += written if written != inner else ("^" if up else "_") + _math_group(inner)
        return text
    if tag == "rad":
        return f"√{_math_group(part('e'))}"
    if tag == "d":
        props = node.find(_MATH + "dPr")
        def char(name: str, default: str) -> str:
            found = props.find(_MATH + name) if props is not None else None
            return found.get(_MATH + "val", default) if found is not None else default
        inside = char("sepChr", ",").join(omml_text(e) for e in node.findall(_MATH + "e"))
        return f"{char('begChr', '(')}{inside}{char('endChr', ')')}"
    return "".join(omml_text(child) for child in node)


def _pptx_paragraph_text(paragraph) -> str:
    """A PowerPoint paragraph's text with its superscripts and subscripts kept. A run with a raised
    baseline ("30000") is a superscript, a lowered one ("-25000") a subscript."""
    from pptx.oxml.ns import qn

    parts = []
    changed = False
    for child in paragraph._p.iterchildren():
        if child.tag == qn("a:r"):
            text = child.text or ""
            properties = child.find(qn("a:rPr"))
            baseline = properties.get("baseline") if properties is not None else None
            # The "sym" font draws only the private use characters; letters use the "latin" font.
            latin = properties.find(qn("a:latin")) if properties is not None else None
            sym = properties.find(qn("a:sym")) if properties is not None else None
            written = symbol_text(text, latin.get("typeface") if latin is not None else None,
                                  sym.get("typeface") if sym is not None else None)
            changed = changed or written != text
            text = written
            if baseline and baseline.lstrip("-").isdigit() and int(baseline) != 0:
                written = raised(text, int(baseline) > 0)
                changed = changed or written != text
                text = written
            parts.append(text)
        elif child.tag == qn("a:br"):
            parts.append("\v")
        elif child.tag == qn("a:fld"):
            parts.append(child.findtext(qn("a:t")) or "")
        elif child.tag == _A14_MATH:       # an equation in the line (row 259)
            parts.append(omml_text(child))
            changed = True
    return "".join(parts) if changed else paragraph.text


# --------------------------------------------------------------------- PDF
# A PDF stores a slide as loose lines of text. The functions below rebuild the
# paragraphs: they drop the bullet marks, join wrapped lines and work out which
# bullets are sub-bullets from how far each one is indented.
_BULLET_CHARS = "•◦▪▫■□●○‣⁃∙·▸►➢➤❖✓✔–-*"
_BULLET_PREFIX = re.compile(r"^[" + re.escape(_BULLET_CHARS) + r"]\s+(?=\S)")
_SYMBOL_FONTS = ("wingdings", "webdings", "symbol", "dingbat")
# What hangs in front of a paragraph: the number of a numbered item ("1.", "2)", "a.") or an opening quote.
_HANGING = re.compile(r"^((\d{1,2}|[a-zA-Z])[.)]|[“‘\"«])$")


def _is_marker(span: dict, following: dict | None) -> bool:
    """True when a span holds nothing but a bullet mark."""
    text = span["text"].strip()
    if len(text) != 1:
        return False
    if text in _BULLET_CHARS or 0xE000 <= ord(text) <= 0xF8FF:
        return True
    font = span.get("font", "").lower()
    if any(name in font for name in _SYMBOL_FONTS):
        return True
    # PowerPoint draws its hollow second level bullet as the letter "o" in another font.
    return text == "o" and following is not None and following.get("font") != span.get("font")


RADICALS = ("√", "∛", "∜")


def _scripts(spans: list[dict]) -> list[str]:
    """For each span of one line: "sub", "sup" or "". A span set smaller and below the line's own baseline is a
    subscript, one above it (or flagged superscript by the PDF) a superscript. The PDF keeps "log_b(x)" and
    "b^y" as small spans on their own baselines, and joined flat they read "logb(x)" and "by = x"; in tables
    the subscripts even went to the end of the cell ("log (M · N) = log (M) + log (N) b b b"), and the video's
    maths, captions and voice were wrong on every frame (logarithms sheet, Razan, 29 November 2026)."""
    weight: dict[float, int] = {}
    for span in spans:
        if span.get("text", "").strip() and "origin" in span:
            key = round(span["origin"][1], 0)
            weight[key] = weight.get(key, 0) + len(span["text"].strip())
    if not weight:
        return [""] * len(spans)
    base = max(weight, key=weight.get)
    sizes = [span["size"] for span in spans if "origin" in span and round(span["origin"][1], 0) == base]
    size = max(sizes) if sizes else 0
    out = []
    for span in spans:
        if "origin" not in span or not span.get("text", "").strip() or not size:
            out.append("")
            continue
        drop, small = span["origin"][1] - base, span.get("size", size) < 0.97 * size
        if small and drop > 0.18 * size:
            out.append("sub")
        elif span.get("flags", 0) & 1 or (small and drop < -0.18 * size):
            out.append("sup")
        else:
            out.append("")
    return out


def _scripted(text: str, kind: str) -> str:
    """A subscript or superscript written so the maths and the voice can read it: log_b, log_{10}, 2³, b^y, 5^{-2}."""
    core = text.strip()
    if kind == "sup":
        up = raised(core, True)
        if up != core:
            return up
    mark = "_" if kind == "sub" else "^"
    return mark + (core if len(core) == 1 else "{" + core + "}")


def script_text(spans: list[dict], symbols=None) -> str:
    """The text of one line with its subscripts and superscripts kept in place (see _scripts)."""
    kinds = _scripts(spans)
    show = symbols or (lambda span: span["text"])
    return "".join(_scripted(show(span), kind) if kind else show(span) for span, kind in zip(spans, kinds))


def _pdf_rows(page: pymupdf.Page) -> list[dict]:
    """One entry per visual line of text, in the order the PDF stores them. A line that shows
    nothing on the rendered page (covered by a shape, as on the earlier steps of an animated
    slide) is left out, since it is not on the slide a reader sees."""
    lines: list[dict] = []
    seen = None
    for block in page.get_text("dict").get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = [span for span in line.get("spans", []) if span.get("text")]
            if not any(span["text"].strip() for span in spans):
                continue
            if seen is None:
                seen = figures.see(page)
            if figures.blank(seen, pymupdf.Rect(line["bbox"])):
                continue
            x0, y0, x1, y1 = line["bbox"]
            last = lines[-1] if lines else None
            text = "".join(span["text"] for span in spans).strip()
            # A root sign is drawn a few points above the number under it, so the PDF stores
            # "√" and "25 = 4 × 5" as two lines. Read apart, "√ab = √a × √b" became "√ ab = √"
            # and "a ×", and the video drew them as equations (powers deck, row R32).
            radical = (last and 0 <= x0 - last["x1"] <= 3 and y0 < last["y1"] and y1 > last["y0"]
                       and (last["text"].endswith(RADICALS) or text.startswith(RADICALS)))
            if last and (radical or abs(y0 - last["y0"]) < 2 and x0 >= last["x1"] - 1):
                # Justified text arrives as several pieces of the same line.
                gap = not radical or last["text"].endswith(("×", "+", "−", "-", "=", "÷"))
                last["spans"] += ([{"text": " "}] if gap else []) + spans
                last["x1"], last["y1"] = x1, max(last["y1"], y1)
                last["text"] += ("" if radical else " ") + text
            else:
                lines.append({"spans": spans, "y0": y0, "y1": y1, "x1": x1, "text": text})

    rows = []
    pending = None          # a bullet mark that PowerPoint stored as a line of its own
    for line in lines:
        spans = line["spans"]
        visible = [span for span in spans if span["text"].strip()]
        first = visible[0]
        following = visible[1] if len(visible) > 1 else None
        bullet = _is_marker(first, following)
        if bullet and following is None:
            # A mark alone, often a few points above its text. It marks the line just beside it.
            pending = (first, line["y0"])
            continue
        mark = None
        if (pending and first["bbox"][0] >= pending[0]["bbox"][2] - 1
                and abs(line["y0"] - pending[1]) <= 0.6 * pending[0]["size"]):
            mark = pending[0]
        pending = None
        start = following if bullet else first
        if not bullet and following and _HANGING.match(first["text"].strip()):
            start = following       # "1." or a quote, then the text: a wrapped line starts under the text
        body = spans[spans.index(first) + 1:] if bullet else spans
        # A span the PDF marks as superscript (flag 1) keeps it (row 178).
        # A small digit right before a root sign is its index: "2√25" is the square root, ²√25.
        index = {id(span) for span, after in zip(body, body[1:])
                 if after["text"].startswith(RADICALS) and span["text"].strip().isdigit()
                 and span.get("size", 0) < 0.75 * after.get("size", 0)}
        kinds = _scripts(body)
        text = _clean("".join(raised(symbol_text(span["text"], span.get("font")), True) if id(span) in index
                              else _scripted(symbol_text(span["text"], span.get("font")), kind) if kind
                              else symbol_text(span["text"], span.get("font")) for span, kind in zip(body, kinds)))
        if not bullet and _BULLET_PREFIX.match(text):
            bullet, text = True, _BULLET_PREFIX.sub("", text)
        if mark is not None:
            bullet = True
        word = start["text"].strip()
        first_word = (start["bbox"][2] - start["bbox"][0]) * len(word.split()[0]) / len(word)
        # Justified text can start its span with spaces, so the text begins a little to the right.
        lead = len(start["text"]) - len(start["text"].lstrip())
        text_x = start["bbox"][0] + (start["bbox"][2] - start["bbox"][0]) * lead / len(start["text"])
        rows.append({
            "text": text, "bullet": bullet, "x": (mark or first)["bbox"][0], "text_x": text_x,
            "size": max(span["size"] for span in visible), "y": line["y0"], "x1": line["x1"], "y1": line["y1"],
            "first_word": first_word,
            # "1." or "2)" in front: a numbered item starts here, so it never continues the line above.
            "numbered": not bullet and start is not first and first["text"].strip()[:1].isalnum(),
        })
    return rows


def _pdf_paragraphs(rows: list[dict], page_width: float) -> list[dict]:
    paragraphs: list[dict] = []
    for row in rows:
        previous = paragraphs[-1] if paragraphs else None
        if previous and not row["bullet"] and not row["numbered"]:
            size = previous["size"]
            # The right edge of the text column this paragraph sits in.
            edge = max(other["x1"] for other in rows if abs(other["text_x"] - previous["text_x"]) <= 90)
            wrapped = (abs(row["text_x"] - previous["text_x"]) <= 0.25 * size
                       and abs(row["size"] - size) <= 1
                       and 0 < row["y"] - previous["bottom"] <= 1.6 * size
                       # the first word did not fit on the line above, with the space before it
                       and previous["x1"] + 0.25 * size + row["first_word"] > edge - 2)
            if wrapped:
                previous["text"] += " " + row["text"]
                previous["bottom"], previous["x1"] = row["y"], row["x1"]
                continue
        paragraphs.append({**row, "top": row["y"], "bottom": row["y"], "level": 0})

    # Indentation gives the level. A jump of a fifth of the page is a new column, not a deeper level.
    indents: list[float] = []
    for paragraph in paragraphs:
        if not paragraph["bullet"]:
            continue
        x = paragraph["x"]
        while indents and indents[-1] > x + 4:
            indents.pop()
        if indents and x > indents[-1] + 0.2 * page_width:
            indents = []
        if not indents or x > indents[-1] + 4:
            indents.append(x)
        paragraph["level"] = len(indents) - 1
    return paragraphs


MIN_FILLED_CELLS = 0.2     # a grid with fewer cells holding text is a drawing, not a table


def _pdf_tables(page: pymupdf.Page) -> list[dict]:
    """Tables drawn on the page, as {"bbox", "top", "rows"}. Cells are joined with " | ", the way
    PowerPoint tables are read, so the model sees the columns instead of loose lines."""
    try:
        found = page.find_tables().tables
    except Exception:                       # a table finder problem must not stop the upload
        return []
    tables = []
    spans = [(pymupdf.Rect(span["bbox"]), span["size"], span["text"])
             for block in page.get_text("dict")["blocks"] for line in block.get("lines", [])
             for span in line["spans"] if span["text"].strip()]
    # Whole lines with their subscripts in place, for cells (a cell read by the finder put "b b b" at its end).
    lines = [(pymupdf.Rect(line["bbox"]), max(s["size"] for s in line["spans"]), script_text(line["spans"]),
              any(_scripts(line["spans"])))
             for block in page.get_text("dict")["blocks"] for line in block.get("lines", [])
             if any(s["text"].strip() for s in line["spans"])]
    for table in found:
        # Decorative boxes can form a false grid whose smaller cells sit inside a larger cell.
        # A real grid can have merged cells, but its distinct cells have disjoint interiors.
        rects = [pymupdf.Rect(cell) for cell in dict.fromkeys(cell for row in table.rows for cell in row.cells if cell)]
        if any((a & b).get_area() > 0.1 * min(a.get_area(), b.get_area()) for a, b in combinations(rects, 2)):
            continue
        cells = _table_cells(table, spans, lines)
        # A real table has two or more columns with text in two or more rows. The frame lines of a
        # slide layout (EECE 490 C3: a box around the title, a line under it) made the finder see the
        # whole slide as one column of text beside empty ones: the title went into a "table", the slide
        # had no title, and 64 slides failed "the table is not shown as a table" (run 186d8aff9725, row 281).
        width = max((len(row) for row in cells), default=0)
        filled = sum(1 for column in range(width)
                     if sum(1 for row in cells if column < len(row) and _clean(row[column] or "")) >= 2)
        if filled < 2:
            continue
        # A drawn diagram of boxes and lines (rows of a matrix, EENG798S C1 slide 103) is read as a big
        # grid with a few labels in it: 18 of 207 cells had text, and the slide failed "1 table lost" and
        # "11 blocks lost" for text that was never a table (run d841e66224f6, row 348). Real tables in
        # the uploaded decks have at least a quarter of their cells filled.
        total = sum(len(row) for row in cells)
        if sum(1 for row in cells for cell in row if _clean(cell or "")) < MIN_FILLED_CELLS * total:
            continue
        rows = [" | ".join(_clean((cell or "").replace("\n", " ")) for cell in row) for row in cells]
        rows = [row for row in rows if row.replace("|", "").strip()]
        if len(rows) >= 2:
            tables.append({"bbox": pymupdf.Rect(table.bbox), "top": table.bbox[1], "rows": rows})
    return tables


OVERLAY_SIZE = 1.5      # text this many times bigger than the table's own is laid over it, not in it


def _table_cells(table, spans: list[tuple], lines: list[tuple] | None = None) -> list[list[str | None]]:
    """The text of each cell: the spans whose middle is in it, in reading order. Text much bigger than
    the table's own lies over it: EECE 490 C1 slide 4 has "One main project throughout the semester"
    in 50 pt red over its faded table (an animation step), and the table finder cut those words
    into the cells ("Ho | meworks On | e15 %main p", run 602a8a585acf, row 309). Columns left
    with no text in any row (the finder made some from the overlay) are dropped."""
    box = pymupdf.Rect(table.bbox)
    inside = [span for span in spans if (span[0].tl + span[0].br) / 2 in box]
    if not inside:
        return table.extract()
    sizes = sorted(size for _, size, _ in inside)
    usual = sizes[len(sizes) // 2]
    own = [span for span in inside if span[1] <= OVERLAY_SIZE * usual] if sizes[0] * OVERLAY_SIZE < sizes[-1] else inside
    # A cell with a subscript or superscript is read by whole lines, so they stay in place.
    scripted = any(has and (rect.tl + rect.br) / 2 in box for rect, _, _, has in lines or [])
    if scripted:
        own = [line[:3] for line in lines if (line[0].tl + line[0].br) / 2 in box
               and (sizes[0] * OVERLAY_SIZE >= sizes[-1] or line[1] <= OVERLAY_SIZE * usual)]
    elif len(own) == len(inside):
        return table.extract()            # nothing laid over it: the finder's own reading, as before
    rows = []
    for row in table.rows:
        rects = [pymupdf.Rect(cell) if cell else None for cell in row.cells]
        found: list[list] = [[] for _ in rects]
        for span in own:
            middle = (span[0].tl + span[0].br) / 2
            holders = [i for i, rect in enumerate(rects) if rect is not None and middle in rect]
            if holders:      # cells of a bad grid overlap: the word goes in the smallest one only
                found[min(holders, key=lambda i: rects[i].width * rects[i].height)].append(span)
        rows.append([None if rect is None else
                     " ".join(text.strip() for _, _, text in sorted(words, key=lambda w: (round(w[0].y0), w[0].x0)))
                     for rect, words in zip(rects, found)])
    width = max((len(row) for row in rows), default=0)
    rows = [row + [None] * (width - len(row)) for row in rows]
    columns = [[row[column] for row in rows] for column in range(width) if any(row[column] for row in rows)]
    # Neighbouring columns that never both hold text in one row are one column the grid split.
    merged: list[list] = []
    for column in columns:
        if merged and not any(a and b for a, b in zip(merged[-1], column)):
            merged[-1] = [a or b for a, b in zip(merged[-1], column)]
        else:
            merged.append(column)
    return [[column[index] for column in merged] for index in range(len(rows))]


def _inside(row: dict, tables: list[dict]) -> bool:
    return any(t["bbox"].x0 - 2 <= row["text_x"] <= t["bbox"].x1 and t["bbox"].y0 - 2 <= row["y"] <= t["bbox"].y1
               for t in tables)


# Header and footer. Text that sits in the top or bottom band of the page on at least half of the
# slides (and on at least MIN_RUNNING of them) is the deck's header or footer, such as the course
# name, the lecturer or the page number. It is left out of the slide's content and of its title
# (run d3273079eec2: "Dr. H. Hijazi" became the title of nine slides, page numbers were "lost text").
EDGE_BAND = 0.15
RUNNING_SHARE = 0.5
MIN_RUNNING = 3


def running_key(text: str) -> str:
    """The same header or footer on every slide: case, spacing, punctuation and numbers do not count.
    ELECTRONIC CIRCUITS-I writes its footer "Electronic Circuit -I Page 5", "page: 6", "CH 1, Page:10" and
    "CH1, Page: 17"; compared with their punctuation, no spelling was on half the slides, and the footer
    was slide text on 23 of 24 slides and the title of the last one (run 5950c89bf033, row 352)."""
    return " ".join(re.sub(r"[^\w#]+|_", " ", re.sub(r"\d+", " # ", text.lower())).split())


def find_running(edges: list[set[str]]) -> set[str]:
    """Keys (running_key) of the texts found at the top or bottom edge of most slides.
    `edges` holds, for each slide, the keys of the texts in its top and bottom bands."""
    counts = Counter(key for keys in edges for key in keys if key)      # "." has no key
    need = max(MIN_RUNNING, RUNNING_SHARE * len(edges))
    return {key for key, count in counts.items() if count >= need}


RUNNING_LIKE = 0.9       # an edge text this close to a running one is the same header or footer


def is_running(key: str, running: set[str]) -> bool:
    """Whether an edge text (running_key) is a header or footer: one of `running`, or nearly one. EECE
    490 C3 says "EECE 490: Introduction to ML" on most slides and "ECE 490: ..." on its 8 section
    slides, and on slide 52 the footer and page number were one line, which became the title
    (run 186d8aff9725, row 285)."""
    if not key:
        return False
    if key in running:
        return True
    from difflib import SequenceMatcher
    return len(key) >= 8 and any(SequenceMatcher(None, key, other).ratio() >= RUNNING_LIKE for other in running)


def _at_edge(top: float, height: float) -> bool:
    return top < EDGE_BAND * height or top > (1 - EDGE_BAND) * height


def _page_number(text: str, top: float, height: float) -> bool:
    """A text that is only a number, in the bottom band: a page number, even on a few slides only.
    Slides copied from another deck keep its page number as a typed text box ("27" on slide 30 of
    CENG415 ch1, 7 of 51 slides), too few to count as a running footer, so it became slide text
    (row 173). A number that is slide content is never alone at the bottom edge."""
    return bool(re.fullmatch(r"\d{1,3}", text.strip())) and top > (1 - EDGE_BAND) * height


def _fraction_regions(page: pymupdf.Page) -> list[pymupdf.Rect]:
    """Find display equations where a real fraction bar separates math on two baselines."""
    spans = [span for block in page.get_text("dict")["blocks"]
             for line in block.get("lines", []) for span in line["spans"]
             if span["text"].strip() and "math" in span["font"].casefold()]
    if not spans:
        return []

    regions: list[pymupdf.Rect] = []
    for drawing in page.get_drawings():
        bar = drawing["rect"]
        if len(drawing["items"]) != 1 or not 3 <= bar.width <= page.rect.width * 0.8 or bar.height > 1.5:
            continue
        center = (bar.y0 + bar.y1) / 2
        across = [span for span in spans if span["bbox"][0] < bar.x1 and span["bbox"][2] > bar.x0]
        above = [span for span in across if 1 < center - span["origin"][1] <= 1.2 * span["size"]]
        below = [span for span in across if 2 < span["origin"][1] - center <= 1.5 * span["size"]]
        if not above or not below:
            continue

        top = min(span["bbox"][1] for span in above)
        bottom = max(span["bbox"][3] for span in below)
        row = sorted((span for span in spans if top <= span["origin"][1] <= bottom),
                     key=lambda span: span["bbox"][0])
        # Keep separate columns separate. Within an expression, the next term can sit a short
        # distance from the fraction or the equals sign.
        groups: list[tuple[pymupdf.Rect, list[str]]] = []
        for span in row:
            box = pymupdf.Rect(span["bbox"])
            if groups and box.x0 - groups[-1][0].x1 <= 2 * span["size"]:
                extent, texts = groups[-1]
                extent.include_rect(box)
                texts.append(span["text"])
            else:
                groups.append((box, [span["text"]]))
        for extent, texts in groups:
            if extent.x0 <= bar.x0 < extent.x1 and any("=" in text for text in texts):
                regions.append(extent | bar)
                break

    merged: list[pymupdf.Rect] = []
    for region in sorted(regions, key=lambda box: (box.y0, box.x0)):
        for existing in merged:
            if existing.intersects(region):
                existing.include_rect(region)
                break
        else:
            merged.append(region)
    return [(region + (-3, -3, 3, 3)) & page.rect for region in merged]


def _in_equation_region(row: dict, regions: list[pymupdf.Rect]) -> bool:
    box = pymupdf.Rect(row["x"], row["y"], row["x1"], row["y1"])
    return any((box & region).get_area() >= box.get_area() * 0.85
               for region in regions) if box.get_area() else False


def _pdf_parts(page: pymupdf.Page, preserve_fractions: bool = False) -> dict:
    tables = _pdf_tables(page)
    regions = [box for box in _fraction_regions(page)
               if not any((box & table["bbox"]).get_area() > 0.5 * box.get_area() for table in tables)
               ] if preserve_fractions else []
    rows = [row for row in _pdf_rows(page)
            if not _inside(row, tables) and not _in_equation_region(row, regions)]
    paragraphs = _pdf_paragraphs(rows, page.rect.width)
    height = page.rect.height
    edge = {running_key(p["text"]) for p in paragraphs if _at_edge(p["top"], height)}
    return {"tables": tables, "paragraphs": paragraphs, "height": height, "edge": edge,
            "pictures": len(page.get_images(full=True)), "fraction_regions": regions}


def _pdf_slides(doc: pymupdf.Document, fraction_regions: list[list[pymupdf.Rect]] | None = None
                ) -> tuple[list[SlideIR], list[str]]:
    """Every page as a slide, without the header and footer. Also returns the header and footer texts left out."""
    parts = [_pdf_parts(page, preserve_fractions=fraction_regions is not None) for page in doc]
    if fraction_regions is not None:
        fraction_regions.extend(part["fraction_regions"] for part in parts)
    running = find_running([part["edge"] for part in parts])
    left_out: list[str] = []
    for part in parts:
        kept = []
        for paragraph in part["paragraphs"]:
            if (_at_edge(paragraph["top"], part["height"]) and is_running(running_key(paragraph["text"]), running)) \
                    or _page_number(paragraph["text"], paragraph["top"], part["height"]):
                left_out.append(paragraph["text"])
            else:
                kept.append(paragraph)
        part["paragraphs"] = kept
    return [_build_pdf_slide(part, index + 1) for index, part in enumerate(parts)], _distinct(left_out)


def _pdf_slide(page: pymupdf.Page, number: int) -> SlideIR:
    """One page read on its own, so with no header or footer left out (that needs the whole deck)."""
    return _build_pdf_slide(_pdf_parts(page), number)


def _build_pdf_slide(part: dict, number: int) -> SlideIR:
    tables, paragraphs = part["tables"], part["paragraphs"]

    # The title is the topmost paragraph in the biggest font, plus the lines right under it in that font.
    title: list[int] = []
    # A title has letters: the big plus signs of EECE 503P C0 slide 24 ("+ + +") were taken for its
    # title, and the real one became body text (run e968b3975bea, row 341).
    worded = [paragraph for paragraph in paragraphs if re.search(r"[^\W\d_]", paragraph["text"])]
    plain = [i for i, paragraph in enumerate(paragraphs) if not paragraph["bullet"] and paragraph in worded]
    if plain:
        top_size = max(paragraph["size"] for paragraph in worded)
        candidates = [i for i in plain if paragraphs[i]["size"] >= top_size - 0.5]
        if candidates:
            title = [min(candidates, key=lambda i: paragraphs[i]["top"])]
            for i in range(title[0] + 1, len(paragraphs)):
                last, current = paragraphs[title[-1]], paragraphs[i]
                if (current["bullet"] or abs(current["size"] - last["size"]) > 0.5
                        or not 0 < current["top"] - last["bottom"] <= 1.6 * last["size"]):
                    break
                title.append(i)
            if sum(len(paragraphs[i]["text"]) for i in title) > 160:
                title = []
    title_text = " ".join(paragraphs[i]["text"] for i in title)

    # Paragraphs that sit together form one element. A big gap or a new column starts the next one.
    groups: list[list[dict]] = []
    previous = None
    for index, paragraph in enumerate(paragraphs):
        if index in title:
            previous = None
            continue
        if (previous is None or paragraph["top"] < previous["top"]
                or paragraph["top"] - previous["bottom"] > 2.2 * previous["size"]):
            groups.append([])
        groups[-1].append(paragraph)
        previous = paragraph

    elements = []
    if title_text:
        elements.append(SlideElement(id=f"s{number}e1", kind="title", text=title_text,
                                     paragraphs=[Paragraph(text=title_text)]))
    # Text groups and tables in reading order, top to bottom.
    blocks = [(group[0]["top"], "text", group) for group in groups] + [(t["top"], "table", t) for t in tables]
    for _, kind, block in sorted(blocks, key=lambda entry: entry[0]):
        if kind == "table":
            elements.append(SlideElement(id=f"s{number}e{len(elements) + 1}", kind="table",
                                         text="\n".join(block["rows"])))
            continue
        elements.append(SlideElement(
            id=f"s{number}e{len(elements) + 1}", kind="text",
            text="\n".join(paragraph["text"] for paragraph in block),
            paragraphs=[Paragraph(text=p["text"], level=p["level"], bullet=p["bullet"]) for p in block]))
    return SlideIR(number=number, title=title_text, elements=elements, pictures=part["pictures"])


def _page_count(pdf_path: Path) -> int:
    with pymupdf.open(pdf_path) as doc:
        return doc.page_count


def _render_pdf_pages(pdf_path: Path, out_dir: Path) -> list[str]:
    names = []
    with pymupdf.open(pdf_path) as doc:
        for index, page in enumerate(doc):
            zoom = RENDER_WIDTH / max(page.rect.width, 1)
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            name = f"slide_{index + 1}.png"
            pixmap.save(out_dir / name)
            names.append(name)
    return names


# -------------------------------------------------------------------- PPTX
def _pptx_bullet(shape, paragraph) -> bool:
    """Best guess at whether a paragraph is shown with a bullet."""
    from pptx.enum.shapes import PP_PLACEHOLDER
    from pptx.oxml.ns import qn

    properties = paragraph._p.pPr
    if properties is not None:
        if properties.find(qn("a:buNone")) is not None:
            return False
        if any(properties.find(qn(tag)) is not None for tag in ("a:buChar", "a:buAutoNum", "a:buBlip")):
            return True
    if paragraph.level > 0:
        return True
    # Body placeholders are bulleted by the slide layout unless the paragraph says otherwise.
    return shape.is_placeholder and shape.placeholder_format.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT)


HIDDEN_SHARE = 0.6     # a text box this much under a picture on top of it does not show


def _box(shape, move: tuple = (1, 0, 1, 0)) -> tuple | None:
    """The shape's box on the slide. `move` (x scale, x shift, y scale, y shift) takes a shape inside
    a group from the group's own coordinates to the slide's (see _group_move)."""
    if None in (shape.left, shape.top, shape.width, shape.height):
        return None
    sx, ox, sy, oy = move
    return (ox + sx * shape.left, oy + sy * shape.top, ox + sx * (shape.left + shape.width),
            oy + sy * (shape.top + shape.height))


def _group_move(group, move: tuple) -> tuple:
    """The move for the shapes of `group`: they are placed in the group's own coordinates (chOff,
    chExt), which the group maps onto its box (off, ext). Read as slide places, every text box of the
    group on CENG415 ch3 slide 60 was at the top left corner (row 207)."""
    found = group._element.xpath("./p:grpSpPr/a:xfrm")
    if not found:
        return move
    xfrm = found[0]
    parts = {name: xfrm.find(f"{{http://schemas.openxmlformats.org/drawingml/2006/main}}{name}")
             for name in ("off", "ext", "chOff", "chExt")}
    if any(part is None for part in parts.values()):
        return move
    off_x, off_y = int(parts["off"].get("x")), int(parts["off"].get("y"))
    ext_x, ext_y = int(parts["ext"].get("cx")), int(parts["ext"].get("cy"))
    ch_x, ch_y = int(parts["chOff"].get("x")), int(parts["chOff"].get("y"))
    ch_cx, ch_cy = int(parts["chExt"].get("cx")) or 1, int(parts["chExt"].get("cy")) or 1
    gx, gy = ext_x / ch_cx, ext_y / ch_cy           # child units to group units
    sx, ox, sy, oy = move                           # group units to slide units
    return (sx * gx, ox + sx * (off_x - ch_x * gx), sy * gy, oy + sy * (off_y - ch_y * gy))


def _covers(shape) -> bool:
    """Whether a shape hides what lies under it: a picture, an embedded object, or a filled shape
    with no text of its own (a text box with a fill is slide text, not a cover)."""
    if shape.shape_type in (7, 13):        # embedded object, picture
        return True
    if shape.shape_type not in (1, 5) or (getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip()):
        return False
    try:
        return shape.fill.type == 1        # solid fill
    except Exception:  # noqa: BLE001 - shapes with no fill settings
        return False


def _under_pictures(stack: list[tuple[str, tuple | None]]) -> set[str]:
    """The text boxes mostly covered by pictures or filled shapes placed above them. A slide can keep
    text under a picture, as the earlier step of an animation: "Bandwidth division into pieces /
    Dedicated allocation / Resource reservation ?" lies under the network drawing of CENG415 ch1
    slide 21 and never shows, but it became slide text (row 181). Shapes are drawn in the order
    PowerPoint keeps them, so a cover later in the list is on top. Covers count together: no one
    cloud of that drawing hides the text, the three do."""
    hidden: set[str] = set()
    for position, (name, box) in enumerate(stack):
        if name == "cover" or box is None or box[2] <= box[0] or box[3] <= box[1]:
            continue
        covers = [cover for other, cover in stack[position + 1:]
                  if other == "cover" and cover is not None and cover[2] > cover[0] and cover[3] > cover[1]]
        if not covers:
            continue
        points = [(box[0] + (i + 0.5) * (box[2] - box[0]) / 12, box[1] + (j + 0.5) * (box[3] - box[1]) / 4)
                  for i in range(12) for j in range(4)]
        inside = sum(any(c[0] <= x <= c[2] and c[1] <= y <= c[3] for c in covers) for x, y in points)
        if inside >= HIDDEN_SHARE * len(points):
            hidden.add(name)
    return hidden


def _pptx_slides(path: Path) -> tuple[list[SlideIR], list[str]]:
    """Every slide, without the header and footer. Also returns the header and footer texts left out:
    the footer, date and slide number placeholders, and text repeated at the edge of most slides."""
    from pptx import Presentation
    from pptx.enum.shapes import PP_PLACEHOLDER

    from . import smartart

    footer_kinds = (PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.HEADER)
    presentation = Presentation(str(path))
    height = presentation.slide_height or 1
    width = presentation.slide_width or 1
    slides = []
    edges: list[dict[str, str]] = []            # per slide, {element id: running_key} of the text at the edge
    left_out: list[str] = []
    for number, slide in enumerate(presentation.slides, start=1):
        elements: list[SlideElement] = []
        edge: dict[str, str] = {}
        title_shape = slide.shapes.title
        title = _clean(title_shape.text_frame.text) if title_shape is not None and title_shape.has_text_frame else ""
        pictures = 0
        stack: list[tuple[str, tuple | None]] = []      # (element id or "picture", box), bottom to top

        def walk(shapes, move: tuple = (1, 0, 1, 0)):
            nonlocal pictures
            for shape in shapes:
                if shape.shape_type == 6:  # group
                    walk(shape.shapes, _group_move(shape, move))
                    continue
                if shape.shape_type == 13:  # picture
                    pictures += 1
                if _covers(shape):
                    stack.append(("cover", _box(shape, move)))
                if getattr(shape, "has_table", False) and shape.has_table:
                    rows = [" | ".join(_clean(cell.text) for cell in row.cells) for row in shape.table.rows]
                    elements.append(SlideElement(id=f"s{number}e{len(elements) + 1}", kind="table",
                                                 text="\n".join(rows)))
                    continue
                if diagram := smartart.read_shape(shape):
                    paragraphs = [Paragraph(text=_clean(text), level=node.depth, bullet=True)
                                  for node in diagram.nodes for text in node.paragraphs]
                    if paragraphs:
                        elements.append(SlideElement(id=f"s{number}e{len(elements) + 1}", kind="text",
                                                     text="\n".join(p.text for p in paragraphs), paragraphs=paragraphs))
                    continue
                if not getattr(shape, "has_text_frame", False) or not shape.has_text_frame:
                    continue
                if shape.is_placeholder and shape.placeholder_format.type in footer_kinds:
                    if shape.text_frame.text.strip() and shape.placeholder_format.type != PP_PLACEHOLDER.SLIDE_NUMBER:
                        left_out.append(_clean(shape.text_frame.text))
                    continue
                is_title = title_shape is not None and shape.shape_id == title_shape.shape_id
                if not is_title and shape.top is not None and _page_number(shape.text_frame.text, shape.top, height):
                    left_out.append(_clean(shape.text_frame.text))
                    continue
                paragraphs = []
                for p in shape.text_frame.paragraphs:
                    line = _clean(_pptx_paragraph_text(p).replace("\v", " "))
                    if line:
                        paragraphs.append(Paragraph(text=line, level=p.level,
                                                    bullet=not is_title and _pptx_bullet(shape, p)))
                if not paragraphs:
                    continue
                element = SlideElement(id=f"s{number}e{len(elements) + 1}", kind="title" if is_title else "text",
                                       text="\n".join(paragraph.text for paragraph in paragraphs),
                                       paragraphs=paragraphs)
                elements.append(element)
                # Only loose text boxes can hide under a picture. A placeholder's box is the layout's
                # whole content area, far bigger than its text (slide 49: two bullets on top, a
                # screenshot under the rest of the box), so it would look covered when it is not.
                if not shape.is_placeholder:
                    box = _box(shape, move)
                    stack.append((element.id, box))
                    if box:
                        element.place = [round(box[0] / width, 4), round(box[1] / height, 4),
                                         round(box[2] / width, 4), round(box[3] / height, 4)]
                if not is_title and shape.top is not None and _at_edge(shape.top, height):
                    edge[element.id] = running_key(element.text)

        unwrap_alternate(slide.shapes._spTree)     # text boxes with equations (row 259)
        walk(slide.shapes)
        under = _under_pictures(stack)
        if under:
            elements = [element for element in elements if element.id not in under]
            for index, element in enumerate(elements, start=1):
                if element.id in edge:
                    edge[f"s{number}e{index}"] = edge.pop(element.id)
                element.id = f"s{number}e{index}"
        notes = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = _clean(slide.notes_slide.notes_text_frame.text)
        slides.append(SlideIR(number=number, title=title, elements=elements, notes=notes, pictures=pictures))
        edges.append(edge)

    running = find_running([set(edge.values()) for edge in edges])
    for slide, edge in zip(slides, edges):
        gone = [element for element in slide.elements if element.id in edge and is_running(edge[element.id], running)]
        if gone:
            left_out += [element.text for element in gone]
            slide.elements = [element for element in slide.elements if element not in gone]
            for index, element in enumerate(slide.elements, start=1):
                element.id = f"s{slide.number}e{index}"
    return slides, _distinct(left_out)


def _distinct(texts: list[str]) -> list[str]:
    """Each header or footer once, however its numbers change from slide to slide."""
    seen: dict[str, str] = {}
    for text in texts:
        seen.setdefault(running_key(text), text)
    return list(seen.values())


_HIDDEN = re.compile(rb'(<p:sld\b[^>]*?)\s+show="(?:0|false)"')


def _shown_copy(pptx_path: Path, out_dir: Path) -> Path:
    """A copy of the deck with every slide shown. LibreOffice and PowerPoint leave hidden slides out of
    the PDF, so page 19 would hold slide 20 and every later slide would get another slide's picture,
    figures and screen text. Returns the deck itself when no slide is hidden."""
    try:
        with zipfile.ZipFile(pptx_path) as archive:
            names = [name for name in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)]
            if not any(_HIDDEN.search(archive.read(name)[:4000]) for name in names):
                return pptx_path
            copy = out_dir / ("shown_" + pptx_path.stem + ".pptx")
            with zipfile.ZipFile(copy, "w", zipfile.ZIP_DEFLATED) as out:
                for item in archive.infolist():
                    data = archive.read(item)
                    if item.filename in names:
                        data = _HIDDEN.sub(lambda match: match.group(1), data, count=1)
                    out.writestr(item, data)
            return copy
    except (zipfile.BadZipFile, OSError):
        return pptx_path


def _pptx_to_pdf(pptx_path: Path, pdf_path: Path) -> str:
    """Convert with LibreOffice or PowerPoint. Returns '' on success or a reason."""
    shown = _shown_copy(pptx_path, pdf_path.parent)
    try:
        return _convert(shown, pdf_path)
    finally:
        if shown != pptx_path:
            shown.unlink(missing_ok=True)


def _convert(pptx_path: Path, pdf_path: Path) -> str:
    soffice = shutil.which("soffice") or next((p for p in _SOFFICE_PATHS if Path(p).exists()), None)
    if soffice:
        try:
            subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir",
                            str(pdf_path.parent), str(pptx_path)],
                           check=True, capture_output=True, timeout=180)
            produced = pdf_path.parent / (pptx_path.stem + ".pdf")
            if produced.exists():
                if produced != pdf_path:
                    produced.replace(pdf_path)
                return ""
        except (subprocess.SubprocessError, OSError):
            pass
    powershell = shutil.which("powershell")
    if powershell:
        try:
            # Paths travel as environment variables so spaces and quotes can not break the command.
            env = dict(os.environ, SLIDESHIFT_IN=str(pptx_path), SLIDESHIFT_OUT=str(pdf_path))
            result = subprocess.run(
                [powershell, "-NoProfile", "-NonInteractive", "-Command", _POWERPOINT_SCRIPT],
                capture_output=True, text=True, timeout=180, env=env)
            if pdf_path.exists():
                return ""
            vector = vector_picture_slides(pptx_path)
            if vector:
                copy = pdf_path.parent / "pictures_as_png.pptx"
                shutil.copyfile(pptx_path, copy)
                try:
                    retry = subprocess.run(
                        [powershell, "-NoProfile", "-NonInteractive", "-Command", _POWERPOINT_RETRY],
                        capture_output=True, text=True, timeout=240,
                        env=dict(env, SLIDESHIFT_IN=str(copy), SLIDESHIFT_SLIDES=",".join(map(str, vector))))
                finally:
                    copy.unlink(missing_ok=True)
                if pdf_path.exists():
                    return ""
                result = retry
            return f"PowerPoint could not save the deck as a PDF ({_powerpoint_reason(result.stderr)})"
        except (subprocess.SubprocessError, OSError) as error:
            return f"PowerPoint could not export the deck: {error}"
    return "Neither LibreOffice nor PowerPoint was found"


def _pptx_theme_colors(path: Path) -> Theme | None:
    """Read the color scheme stored inside the PPTX file."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = sorted(name for name in archive.namelist()
                           if name.startswith("ppt/theme/theme") and name.endswith(".xml"))
            if not names:
                return None
            xml = archive.read(names[0]).decode("utf-8", errors="ignore")
    except (zipfile.BadZipFile, OSError):
        return None
    scheme: dict[str, str] = {}
    for slot in ("dk1", "lt1", "accent1", "accent2"):
        match = re.search(rf"<a:{slot}>.*?(?:srgbClr val|lastClr)=\"([0-9A-Fa-f]{{6}})\"", xml, re.DOTALL)
        if match:
            scheme[slot] = "#" + match.group(1).upper()
    if len(scheme) < 4:
        return None
    return Theme(primary=scheme["accent1"], accent=scheme["accent2"],
                 background=scheme["lt1"], text=scheme["dk1"])


# ------------------------------------------------------------ theme guess
def _luminance(rgb: tuple[int, int, int]) -> float:
    return (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255


def _saturation(rgb: tuple[int, int, int]) -> float:
    high, low = max(rgb), min(rgb)
    return 0 if high == 0 else (high - low) / high


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def suggest_theme_from_images(image_paths: list[Path]) -> Theme | None:
    """Pick background, text, primary and accent from the most used exact colors."""
    counts: Counter = Counter()
    for path in image_paths[:40]:
        try:
            pixmap = pymupdf.Pixmap(str(path))
            if pixmap.alpha:
                pixmap = pymupdf.Pixmap(pixmap, 0)
            if pixmap.n != 3:
                pixmap = pymupdf.Pixmap(pymupdf.csRGB, pixmap)
            step = max(1, pixmap.width // 200)
            samples, width, height, stride = pixmap.samples, pixmap.width, pixmap.height, pixmap.stride
            for y in range(0, height, step):
                row = y * stride
                for x in range(0, width, step):
                    i = row + x * 3
                    counts[(samples[i], samples[i + 1], samples[i + 2])] += 1
        except Exception:  # noqa: BLE001 - a bad image only weakens the guess
            continue
    if not counts:
        return None
    common = [color for color, _ in counts.most_common(4000)]
    background = common[0]
    bg_lum = _luminance(background)

    def far(a, b, gap=40):
        return max(abs(a[i] - b[i]) for i in range(3)) >= gap

    text = next((c for c in common if abs(_luminance(c) - bg_lum) > 0.5 and _saturation(c) < 0.35), None)
    if text is None:
        text = (26, 26, 26) if bg_lum > 0.5 else (255, 255, 255)
    vivid = [c for c in common if _saturation(c) > 0.4 and far(c, background) and 0.08 < _luminance(c) < 0.92]
    primary = vivid[0] if vivid else text
    accent = next((c for c in vivid[1:] if far(c, primary, 60)), primary)
    return Theme(primary=_hex(primary), accent=_hex(accent), background=_hex(background), text=_hex(text))


# --------------------------------------------------------------------- OCR
OCR_MISSING = ("The text inside pictures was not read: the OCR package is not installed on this server. The "
               "slides' own text and figures were read as usual.")
_OCR_MODULES = ("rapidocr_onnxruntime", "onnxruntime", "cv2", "numpy")


def _ocr_installed() -> bool:
    import importlib.util
    return all(importlib.util.find_spec(name) is not None for name in _OCR_MODULES)


def _without_ocr(step, default):
    """Run an OCR step of the upload. Without the OCR package installed (a development machine that could
    not download it), the step is skipped and the deck says so, instead of the whole upload failing."""
    try:
        return step()
    except ModuleNotFoundError as error:
        if error.name not in _OCR_MODULES:
            raise
        return default


def _save_source_equations(source: Path, out_dir: Path, slides: list[SlideIR],
                           regions: list[list[pymupdf.Rect]]) -> None:
    """Keep exact source pixels and their bounding box for formulas broken by linear extraction."""
    if not any(regions):
        return
    with pymupdf.open(source) as doc:
        for slide, page, boxes in zip(slides, doc, regions):
            for box in boxes:
                existing = next((figure for figure in slide.figures if figure.box
                                 and pymupdf.Rect(figure.box).contains(box)), None)
                if existing is not None:
                    continue
                zoom = min(5.0, 1600 / box.width)
                image = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=box, alpha=False)
                figure_id = f"s{slide.number}f{len(slide.figures) + 1}"
                filename = f"figure_{figure_id}.png"
                image.save(out_dir / filename)
                slide.figures.append(Figure(
                    id=figure_id, file=filename, width=image.width, height=image.height,
                    box=list(box), drawn=True, vision_kind="equation",
                    vision_name="Complete equation from the original page",
                ))


# ------------------------------------------------------------------- entry
BLANK_SHARE = 0.995   # of a slide's picture in one colour: nothing is on it


def _mark_blank(slides: list[SlideIR], deck_dir: Path) -> None:
    """Marks the slides with nothing on them: no text, no figure, not a picture page, and a picture of
    one colour. Such slides were called "pictures or scanned pages" read by the AI (FAILURE_TESTS case
    10, run bcb7104160fe, row 362). A slide with no picture to look at is never marked."""
    from PIL import Image

    for slide in slides:
        if slide.elements or slide.figures or slide.picture_page or not slide.image:
            continue
        try:
            with Image.open(deck_dir / slide.image) as picture:
                small = picture.convert("RGB").resize((160, 90))
        except OSError:
            continue
        colours = small.getcolors(160 * 90) or []
        slide.blank = bool(colours) and max(count for count, _ in colours) >= BLANK_SHARE * 160 * 90


def _hidden_text(pdf: Path, slides: list[SlideIR]) -> list[str]:
    """The upload notes for text no one can see on the slides (row 361). They never stop an upload."""
    from . import hidden_text

    try:
        read = {slide.number: " ".join(element.text for element in slide.elements) for slide in slides}
        return hidden_text.warnings(hidden_text.find(pdf), read)
    except Exception:  # noqa: BLE001 - a note only, the deck is read as before
        return []


def ingest(source: Path, deck_id: str, original_name: str) -> Deck:
    """Parse `source` (already saved inside the deck folder) into a Deck."""
    deck_dir = source.parent
    kind = "pptx" if source.suffix.lower() == ".pptx" else "pdf"
    warnings: list[str] = []
    theme_source = ""
    theme: Theme | None = None
    timings: dict[str, float] = {}
    clock = time.perf_counter()

    def lap(step: str) -> None:
        """Book the time since the last lap under `step`."""
        nonlocal clock
        now = time.perf_counter()
        timings[step] = round(timings.get(step, 0) + now - clock, 3)
        clock = now

    ocr_notes: list[str] = []
    hidden: list[str] = []
    if kind == "pdf":
        fraction_regions: list[list[pymupdf.Rect]] = []
        with pymupdf.open(source) as doc:
            if doc.page_count > config.MAX_SLIDES:
                raise ValueError(f"This deck has {doc.page_count} pages. SlideShift accepts up to {config.MAX_SLIDES}.")
            slides, left_out = _pdf_slides(doc, fraction_regions)
        lap("read_text")
        images = _render_pdf_pages(source, deck_dir)
        lap("render_images")
        figures.extract(source, slides, deck_dir)
        _save_source_equations(source, deck_dir, slides, fraction_regions)
        lap("figures")
        ocr_notes = _without_ocr(lambda: ocr.read_slides(source, slides), [])
        lap("ocr")
        hidden = _hidden_text(source, slides)
        # Pages that are only a picture of the slide: read at the first run, too slow for the upload (row 315).
        from . import scanned
        marked = _without_ocr(lambda: scanned.mark(source, slides), [])
        if marked:
            ocr_notes.append(scanned.deck_note(marked, len(slides)))
        if not _ocr_installed():
            ocr_notes.append(OCR_MISSING)
    else:
        slides, left_out = _pptx_slides(source)
        if len(slides) > config.MAX_SLIDES:
            raise ValueError(f"This deck has {len(slides)} slides. SlideShift accepts up to {config.MAX_SLIDES}.")
        lap("read_text")
        pdf_copy = deck_dir / "converted.pdf"
        problem = _pptx_to_pdf(source, pdf_copy)
        lap("export_pptx")
        if problem:
            images = []
            warnings.append(f"No slide images: {problem}. The text was still read. To get slide images "
                            "and figures, save the deck as a PDF in PowerPoint (File, Save a copy, PDF) and "
                            "upload the PDF.")
        elif (pages := _page_count(pdf_copy)) != len(slides):
            # Pictures of the wrong slides are worse than none: keep the text only.
            images = []
            warnings.append(f"No slide images: the deck has {len(slides)} slides but the PDF made from it has "
                            f"{pages} pages. Text was still read. Export the deck to PDF in PowerPoint, with "
                            "hidden slides included, and upload that to get images.")
        else:
            images = _render_pdf_pages(pdf_copy, deck_dir)
            lap("render_images")
            figures.extract(pdf_copy, slides, deck_dir)
            lap("figures")
            ocr_notes = _without_ocr(lambda: ocr.read_slides(pdf_copy, slides), [])
            if not _ocr_installed():
                ocr_notes.append(OCR_MISSING)
            lap("ocr")
            hidden = _hidden_text(pdf_copy, slides)

    for slide, image in zip(slides, images):
        slide.image = image
    if images and len(images) != len(slides):
        warnings.append(f"The deck has {len(slides)} slides but {len(images)} images were produced "
                        "(hidden slides are a common cause).")

    if left_out:
        words = [text for text in left_out if not re.fullmatch(r"[\d\s/|.-]+", text)]
        shown = ", ".join(f'"{text[:60]}"' for text in words[:4]) + (" ..." if len(words) > 4 else "")
        numbers = len(words) < len(left_out)
        warnings.append("Left out of the content, as the header and footer repeated on most slides: "
                        + (shown + (" and the page numbers" if numbers else "") if shown else "the page numbers") + ".")

    warnings += ocr_notes + hidden
    _mark_blank(slides, deck_dir)
    blank = [slide.number for slide in slides if slide.blank]
    if blank:
        shown = ", ".join(map(str, blank[:12])) + (" ..." if len(blank) > 12 else "")
        one = len(blank) == 1
        warnings.append(f"Slide{'' if one else 's'} {shown} {'is' if one else 'are'} blank, with nothing on "
                        f"{'it' if one else 'them'}. {'It stays' if one else 'They stay'} empty on the new slides.")
    empty = [slide.number for slide in slides if not slide.elements and not slide.blank]
    if empty:
        shown = ", ".join(map(str, empty[:12])) + (" ..." if len(empty) > 12 else "")
        one = len(empty) == 1
        warnings.append(f"Slide{'' if one else 's'} {shown} {'has' if one else 'have'} no text we could read, only "
                        f"{'a picture or a scanned page' if one else 'pictures or scanned pages'}. The AI reads "
                        f"{'it' if one else 'them'} from the slide picture, so check {'it' if one else 'them'} "
                        "in the editor after the run.")

    if theme is None and images:
        theme = suggest_theme_from_images([deck_dir / name for name in images])
        if theme:
            theme_source = "the most used colors in the slide images"
    if theme is None and kind == "pptx":
        # The stored scheme is often the Office default, so it is only a fallback.
        theme = _pptx_theme_colors(source)
        if theme:
            theme_source = "the color scheme stored in the PPTX file"

    lap("suggest_theme")
    return Deck(id=deck_id, name=original_name, kind=kind, slides=slides,
                suggested_theme=theme or Theme(), theme_source=theme_source or "defaults",
                warnings=warnings, timings=timings)
