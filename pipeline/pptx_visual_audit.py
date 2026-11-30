"""Phase 2 Final — Layer C Final Rendered PPTX Auditor.

Inspects the ACTUAL downloadable .pptx package (not just HTML or JSON!) for:
1. Unintended bounding-box overlaps between text shapes and picture/equation shapes
2. Raw LaTeX / corrupted math-font / PUA tokens in actual PowerPoint text runs
3. Empty slides in the exported presentation
4. Cross-document footer / metadata contamination in the exported presentation
5. Generic placeholder diagram labels ('Key Function', 'Functional Result', 'Main Concept')
"""
from __future__ import annotations

import io
import re
from typing import Any

from pptx import Presentation

from . import board_math

_PUA_RE = re.compile(r"[\uf000-\uf8ff\ufffd]")
_PLACEHOLDER_RE = re.compile(r"\b(?:Key Function|Functional Result|Main Concept|Important Process)\b")


def _rect(shape) -> tuple[int, int, int, int] | None:
    try:
        l, t, w, h = int(shape.left), int(shape.top), int(shape.width), int(shape.height)
        if w <= 0 or h <= 0:
            return None
        return (l, t, l + w, t + h)
    except Exception:
        return None


def _overlap_ratio(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter = (ix2 - ix1) * (iy2 - iy1)
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    smaller = min(area_a, area_b)
    return inter / smaller if smaller > 0 else 0.0


def audit_pptx_artifact(
    pptx_bytes: bytes,
    *,
    deck_name: str = "",
    expected_footer: str | None = None,
) -> dict[str, Any]:
    """Layer C audit of the actual downloadable PPTX file."""
    prs = Presentation(io.BytesIO(pptx_bytes))
    slide_w = int(prs.slide_width or 12192000)
    slide_h = int(prs.slide_height or 6858000)

    issues: list[dict[str, Any]] = []
    per_slide: list[dict[str, Any]] = []

    for s_idx, slide in enumerate(prs.slides, start=1):
        text_boxes: list[tuple[tuple[int, int, int, int], str]] = []
        pic_boxes: list[tuple[tuple[int, int, int, int], str]] = []
        all_text_parts: list[str] = []

        for sh in slide.shapes:
            r = _rect(sh)
            if r is None:
                continue
            # Ignore full-slide background rectangles or thin divider bars (< 10pt tall)
            sh_w, sh_h = r[2] - r[0], r[3] - r[1]
            is_bg = sh_w > slide_w * 0.9 and sh_h > slide_h * 0.85
            is_rule = sh_h < 90000 or sh_w < 90000

            if sh.shape_type == 13:  # PICTURE
                if not is_bg:
                    pic_boxes.append((r, sh.name or "picture"))
            elif sh.has_text_frame:
                txt = (sh.text_frame.text or "").strip()
                if txt:
                    all_text_parts.append(txt)
                    # Only track actual content text boxes (skip decorative background fills & footer bar)
                    is_footer = r[1] > slide_h * 0.91
                    if not is_bg and not is_rule and not is_footer:
                        text_boxes.append((r, txt[:80]))

        slide_blob = "\n".join(all_text_parts)
        s_issues: list[dict[str, Any]] = []

        # 1. Empty slide check
        if not slide_blob.strip() and not pic_boxes:
            s_issues.append({
                "slide": s_idx,
                "kind": "pptx_empty_slide",
                "severity": "critical",
                "detail": f"Exported PPTX slide {s_idx} has no text or pictures.",
            })

        # 2. Raw LaTeX or corrupted PUA symbols in actual PowerPoint text runs
        leaks = board_math.detect_raw_math_syntax(f"<p>{slide_blob}</p>")
        if leaks:
            s_issues.append({
                "slide": s_idx,
                "kind": "pptx_raw_latex_leak",
                "severity": "critical",
                "detail": f"Exported PPTX slide {s_idx} contains raw math syntax: {leaks[:5]}",
            })
        if _PUA_RE.search(slide_blob):
            s_issues.append({
                "slide": s_idx,
                "kind": "pptx_corrupted_symbols",
                "severity": "critical",
                "detail": f"Exported PPTX slide {s_idx} contains corrupted/PUA characters.",
            })
        if _PLACEHOLDER_RE.search(slide_blob):
            s_issues.append({
                "slide": s_idx,
                "kind": "pptx_placeholder_diagram",
                "severity": "critical",
                "detail": f"Exported PPTX slide {s_idx} contains generic placeholder text.",
            })

        # 3. Text-vs-Picture bounding-box collision check (catches floating equation PNG overlaps!)
        for tb, t_prev in text_boxes:
            for pb, p_name in pic_boxes:
                ov = _overlap_ratio(tb, pb)
                if ov >= 0.25:
                    s_issues.append({
                        "slide": s_idx,
                        "kind": "pptx_text_picture_overlap",
                        "severity": "critical",
                        "detail": f"Exported PPTX slide {s_idx}: picture {p_name!r} overlaps text {t_prev[:40]!r} by {ov:.0%}.",
                    })
                    break

        # 4. Cross-document footer contamination check in actual PPTX (compare against body text ONLY, never against footer itself!)
        body_only_blob = " ".join(t for _, t in text_boxes)
        if expected_footer == "" and deck_name:
            for sh in slide.shapes:
                r = _rect(sh)
                if r and r[1] > slide_h * 0.91 and sh.has_text_frame:
                    ft = (sh.text_frame.text or "").strip()
                    if ft and not re.fullmatch(r"\d+\s*/\s*\d+", ft):
                        ft_toks = [t for t in re.findall(r"[a-z]{4,}", ft.casefold()) if t not in {"slide", "page"}]
                        if ft_toks and not any(tok in (deck_name + " " + body_only_blob).casefold() for tok in ft_toks):
                            s_issues.append({
                                "slide": s_idx,
                                "kind": "pptx_metadata_contamination",
                                "severity": "critical",
                                "detail": f"Exported PPTX slide {s_idx} has unexpected footer {ft!r} unrelated to {deck_name!r}.",
                            })

        issues.extend(s_issues)
        per_slide.append({
            "slide": s_idx,
            "text_boxes": len(text_boxes),
            "pictures": len(pic_boxes),
            "char_count": len(slide_blob),
            "issues_count": len(s_issues),
        })

    critical = [i for i in issues if i["severity"] == "critical"]
    return {
        "layer": "C_rendered_pptx",
        "slides_audited": len(prs.slides),
        "passed": len(critical) == 0,
        "critical_issues": critical,
        "per_slide": per_slide,
    }
