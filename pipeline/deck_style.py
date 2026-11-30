"""Extract a reusable visual style (palette, cover & content logos, layout chrome, CSS template)
from an instructor's reference PDF deck so future decks in a course automatically match their exact look.

Everything is extracted deterministically from the PDF's real vector drawings, text spans, and embedded
logo images — zero hallucinated colours or guessed logos — and converted into a SlideShift CSS layer
using only the four theme variables so every colour and layout check passes cleanly.
"""
from __future__ import annotations

import io
import json
import re
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf
from PIL import Image

from . import fonts as font_tools, logo as logo_tools


@dataclass
class ExtractedStyle:
    """Visual identity and writing-voice guide extracted from an instructor's reference deck."""
    colors: list[str]                    # [primary, accent, text, background]
    font: str = "Inter"
    logo_place: str = "cover_footer"     # cover_top_right | top_right | cover_footer | cover | footer | none
    footer: str = "course"               # course | number
    content_logo_png: bytes | None = None
    cover_logo_png: bytes | None = None
    css: str = ""
    description: str = ""
    style_guide: str = ""                # Concise LLM-extracted writing & formatting guide for this lecturer
    details: dict[str, Any] = field(default_factory=dict)


def _rgb_to_hex(rgb: tuple[float, float, float]) -> str:
    r, g, b = (max(0, min(255, round(c * 255))) for c in rgb[:3])
    return f"#{r:02x}{g:02x}{b:02x}"


def _int_to_hex(color: int) -> str:
    return f"#{(color >> 16) & 255:02x}{(color >> 8) & 255:02x}{color & 255:02x}"


def _hex_rgb(code: str) -> tuple[int, int, int]:
    raw = code.lstrip("#")
    return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)


def _saturation(code: str) -> float:
    r, g, b = (c / 255.0 for c in _hex_rgb(code))
    hi, lo = max(r, g, b), min(r, g, b)
    return 0.0 if hi == 0 else (hi - lo) / hi


def _luminance(code: str) -> float:
    r, g, b = (c / 255.0 for c in _hex_rgb(code))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _lighten(code: str, amount: float = 0.28) -> str:
    r, g, b = _hex_rgb(code)
    nr = min(255, round(r + (255 - r) * amount))
    ng = min(255, round(g + (255 - g) * amount))
    nb = min(255, round(b + (255 - b) * amount))
    return f"#{nr:02x}{ng:02x}{nb:02x}"


def _is_neutral(code: str) -> bool:
    r, g, b = _hex_rgb(code)
    return max(r, g, b) - min(r, g, b) < 18


def _extract_image_png(doc: pymupdf.Document, xref: int) -> bytes | None:
    try:
        base = doc.extract_image(xref)
        if not base or not base.get("image"):
            return None
        img = Image.open(io.BytesIO(base["image"])).convert("RGBA")
        # Apply soft-mask alpha channel if present in the PDF image object.
        smask = int(base.get("smask") or 0)
        if smask > 0:
            try:
                mask_raw = doc.extract_image(smask)
                if mask_raw and mask_raw.get("image"):
                    mask = Image.open(io.BytesIO(mask_raw["image"])).convert("L")
                    if mask.size != img.size:
                        mask = mask.resize(img.size, Image.Resampling.LANCZOS)
                    img.putalpha(mask)
            except Exception:
                pass
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return None


def _clean_logo_png(png: bytes, *, for_dark_cover: bool = False) -> bytes:
    """Tightly trim padding and remove uniform solid boxes around an extracted logo.

    PDF cover logos are often embedded as huge opaque rectangles (e.g. a 2048x1152 burgundy box
    containing a small white crest in the middle). Trimming and keying out the uniform background
    restores full resolution and prevents the logo from shrinking and looking faded on slides.
    """
    try:
        im = Image.open(io.BytesIO(png)).convert("RGBA")
        arr = np.array(im, dtype=np.float32)
        h, w = arr.shape[:2]
        if h < 8 or w < 8:
            return png
        alpha = arr[:, :, 3]

        # Case 1: Image already has transparency — tightly trim empty transparent margins.
        if float(alpha.min()) < 245.0:
            nz = np.argwhere(alpha > 8.0)
            if len(nz) == 0:
                return png
            y0, x0 = nz.min(axis=0)
            y1, x1 = nz.max(axis=0) + 1
            pad = 4
            y0, x0 = max(0, int(y0) - pad), max(0, int(x0) - pad)
            y1, x1 = min(h, int(y1) + pad), min(w, int(x1) + pad)
            cropped = im.crop((x0, y0, x1, y1))
            out_buf = io.BytesIO()
            cropped.save(out_buf, format="PNG")
            return out_buf.getvalue()

        # Case 2: Opaque image — check if all 4 corners share a uniform solid background colour.
        corners = np.vstack([arr[0, 0, :3], arr[0, -1, :3], arr[-1, 0, :3], arr[-1, -1, :3]])
        bg = np.median(corners, axis=0)
        spread = float(np.abs(corners - bg).max())
        if spread > 24.0:
            return png

        dist = np.linalg.norm(arr[:, :, :3] - bg, axis=2)
        nz = np.argwhere(dist > 20.0)
        if len(nz) == 0:
            return png
        y0, x0 = nz.min(axis=0)
        y1, x1 = nz.max(axis=0) + 1
        pad = 4
        y0, x0 = max(0, int(y0) - pad), max(0, int(x0) - pad)
        y1, x1 = min(h, int(y1) + pad), min(w, int(x1) + pad)
        crop = arr[y0:y1, x0:x1].copy()
        crop_dist = dist[y0:y1, x0:x1]

        bg_lum = (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) / 255.0
        fg_pixels = crop[crop_dist > 45.0, :3]
        fg_lum_90 = (
            float(np.percentile(
                (0.2126 * fg_pixels[:, 0] + 0.7152 * fg_pixels[:, 1] + 0.0722 * fg_pixels[:, 2]) / 255.0, 90
            ))
            if len(fg_pixels) > 0
            else 0.5
        )

        # Light/white emblem on a solid dark cover box -> exact anti-aliased pure-white alpha projection.
        if bg_lum < 0.35 and (for_dark_cover or fg_lum_90 >= 0.65):
            fg_vec = np.array([255.0, 255.0, 255.0], dtype=np.float32) - bg
            denom = max(float(np.dot(fg_vec, fg_vec)), 1.0)
            proj = np.clip(np.tensordot(crop[:, :, :3] - bg, fg_vec, axes=([2], [0])) / denom, 0.0, 1.0)
            clean_a = np.where(proj < 0.06, 0.0, np.clip((proj - 0.06) / 0.88, 0.0, 1.0))
            out = np.zeros((crop.shape[0], crop.shape[1], 4), dtype=np.uint8)
            out[:, :, :3] = 255
            out[:, :, 3] = np.round(clean_a * 255.0).astype(np.uint8)
        else:
            # General solid-box logo -> clear exterior background via border flood-fill with soft edge.
            import cv2

            ch, cw = crop.shape[:2]
            close_bg = (crop_dist <= 28.0).astype(np.uint8)
            ff_mask = np.zeros((ch + 2, cw + 2), dtype=np.uint8)
            exterior = np.zeros((ch, cw), dtype=np.uint8)
            for sx in (0, cw - 1):
                for sy in range(0, ch, max(1, ch // 16)):
                    if close_bg[sy, sx] and not exterior[sy, sx]:
                        tmp = close_bg.copy()
                        ff_mask[:] = 0
                        cv2.floodFill(tmp, ff_mask, (sx, sy), 2)
                        exterior |= (tmp == 2).astype(np.uint8)
            for sy in (0, ch - 1):
                for sx in range(0, cw, max(1, cw // 16)):
                    if close_bg[sy, sx] and not exterior[sy, sx]:
                        tmp = close_bg.copy()
                        ff_mask[:] = 0
                        cv2.floodFill(tmp, ff_mask, (sx, sy), 2)
                        exterior |= (tmp == 2).astype(np.uint8)
            out = np.clip(np.round(crop), 0, 255).astype(np.uint8)
            out[exterior > 0, 3] = 0
            # Soft feather pixels bordering exterior background
            near_ext = cv2.dilate(exterior, np.ones((3, 3), np.uint8), iterations=1) & (exterior == 0)
            edge_mask = (near_ext > 0) & (crop_dist < 75.0)
            out[edge_mask, 3] = np.clip(np.round((crop_dist[edge_mask] - 18.0) / 57.0 * 255.0), 0, 255).astype(np.uint8)

        out_buf = io.BytesIO()
        Image.fromarray(out, "RGBA").save(out_buf, format="PNG")
        return out_buf.getvalue()
    except Exception:
        return png


def _make_white_logo_png(png: bytes) -> bytes:
    """Create a crisp pure-white cover logo from a transparent coloured logo by preserving its alpha."""
    try:
        im = Image.open(io.BytesIO(png)).convert("RGBA")
        arr = np.array(im, dtype=np.uint8)
        if int(arr[:, :, 3].min()) >= 245:
            cleaned = _clean_logo_png(png)
            arr = np.array(Image.open(io.BytesIO(cleaned)).convert("RGBA"), dtype=np.uint8)
        out = np.zeros_like(arr)
        out[:, :, :3] = 255
        out[:, :, 3] = arr[:, :, 3]
        buf = io.BytesIO()
        Image.fromarray(out, "RGBA").save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return png


def _logo_is_low_res(png: bytes | None) -> bool:
    if not png:
        return True
    try:
        w, h = logo_tools.size(png)
        return w < 180 or h < 48
    except Exception:
        return True


def _detect_institution_name(texts: list[str]) -> str:
    """Pull a likely university/institution name from cover or footer text for online logo fallback."""
    pattern = re.compile(
        r"\b([A-Z][A-Za-z&.\-']+(?:\s+(?:of|for|the|and|at|in|&|[A-Z][A-Za-z.\-']+)){0,5}\s+"
        r"(?:University|Institute|College|School|Academy|Hospital|Polytechnic))\b"
    )
    for line in texts:
        m = pattern.search(line)
        if m:
            return m.group(1).strip()
    return ""


def search_official_logo_online(query: str, *, timeout: float = 6.0) -> bytes | None:
    """Search Wikimedia Commons for a crisp official institutional logo PNG/SVG when a PDF's
    embedded logo is missing or badly degraded. Returns cleaned PNG bytes or None."""
    q = query.strip()
    if not q:
        return None
    try:
        params = urllib.parse.urlencode({
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrnamespace": "6",
            "gsrsearch": f"{q} logo",
            "gsrlimit": "6",
            "prop": "imageinfo",
            "iiprop": "url|mime|size",
            "iiurlwidth": "800",
        })
        req = urllib.request.Request(
            f"https://commons.wikimedia.org/w/api.php?{params}",
            headers={"User-Agent": "SlideShift/1.0 (Academic slide template extractor)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        pages = list((payload.get("query") or {}).get("pages", {}).values())
        candidates: list[tuple[int, str]] = []
        for page in pages:
            title = str(page.get("title") or "").lower()
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            mime = str(info.get("mime") or "").lower()
            url = str(info.get("thumburl") or info.get("url") or "")
            if not url or ("png" not in mime and "svg" not in mime):
                continue
            score = 0
            if "svg" in mime:
                score += 4
            if "logo" in title or "seal" in title or "wordmark" in title:
                score += 3
            if "flag" in title or "map" in title or "photo" in title or "campus" in title:
                score -= 6
            candidates.append((score, url))
        for _, url in sorted(candidates, key=lambda x: x[0], reverse=True)[:3]:
            img_req = urllib.request.Request(
                url,
                headers={"User-Agent": "SlideShift/1.0 (Academic slide template extractor)"},
            )
            with urllib.request.urlopen(img_req, timeout=timeout) as img_resp:
                raw = img_resp.read(3 * 1024 * 1024)
            im = Image.open(io.BytesIO(raw)).convert("RGBA")
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            cleaned = _clean_logo_png(buf.getvalue())
            if not _logo_is_low_res(cleaned):
                return cleaned
    except Exception:
        return None
    return None


def _corner_of(rect: pymupdf.Rect, page_rect: pymupdf.Rect) -> str:
    cx = (rect.x0 + rect.x1) / 2 / max(page_rect.width, 1)
    cy = (rect.y0 + rect.y1) / 2 / max(page_rect.height, 1)
    if cy <= 0.28 and cx >= 0.62:
        return "top_right"
    if cy <= 0.28 and cx <= 0.38:
        return "top_left"
    if cy >= 0.72 and cx <= 0.45:
        return "bottom_left"
    if cy >= 0.72 and cx >= 0.55:
        return "bottom_right"
    return "center"


def _clean_pdf_font_name(raw: str) -> str:
    """Strip PDF subset prefixes like 'BCDEEE+' and style suffixes like '-BoldMT'."""
    name = raw.split("+", 1)[-1]
    return re.sub(r"[-,_](?:bold|italic|oblique|regular|light|medium|semibold|mt|psmt|ps)+$", "", name, flags=re.I)


def _map_font(pdf_fonts: Counter[str]) -> str:
    """Match the PDF's dominant embedded font to the exact SlideShift / Office font family."""
    if not pdf_fonts:
        return "Inter"
    # Rank by normalized family so Regular + Bold of the same font combine votes accurately.
    fam_votes: Counter[str] = Counter()
    for raw, weight in pdf_fonts.items():
        clean = _clean_pdf_font_name(raw).lower().replace(" ", "")
        fam_votes[clean] += weight
    top = fam_votes.most_common(1)[0][0]
    mapping = (
        (("calibri", "carlito"), "Calibri"),
        (("aptos",), "Aptos"),
        (("arial", "helvetica", "liberationsans", "nimbus"), "Arial"),
        (("timesnewroman", "times", "liberationserif"), "Times New Roman"),
        (("cambria", "caladea"), "Cambria"),
        (("georgia",), "Georgia"),
        (("verdana",), "Verdana"),
        (("tahoma",), "Tahoma"),
        (("trebuchet",), "Trebuchet MS"),
        (("ibmplex", "plex"), "IBM Plex Sans"),
        (("nunito",), "Nunito"),
        (("lexend",), "Lexend"),
        (("merriweather",), "Merriweather"),
        (("plusjakarta", "jakarta"), "Plus Jakarta Sans"),
        (("atkinson",), "Atkinson Hyperlegible"),
        (("sourcesans",), "Source Sans 3"),
        (("sourceserif", "garamond", "palatino", "serif"), "Source Serif 4"),
        (("inter",), "Inter"),
    )
    for needles, choice in mapping:
        if any(n in top for n in needles):
            return choice
    return "Inter"


def build_style_css(details: dict[str, Any]) -> str:
    """Build a clean, rules-compliant SlideShift CSS layer matching the extracted deck geometry,
    embedded font-family, heading/body sizes, secondary brand accents, and black/gray ink contrast."""
    strip_px = int(details.get("top_strip_px") or 10)
    dark_title = bool(details.get("dark_title", True))
    gray_body = bool(details.get("gray_body", False))
    long_rule = bool(details.get("long_rule", True))
    dashed_cards = bool(details.get("dashed_cards", False))
    card_style = str(details.get("card_style") or ("dashed" if dashed_cards else "top_bar"))
    cover_solid = bool(details.get("cover_solid", True))
    vivid_accent = bool(details.get("vivid_accent", False))
    font_name = str(details.get("font") or "")
    title_px = max(34, min(44, int(details.get("title_px") or 40)))
    body_px = max(20, min(25, int(details.get("body_px") or 22)))
    title_em = round(title_px / 22.0, 2)
    body_em = round(body_px / 22.0, 2)
    title_color = "var(--text)" if dark_title else "var(--primary)"
    rule_width = "64%" if long_rule else "96px"
    rule_color = "var(--primary)" if long_rule else "var(--accent)"
    callout_border = "var(--accent)" if vivid_accent else "var(--primary)"
    callout_bg = "var(--accent-soft)" if vivid_accent else "var(--primary-soft)"

    rules: list[str] = []
    # Embed the extracted font directly in the template CSS so picking this template in ANY course
    # or wizard immediately migrates the exact font (e.g. Arial, Calibri, Aptos, Georgia).
    stack = font_tools.family_stack(font_name)
    if stack:
        rules.append(f"html,body{{font-family:{stack}}}")

    rules.extend([
        f".strip{{height:{strip_px}px;background:var(--primary)}}",
        f".content>h1{{color:{title_color};font-size:{title_em}em;font-weight:700}}",
        f".content>.rule{{width:{rule_width};height:5px;background:{rule_color};margin:10px 0 20px 0}}",
        f".content>ul>li,.content>ol>li,.content>p{{font-size:{body_em}em}}",
        "ul li::before{border-radius:50%;width:0.42em;height:0.42em;top:0.48em;background:var(--primary)}",
        "ul.sub li::before{background:var(--background);border:2px solid var(--primary)}",
        f"ol>li::before{{color:{'var(--accent)' if vivid_accent else 'var(--primary)'};font-weight:700}}",
        ".col h2{border-top:4px solid var(--primary);color:var(--text)}",
        f".callout{{border-left:8px solid {callout_border};background:{callout_bg};padding:14px 24px;border-radius:10px}}",
        ".foot-course,.pageno{color:var(--muted)}",
    ])
    if vivid_accent:
        rules.extend([
            ".answer{border-left:8px solid var(--accent);background:var(--accent-soft);padding:10px 22px;border-radius:10px}",
            ".bridge{background:var(--accent-soft);color:var(--accent);border-left:4px solid var(--accent)}",
        ])
    if gray_body:
        # Reference decks like C1 pair pure-black bold headings with sleek medium-gray body ink (--muted)
        # while keeping bold key terms crisp in --text.
        rules.extend([
            ".content>ul>li,.content>ol>li,.content>p,.content .caption{color:var(--muted)}",
            ".content strong,.content b,.content h2,ul.cards>li>.head{color:var(--text)}",
        ])
    if card_style == "dashed" or dashed_cards:
        rules.append(
            "ul.cards>li{border:3px dashed var(--primary);border-top:3px dashed var(--primary);"
            "background:var(--primary-soft);border-radius:18px;text-align:center}"
        )
        rules.append("ul.cards>li>.head{color:var(--text)}")
        rules.append("ul.cards>li ul.sub,ul.cards>li ul.sub li{text-align:left}")
    elif card_style == "left_bar":
        rules.append(
            f"ul.cards>li{{border-top:none;border-left:7px solid {callout_border};background:{callout_bg};border-radius:12px}}"
        )
    elif card_style == "filled":
        rules.append(
            "ul.cards>li{border-top:none;background:var(--primary);color:var(--background);border-radius:14px}"
        )
        rules.append("ul.cards>li>.head,ul.cards>li ul.sub li{color:var(--background)}")
    else:
        rules.append(
            f"ul.cards>li{{border-top:5px solid {callout_border};background:var(--primary-soft);border-radius:12px}}"
        )
    if cover_solid:
        rules.extend([
            ".cover{background:var(--primary);color:var(--background);padding:0 72px;justify-content:center}",
            ".cover-logo{position:absolute;top:40px;left:68px;max-height:92px;max-width:300px;margin:0}",
            ".cover h1{color:var(--background);font-size:2.45em;font-weight:700;margin-top:40px}",
            ".cover .rule{display:none}",
            ".cover .subtitle{color:var(--background);font-size:1.3em;margin-top:18px}",
            ".pageno.cover-pageno,.foot-course.cover-pageno{color:var(--background)}",
        ])
    else:
        rules.extend([
            ".cover{background:var(--background);color:var(--text);border-top:16px solid var(--primary);padding:0 72px}",
            ".cover h1{color:var(--primary);font-size:2.4em}",
            ".cover .subtitle{color:var(--text)}",
        ])
    return "\n".join(rules) + "\n"


def extract_from_pdf(
    pdf_path: Path,
    sample_pages: int = 12,
    *,
    logo_query: str = "",
    web_logo_fallback: bool = True,
) -> ExtractedStyle:
    """Deterministically extract brand colours, cover & content logos, logo placement, font, footer,
    and layout chrome CSS from a lecturer's reference PDF deck.

    Extracted logos are automatically trimmed and background-keyed for full sharpness; if a PDF logo
    is missing or severely low-resolution (or `logo_query` is provided), an official high-res logo
    can be fetched online as a fallback.
    """
    brand_votes: Counter[str] = Counter()
    body_ink: Counter[str] = Counter()
    title_ink: Counter[str] = Counter()
    title_sizes: Counter[int] = Counter()
    body_sizes: Counter[int] = Counter()
    font_votes: Counter[str] = Counter()
    logo_hits: dict[tuple[int, str], list[pymupdf.Rect]] = {}
    cover_logo_png: bytes | None = None
    content_logo_png: bytes | None = None
    logo_corner = ""
    institution_lines: list[str] = []

    cover_solid = False
    top_strip_px = 10
    long_rule = False
    dashed_cards = False
    has_course_footer = False

    with pymupdf.open(pdf_path) as doc:
        n = min(len(doc), sample_pages)
        for p_idx in range(n):
            page = doc[p_idx]
            pr = page.rect
            pw, ph = max(pr.width, 1.0), max(pr.height, 1.0)

            # 1. Inspect vector drawings for brand fills, top strips, underline rules, and dashed boxes.
            for d in page.get_drawings():
                rect = pymupdf.Rect(d["rect"])
                area_share = rect.get_area() / (pw * ph)
                fill = d.get("fill")
                stroke = d.get("color")
                if fill and len(fill) >= 3:
                    hx = _rgb_to_hex(fill)
                    if not _is_neutral(hx) and _saturation(hx) >= 0.25:
                        weight = 40 if (p_idx == 0 and area_share >= 0.5) else (25 if rect.height <= 0.04 * ph and rect.width >= 0.8 * pw else 5)
                        brand_votes[hx] += weight
                        if p_idx == 0 and area_share >= 0.5:
                            cover_solid = True
                        if p_idx > 0 and rect.y0 <= 0.04 * ph and rect.height <= 0.04 * ph and rect.width >= 0.8 * pw:
                            top_strip_px = max(6, min(18, round(rect.height / ph * 720)))
                    if p_idx > 0 and rect.y0 <= 0.25 * ph and rect.height <= 0.02 * ph and 0.35 * pw <= rect.width <= 0.85 * pw:
                        long_rule = True
                if stroke and len(stroke) >= 3:
                    hx = _rgb_to_hex(stroke)
                    if not _is_neutral(hx) and _saturation(hx) >= 0.25:
                        brand_votes[hx] += 3
                    if p_idx > 0 and rect.y0 <= 0.25 * ph and rect.height <= 0.02 * ph and 0.35 * pw <= rect.width <= 0.85 * pw:
                        long_rule = True
                    dashes = str(d.get("dashes") or "")
                    if p_idx > 0 and "[" in dashes and "[]" not in dashes and 0.04 <= area_share <= 0.25:
                        dashed_cards = True

            # 2. Inspect text spans for heading vs body ink, font family, and footer text.
            for block in page.get_text("dict").get("blocks", ()):
                for line in block.get("lines", ()):
                    lb = pymupdf.Rect(line["bbox"])
                    line_txt = " ".join(s.get("text", "").strip() for s in line.get("spans", ()) if s.get("text", "").strip())
                    if line_txt and (p_idx == 0 or lb.y0 >= 0.85 * ph):
                        institution_lines.append(line_txt)
                    for span in line.get("spans", ()):
                        txt = span.get("text", "").strip()
                        if not txt:
                            continue
                        font_votes[span.get("font", "")] += len(txt)
                        hx = _int_to_hex(int(span.get("color", 0)))
                        size = float(span.get("size", 12))
                        if p_idx > 0:
                            scaled_px = round(size * 720.0 / ph)
                            if lb.y0 <= 0.22 * ph and size >= 16:
                                title_ink[hx] += len(txt)
                                title_sizes[scaled_px] += len(txt)
                            elif lb.y0 >= 0.88 * ph and lb.x0 <= 0.45 * pw and len(txt) >= 6:
                                has_course_footer = True
                            elif 0.20 * ph <= lb.y0 <= 0.85 * ph and _luminance(hx) <= 0.65:
                                body_ink[hx] += len(txt)
                                if 14 <= scaled_px <= 36:
                                    body_sizes[scaled_px] += len(txt)

            # 3. Detect corner logos (cover page 1 separately, repeated logo across content pages 2..N).
            for info in page.get_images(full=True):
                xref = int(info[0])
                for r in page.get_image_rects(xref):
                    area_share = r.get_area() / (pw * ph)
                    if not (0.004 <= area_share <= 0.14):
                        continue
                    corner = _corner_of(r, pr)
                    if corner == "center":
                        continue
                    if p_idx == 0 and cover_logo_png is None and corner in ("top_left", "top_right"):
                        cover_logo_png = _extract_image_png(doc, xref)
                    elif p_idx > 0:
                        logo_hits.setdefault((xref, corner), []).append(r)

        # Pick the most-repeated corner image on content slides as the content logo.
        if logo_hits:
            best_key, rects = max(logo_hits.items(), key=lambda kv: len(kv[1]))
            if len(rects) >= 2 or (n <= 2 and len(rects) >= 1):
                content_logo_png = _extract_image_png(doc, best_key[0])
                logo_corner = best_key[1]

    # Clean/trim extracted logos to eliminate solid background padding & keep full crisp resolution.
    if content_logo_png:
        content_logo_png = _clean_logo_png(content_logo_png, for_dark_cover=False)
    if cover_logo_png:
        cover_logo_png = _clean_logo_png(cover_logo_png, for_dark_cover=cover_solid)

    # Optional online official logo fallback when explicitly requested or when extracted logo is badly low-res.
    logo_source = "pdf"
    explicit_query = logo_query.strip()
    need_online = bool(explicit_query) or (
        web_logo_fallback and _logo_is_low_res(content_logo_png) and _logo_is_low_res(cover_logo_png)
    )
    if need_online:
        query = explicit_query or _detect_institution_name(institution_lines)
        fetched = search_official_logo_online(query) if query else None
        if fetched:
            content_logo_png = fetched
            cover_logo_png = _make_white_logo_png(fetched) if cover_solid else fetched
            logo_source = f"web:{query}"
            if not logo_corner:
                logo_corner = "top_right"

    # If the cover is dark solid and the cover logo is missing or much lower-res than the content logo,
    # synthesize a crisp pure-white cover logo from the high-res content logo's alpha channel.
    if cover_solid and content_logo_png:
        if cover_logo_png is None or (_logo_is_low_res(cover_logo_png) and not _logo_is_low_res(content_logo_png)):
            cover_logo_png = _make_white_logo_png(content_logo_png)

    # Resolve 4-colour theme palette [primary, accent, text, background].
    primary = brand_votes.most_common(1)[0][0] if brand_votes else "#0b6e85"
    # Secondary accent: only use another brand colour if it repeats heavily across slides (>= 25% of primary
    # votes, avoiding one-off diagram colours like a purple chart bubble); otherwise derive a clean tint.
    primary_votes = brand_votes[primary] if brand_votes else 0
    accent = next(
        (hx for hx, cnt in brand_votes.most_common(6)
         if hx != primary and cnt >= max(20, primary_votes * 0.25)
         and sum(abs(a - b) for a, b in zip(_hex_rgb(hx), _hex_rgb(primary))) >= 90),
        _lighten(primary, 0.28),
    )
    # Keep dark title detection accurate from heading ink on content slides.
    top_title = title_ink.most_common(1)[0][0] if title_ink else "#000000"
    dark_title = _is_neutral(top_title) and _luminance(top_title) <= 0.35
    top_body = body_ink.most_common(1)[0][0] if body_ink else "#222222"
    gray_body = dark_title and _is_neutral(top_body) and 0.22 <= _luminance(top_body) <= 0.55
    # Body text ink: crisp high-contrast dark ink (use pure dark heading ink when pairing black headings + gray body).
    text = (
        top_title if (gray_body and _luminance(top_title) <= 0.18)
        else next((hx for hx, _ in body_ink.most_common(4) if _luminance(hx) <= 0.25), "#222222")
    )
    title_px = max(34, min(46, title_sizes.most_common(1)[0][0])) if title_sizes else 40
    body_px = max(20, min(26, round((body_sizes.most_common(1)[0][0] if body_sizes else 26) * 0.85)))
    background = "#ffffff"

    if content_logo_png and logo_corner == "top_right":
        logo_place = "cover_top_right" if (cover_logo_png or content_logo_png) else "top_right"
    elif content_logo_png and logo_corner in ("bottom_left", "bottom_right"):
        logo_place = "cover_footer"
    elif cover_logo_png:
        logo_place = "cover"
    else:
        logo_place = "none"

    matched_font = _map_font(font_votes)
    vivid_accent = (
        accent != primary
        and not _is_neutral(accent)
        and _saturation(accent) >= 0.30
        and sum(abs(a - b) for a, b in zip(_hex_rgb(accent), _hex_rgb(primary))) >= 95
    )
    details = {
        "font": matched_font,
        "vivid_accent": vivid_accent,
        "top_strip_px": top_strip_px,
        "dark_title": dark_title,
        "gray_body": gray_body,
        "title_px": title_px,
        "body_px": body_px,
        "long_rule": long_rule,
        "dashed_cards": dashed_cards,
        "cover_solid": cover_solid,
        "logo_corner": logo_corner,
        "has_cover_logo": cover_logo_png is not None,
        "has_content_logo": content_logo_png is not None,
        "logo_source": logo_source,
        "detected_pdf_font": font_votes.most_common(1)[0][0] if font_votes else "",
    }
    css = build_style_css(details)
    desc = (
        f"Extracted from {pdf_path.name}: {primary.upper()} primary, {matched_font} font, "
        + ("top-right logo, " if "top_right" in logo_place else "")
        + ("black headings + gray body" if gray_body else ("dark headings with long underline" if dark_title and long_rule else "matching course chrome"))
        + "."
    )
    return ExtractedStyle(
        colors=[primary, accent, text, background],
        font=matched_font,
        logo_place=logo_place,
        footer="course" if has_course_footer else "number",
        content_logo_png=content_logo_png or cover_logo_png,
        cover_logo_png=cover_logo_png,
        css=css,
        description=desc[:200],
        details=details,
    )


def extract_from_pptx(
    pptx_path: Path,
    sample_slides: int = 12,
    *,
    logo_query: str = "",
    web_logo_fallback: bool = True,
) -> ExtractedStyle:
    """Extract brand theme colours, exact Office font, heading/body sizes & inks, dashed/solid
    card chrome, and cover/content logos directly from a PowerPoint (.pptx) OpenXML file."""
    import xml.etree.ElementTree as ET
    import zipfile
    from pptx import Presentation
    from pptx.enum.dml import MSO_FILL, MSO_LINE_DASH_STYLE
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    brand_votes: Counter[str] = Counter()
    body_ink: Counter[str] = Counter()
    title_ink: Counter[str] = Counter()
    title_sizes: Counter[int] = Counter()
    body_sizes: Counter[int] = Counter()
    font_votes: Counter[str] = Counter()
    institution_lines: list[str] = []

    # 1. Read PowerPoint theme XML (ppt/theme/theme1.xml) for exact colour scheme & default fonts.
    theme_accents: list[str] = []
    scheme_map: dict[str, str] = {}
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            for name in sorted(zf.namelist()):
                if name.startswith("ppt/theme/theme") and name.endswith(".xml"):
                    root = ET.fromstring(zf.read(name))
                    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
                    for clr in root.findall(".//a:clrScheme/*", ns):
                        tag = clr.tag.split("}")[-1]
                        srgb = clr.find("a:srgbClr", ns)
                        sysclr = clr.find("a:sysClr", ns)
                        val = (
                            srgb.attrib.get("val") if srgb is not None
                            else (sysclr.attrib.get("lastClr") if sysclr is not None else None)
                        )
                        if val and len(val) == 6:
                            hx = f"#{val.lower()}"
                            scheme_map[tag] = hx
                            if tag.startswith("accent"):
                                theme_accents.append(hx)
                                if tag == "accent1":
                                    brand_votes[hx] += 40
                    for tag in ("a:majorFont", "a:minorFont"):
                        lat = root.find(f".//{tag}/a:latin", ns)
                        if lat is not None and lat.attrib.get("typeface"):
                            font_votes[lat.attrib["typeface"]] += 10
                    break
    except Exception:
        pass

    prs = Presentation(str(pptx_path))
    sw = max(float(prs.slide_width), 1.0)
    sh = max(float(prs.slide_height), 1.0)
    cover_solid = False
    top_strip_px = 10
    long_rule = False
    dashed_cards = False
    has_course_footer = False
    cover_logo_png: bytes | None = None
    content_logo_png: bytes | None = None
    logo_corner = ""
    logo_hits: dict[tuple[bytes, str], int] = Counter()

    def _rgb_hex(rgb) -> str | None:
        if rgb is None:
            return None
        return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"

    def _xml_fill_hex(el) -> str | None:
        """Resolve either literal <a:srgbClr> or theme <a:schemeClr> inside a solidFill element."""
        if el is None:
            return None
        a_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        sf = el.find(f".//{a_ns}solidFill")
        if sf is None:
            return None
        srgb = sf.find(f"{a_ns}srgbClr")
        if srgb is not None and srgb.attrib.get("val"):
            return f"#{srgb.attrib['val'].lower()}"
        sch = sf.find(f"{a_ns}schemeClr")
        if sch is not None and sch.attrib.get("val"):
            key = sch.attrib["val"]
            return scheme_map.get(key) or scheme_map.get({"tx1": "dk1", "bg1": "lt1", "tx2": "dk2", "bg2": "lt2"}.get(key, ""))
        return None

    for s_idx, slide in enumerate(list(prs.slides)[:sample_slides]):
        # Inspect slide & layout background fill (resolving both srgbClr and schemeClr, e.g. aub.pptx cover!).
        for bg_owner in (slide, slide.slide_layout):
            try:
                p_ns = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
                bg_el = bg_owner._element.find(f".//{p_ns}bg")
                hx = _xml_fill_hex(bg_el)
                if hx and not _is_neutral(hx) and _saturation(hx) >= 0.25:
                    brand_votes[hx] += 50 if s_idx == 0 else 10
                    if s_idx == 0:
                        cover_solid = True
                    break
            except Exception:
                pass

        shapes_to_scan = list(slide.shapes)
        # Also inspect slide layout & master shapes on content slides (PowerPoint templates often place
        # the repeated university logo, top strip, or cover fill on the Slide Layout / Slide Master).
        try:
            shapes_to_scan.extend(list(slide.slide_layout.shapes))
            if s_idx <= 1:
                shapes_to_scan.extend(list(slide.slide_layout.slide_master.shapes))
        except Exception:
            pass

        for shape in shapes_to_scan:
            left, top = float(shape.left or 0), float(shape.top or 0)
            w, h = float(shape.width or 0), float(shape.height or 0)
            area_share = (w * h) / (sw * sh)
            # Shape fills & lines (resolving both srgbClr and theme schemeClr)
            try:
                hx = _xml_fill_hex(shape._element)
                if hx and not _is_neutral(hx) and _saturation(hx) >= 0.25:
                    brand_votes[hx] += 40 if (s_idx == 0 and area_share >= 0.5) else 8
                    if s_idx == 0 and area_share >= 0.5:
                        cover_solid = True
                    if s_idx > 0 and top <= 0.04 * sh and h <= 0.04 * sh and w >= 0.8 * sw:
                        top_strip_px = max(6, min(18, round(h / sh * 720)))
                    if s_idx > 0 and top <= 0.25 * sh and h <= 0.02 * sh and 0.35 * sw <= w <= 0.85 * sw:
                        long_rule = True
                if s_idx > 0 and shape.shape_type == MSO_SHAPE_TYPE.LINE and top <= 0.25 * sh and w >= 0.35 * sw:
                    long_rule = True
            except Exception:
                pass
            try:
                if shape.line and shape.line.dash_style in (
                    MSO_LINE_DASH_STYLE.DASH, MSO_LINE_DASH_STYLE.ROUND_DOT, MSO_LINE_DASH_STYLE.SQUARE_DOT,
                    MSO_LINE_DASH_STYLE.LONG_DASH,
                ):
                    if 0.03 <= area_share <= 0.45:
                        dashed_cards = True
            except Exception:
                pass
            # Pictures -> corner logo detection
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE and 0.004 <= area_share <= 0.16:
                cx, cy = (left + w / 2) / sw, (top + h / 2) / sh
                corner = (
                    "top_right" if (cy <= 0.28 and cx >= 0.62) else
                    "top_left" if (cy <= 0.28 and cx <= 0.38) else
                    "bottom_left" if (cy >= 0.72 and cx <= 0.45) else
                    "bottom_right" if (cy >= 0.72 and cx >= 0.55) else "center"
                )
                if corner != "center":
                    try:
                        blob = shape.image.blob
                        im = Image.open(io.BytesIO(blob)).convert("RGBA")
                        buf = io.BytesIO()
                        im.save(buf, format="PNG")
                        png = buf.getvalue()
                        if s_idx == 0 and cover_logo_png is None and corner in ("top_left", "top_right"):
                            cover_logo_png = png
                        elif s_idx > 0:
                            logo_hits[(png, corner)] += 1
                    except Exception:
                        pass
            # Text runs -> font family, title/body sizes & ink
            if shape.has_text_frame:
                txt_all = shape.text_frame.text.strip()
                if txt_all and (s_idx == 0 or top >= 0.85 * sh):
                    institution_lines.append(txt_all)
                if s_idx > 0 and top >= 0.86 * sh and left <= 0.45 * sw and len(txt_all) >= 6:
                    has_course_footer = True
                for para in shape.text_frame.paragraphs:
                    for run in para.runs:
                        rt = run.text.strip()
                        if not rt:
                            continue
                        if run.font.name:
                            font_votes[run.font.name] += len(rt)
                        hx = None
                        try:
                            if run.font.color and run.font.color.rgb:
                                hx = _rgb_hex(run.font.color.rgb)
                        except Exception:
                            pass
                        pt = float(run.font.size.pt) if run.font.size else 18.0
                        if s_idx > 0:
                            scaled_px = round(pt * 720.0 / (sh / 12700.0))
                            if top <= 0.22 * sh and pt >= 16:
                                if hx:
                                    title_ink[hx] += len(rt)
                                title_sizes[scaled_px] += len(rt)
                            elif 0.20 * sh <= top <= 0.85 * sh:
                                if hx and _luminance(hx) <= 0.65:
                                    body_ink[hx] += len(rt)
                                if 14 <= scaled_px <= 36:
                                    body_sizes[scaled_px] += len(rt)

    if logo_hits:
        (best_png, best_corner), cnt = logo_hits.most_common(1)[0]
        if cnt >= 2 or len(prs.slides) <= 2:
            content_logo_png = best_png
            logo_corner = best_corner

    if content_logo_png:
        content_logo_png = _clean_logo_png(content_logo_png, for_dark_cover=False)
    if cover_logo_png:
        cover_logo_png = _clean_logo_png(cover_logo_png, for_dark_cover=cover_solid)

    logo_source = "pptx"
    explicit_query = logo_query.strip()
    need_online = bool(explicit_query) or (
        web_logo_fallback and _logo_is_low_res(content_logo_png) and _logo_is_low_res(cover_logo_png)
    )
    if need_online:
        query = explicit_query or _detect_institution_name(institution_lines)
        fetched = search_official_logo_online(query) if query else None
        if fetched:
            content_logo_png = fetched
            cover_logo_png = _make_white_logo_png(fetched) if cover_solid else fetched
            logo_source = f"web:{query}"
            if not logo_corner:
                logo_corner = "top_right"
    if cover_solid and content_logo_png:
        if cover_logo_png is None or (_logo_is_low_res(cover_logo_png) and not _logo_is_low_res(content_logo_png)):
            cover_logo_png = _make_white_logo_png(content_logo_png)

    primary = brand_votes.most_common(1)[0][0] if brand_votes else (theme_accents[0] if theme_accents else "#0b6e85")
    # Pick a high-contrast, vivid secondary brand colour from the PPTX theme (e.g. AUB Cedar Green #1e7b45)
    # so the web preview preserves the template's real secondary accent colour too.
    accent = next(
        (hx for hx in theme_accents[1:] if hx != primary and not _is_neutral(hx)
         and _saturation(hx) >= 0.30 and 0.12 <= _luminance(hx) <= 0.55
         and sum(abs(a - b) for a, b in zip(_hex_rgb(hx), _hex_rgb(primary))) >= 90),
        _lighten(primary, 0.28),
    )
    top_title = title_ink.most_common(1)[0][0] if title_ink else "#000000"
    dark_title = _is_neutral(top_title) and _luminance(top_title) <= 0.35
    top_body = body_ink.most_common(1)[0][0] if body_ink else "#222222"
    gray_body = dark_title and _is_neutral(top_body) and 0.22 <= _luminance(top_body) <= 0.55
    text = top_title if (gray_body and _luminance(top_title) <= 0.18) else next((hx for hx, _ in body_ink.most_common(4) if _luminance(hx) <= 0.25), "#222222")
    title_px = max(34, min(46, title_sizes.most_common(1)[0][0])) if title_sizes else 40
    body_px = max(20, min(26, round((body_sizes.most_common(1)[0][0] if body_sizes else 26) * 0.85)))
    matched_font = _map_font(font_votes)

    if content_logo_png and logo_corner == "top_right":
        logo_place = "cover_top_right"
    elif content_logo_png and logo_corner in ("bottom_left", "bottom_right"):
        logo_place = "cover_footer"
    elif cover_logo_png:
        logo_place = "cover"
    else:
        logo_place = "none"

    vivid_accent = (
        accent != primary
        and not _is_neutral(accent)
        and _saturation(accent) >= 0.30
        and sum(abs(a - b) for a, b in zip(_hex_rgb(accent), _hex_rgb(primary))) >= 95
    )
    details = {
        "font": matched_font,
        "vivid_accent": vivid_accent,
        "top_strip_px": top_strip_px,
        "dark_title": dark_title,
        "gray_body": gray_body,
        "title_px": title_px,
        "body_px": body_px,
        "long_rule": long_rule,
        "dashed_cards": dashed_cards,
        "cover_solid": cover_solid,
        "logo_corner": logo_corner,
        "has_cover_logo": cover_logo_png is not None,
        "has_content_logo": content_logo_png is not None,
        "logo_source": logo_source,
        "source_format": "pptx",
    }
    css = build_style_css(details)
    return ExtractedStyle(
        colors=[primary, accent, text, "#ffffff"],
        font=matched_font,
        logo_place=logo_place,
        footer="course" if has_course_footer else "number",
        content_logo_png=content_logo_png or cover_logo_png,
        cover_logo_png=cover_logo_png,
        css=css,
        description=f"Extracted from {pptx_path.name}: {primary.upper()} primary, {matched_font} font."[:200],
        details=details,
    )


_HEX_RE = re.compile(r"^#[0-9a-f]{6}$", re.I)


def clean_style_guide(text: str, limit: int = 420) -> str:
    """Sanitize an extracted lecturer writing-style guide into clean, safe plain sentences."""
    cleaned = re.sub(r"[<>{}`\[\]]", " ", str(text or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:limit].strip()


def _sample_deck_for_llm(path: Path, max_slides: int = 5) -> tuple[list[bytes], list[str]]:
    """Collect up to `max_slides` rendered slide PNGs (when PDF) and sample slide text snippets."""
    images: list[bytes] = []
    snippets: list[str] = []
    if path.suffix.lower() == ".pptx":
        from pptx import Presentation

        prs = Presentation(str(path))
        slides = list(prs.slides)
        picks = [0, 1, 2, min(len(slides) - 1, 5), min(len(slides) - 1, 9)] if slides else []
        seen: set[int] = set()
        for idx in picks:
            if idx in seen or idx >= len(slides):
                continue
            seen.add(idx)
            sl = slides[idx]
            lines = []
            for sh in sl.shapes:
                if sh.has_text_frame:
                    t = " ".join(sh.text_frame.text.split())
                    if t:
                        lines.append(t[:140])
            if lines:
                snippets.append(f"Slide {idx + 1} (layout={sl.slide_layout.name}): " + " | ".join(lines[:6]))
            if len(snippets) >= max_slides:
                break
        return images, snippets

    with pymupdf.open(path) as doc:
        n = len(doc)
        if n == 0:
            return images, snippets
        step = max(1, n // max_slides) if n > max_slides else 1
        indices = sorted({0, *range(1, min(n, max_slides * step), step)})[:max_slides]
        for idx in indices:
            page = doc[idx]
            try:
                images.append(page.get_pixmap(dpi=85).tobytes("png"))
            except Exception:
                pass
            lines = [ln.strip()[:140] for ln in page.get_text("text").splitlines() if ln.strip()]
            if lines:
                snippets.append(f"Slide {idx + 1}: " + " | ".join(lines[:7]))
    return images, snippets


def _fallback_style_guide(snippets: list[str], details: dict[str, Any]) -> str:
    """Deterministic writing-style summary when no live LLM is available."""
    parts = []
    if details.get("dashed_cards"):
        parts.append("Group key concepts into short, scannable cards.")
    if details.get("gray_body") and details.get("dark_title"):
        parts.append("Keep titles bold and concise, with clean structured body points and bold key terms.")
    avg_len = 0
    lines = [seg for s in snippets for seg in s.split(" | ")[1:] if seg]
    if lines:
        avg_len = round(sum(len(l.split()) for l in lines) / len(lines))
    if 0 < avg_len <= 10:
        parts.append("Use short, punchy presenter phrases (under 10 words per bullet).")
    elif avg_len > 10:
        parts.append("Use clear, complete academic bullet statements with key concepts highlighted.")
    return clean_style_guide(" ".join(parts))


def enrich_with_llm(
    style: ExtractedStyle,
    path: Path,
    llm_provider: dict | None = None,
    llm_model: str = "",
) -> ExtractedStyle:
    """Use the configured multimodal LLM to inspect sample rendered slides + text from the reference
    deck and refine both visual accents (e.g. secondary green/gold highlights, card style, font)
    and the lecturer's writing/wording style guide."""
    images, snippets = _sample_deck_for_llm(path)
    style.style_guide = _fallback_style_guide(snippets, style.details)
    if not llm_provider or not llm_model or llm_provider.get("type") == "mock":
        return style

    from . import llm as llm_mod

    allowed_fonts = ", ".join(font_tools.ALL_FONTS)
    system = (
        "You are a presentation design and writing-style analyst. Inspect the lecturer's sample slides "
        "and text, then reply with STRICT JSON only (no markdown fences) capturing BOTH visual design "
        "and how the lecturer writes their slides:\n"
        "{\n"
        '  "secondary_accent": "#rrggbb or empty string (ONLY if a real secondary brand colour like green/gold/navy appears in bars, badges, callouts, or highlights — ignore photo/diagram colours)",\n'
        f'  "font": "exact closest font from [{allowed_fonts}]",\n'
        '  "card_style": "dashed | top_bar | left_bar | filled",\n'
        '  "dark_title": true,\n'
        '  "gray_body": false,\n'
        '  "cover_solid": true,\n'
        '  "writing_tone": "3-6 words describing tone, e.g. concise technical lecture notes",\n'
        '  "style_guide": "2-3 crisp sentences telling a slide writer how to match this lecturer\'s exact wording, bullet length, bold emphasis, section rhythm, and layout habits (max 350 chars)."\n'
        "}"
    )
    user_text = (
        f"Reference deck: {path.name}\n"
        f"Measured palette so far: primary={style.colors[0]}, accent={style.colors[1]}, text={style.colors[2]}\n"
        f"Measured font: {style.font} (raw: {style.details.get('detected_pdf_font') or style.font})\n"
        f"Measured chrome: cover_solid={style.details.get('cover_solid')}, dashed_cards={style.details.get('dashed_cards')}, "
        f"long_rule={style.details.get('long_rule')}, gray_body={style.details.get('gray_body')}\n\n"
        "Sample slide text:\n" + "\n".join(snippets[:5])
    )
    try:
        res = llm_mod.call_llm(
            llm_provider, llm_model, system, user_text, images,
            {"temperature": 0.1, "max_tokens": 900},
        )
        raw = (res.text or "").strip()
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            return style
        parsed = json.loads(m.group(0))
        if not isinstance(parsed, dict):
            return style

        details = dict(style.details)
        primary, accent, text_col, bg_col = style.colors

        # Optional secondary brand accent spotted by vision (e.g. green callout/badge on AUB deck).
        sec = str(parsed.get("secondary_accent") or "").strip().lower()
        if _HEX_RE.match(sec) and not _is_neutral(sec) and _saturation(sec) >= 0.28 and 0.10 <= _luminance(sec) <= 0.58:
            if sum(abs(a - b) for a, b in zip(_hex_rgb(sec), _hex_rgb(primary))) >= 90:
                accent = sec
                details["vivid_accent"] = True

        # Confirm/refine font only if the PDF didn't already give an exact Office font match or LLM chose a valid one.
        llm_font = str(parsed.get("font") or "").strip()
        if llm_font in font_tools.ALL_FONTS and (style.font == "Inter" or not details.get("detected_pdf_font")):
            style.font = llm_font
            details["font"] = llm_font

        card_style = str(parsed.get("card_style") or "").strip().lower()
        if card_style in ("dashed", "top_bar", "left_bar", "filled"):
            details["card_style"] = card_style
            if card_style == "dashed":
                details["dashed_cards"] = True

        for flag in ("dark_title", "gray_body", "cover_solid"):
            if isinstance(parsed.get(flag), bool):
                details[flag] = parsed[flag]

        guide = clean_style_guide(str(parsed.get("style_guide") or ""))
        tone = clean_style_guide(str(parsed.get("writing_tone") or ""), limit=80)
        if guide:
            style.style_guide = guide
        if tone:
            details["writing_tone"] = tone
        details["llm_analyzed"] = True

        style.colors = [primary, accent, text_col, bg_col]
        style.details = details
        style.css = build_style_css(details)
        if tone:
            style.description = (
                f"Extracted from {path.name}: {primary.upper()} / {accent.upper()}, {style.font}, {tone}."
            )[:200]
    except Exception:
        pass
    return style


def extract_from_file(
    path: Path,
    *,
    logo_query: str = "",
    web_logo_fallback: bool = True,
    llm_provider: dict | None = None,
    llm_model: str = "",
) -> ExtractedStyle:
    """Dispatch reference-deck style extraction for PDF or PowerPoint (.pptx), optionally enriched
    with multimodal LLM visual & writing-voice analysis."""
    style = (
        extract_from_pptx(path, logo_query=logo_query, web_logo_fallback=web_logo_fallback)
        if path.suffix.lower() == ".pptx"
        else extract_from_pdf(path, logo_query=logo_query, web_logo_fallback=web_logo_fallback)
    )
    return enrich_with_llm(style, path, llm_provider=llm_provider, llm_model=llm_model)
