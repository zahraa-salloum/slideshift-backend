"""Phase 2.4 — Independent Multimodal Quality Reviewer & Bounded Automatic Repair.

Evaluates ACTUAL rendered slide HTML/PNGs against the original source PDF pages using:
1. Deterministic rendered-slide checks (raw LaTeX/delimiters, empty/title-less slides,
   broken symbols, missing figures, layout clipping/overflow, off-topic visuals).
2. An independent multimodal LLM reviewer (separate prompt & role — never trusts the
   generator's self-assessment) comparing source PDF page PNGs with rendered slide PNGs.
3. Bounded automatic repair (max 3 attempts per failing slide), regenerating only the
   affected slide with explicit defect context, re-rendering, re-validating, and checking
   for regressions. Unresolved critical failures mark `needs_review=True` and surface
   actionable error details instead of silently delivering degraded output.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from . import board_math, replies
from .schemas import Deck, SlideIR

MAX_REPAIR_ATTEMPTS = 3

REVIEWER_SYSTEM = """You are an independent scientific and visual quality reviewer for educational slides.
You are given pairs of images: for each slide number, FIRST the original source PDF page, SECOND the generated rendered slide.
Do NOT trust or rationalize the generator's output. Inspect the rendered slide critically and report ONLY genuine defects.

Check for:
- missing_essential_info: key equations, derivations, definitions, or data from the source page were omitted or replaced with generic filler
- scientific_or_math_error: wrong equation, wrong sign/variable/exponent, or wrong scientific claim
- raw_latex_or_broken_symbols: visible raw LaTeX like \\(...\\), $...$, \\delta, \\frac, K^+, or garbled characters
- misleading_illustration: a diagram/figure that does not match the slide topic (e.g. lung diagram on an ion channel slide)
- clipping_or_overlap: text cut off, overlapping elements, or unreadable tiny text
- inappropriate_layout: empty/blank slide or layout that hides content

Return ONLY valid JSON:
{
  "reviews": [
    {
      "slide": <int>,
      "verdict": "pass" | "warning" | "critical",
      "issues": [
        {
          "kind": "<one of the kinds above>",
          "severity": "critical" | "warning",
          "detail": "<specific concise description>",
          "repair_strategy": "regenerate_multimodal" | "fix_math_syntax" | "drop_misleading_visual" | "fix_layout"
        }
      ]
    }
  ]
}"""


_MANGLED_MATHML_RE = re.compile(
    r"<msub>\s*<mi>\s*(?:e</mi>\s*<mi>\s*ta|m</mi>\s*<mi>\s*[LV]|b</mi>\s*<mi>\s*pm|"
    r"C</mi>\s*<mi>\s*O|H</mi>\s*<mi>\s*R|M</mi>\s*<mi>\s*AP|T</mi>\s*<mi>\s*PR)\s*</mi>\s*</msub>",
    re.IGNORECASE,
)
_BROKEN_LN_FRAC_RE = re.compile(
    r"<mfrac>\s*<mrow>[^<]*(?:<m[io]>[^<]*</m[io]>\s*)*<m[io]>\s*ln\s*</m[io]>.*?</mrow>",
    re.DOTALL | re.IGNORECASE,
)
_PLACEHOLDER_SVG_RE = re.compile(r"\b(?:Key Function|Functional Result)\b")


def deterministic_rendered_checks(
    results: list[dict[str, Any]],
    deck: Deck,
    run_dir: Path | None,
    *,
    footer_text: str = "",
    subject_profile: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Run deterministic checks against the ACTUAL rendered HTML of each slide."""
    by_num = {s.number: s for s in deck.slides}
    issues: list[dict[str, Any]] = []

    # 0. Cross-document footer/metadata contamination check
    ft = (footer_text or "").strip()
    if ft:
        deck_ctx = (" ".join([deck.name or ""] + [s.title or "" for s in deck.slides] + [
            " ".join(s.source_texts(False)[:5]) for s in deck.slides[:6]
        ])).casefold()
        ft_tokens = [t for t in re.findall(r"[a-z]{4,}", ft.casefold()) if t not in {"slide", "page", "course", "lecture", "chapter", "project", "unseen"}]
        if ft_tokens and not any(tok in deck_ctx for tok in ft_tokens):
            issues.append({
                "slide": 1,
                "kind": "metadata_contamination",
                "severity": "critical",
                "detail": f"Footer {ft!r} does not match current document {deck.name!r} (possible cross-job metadata contamination).",
                "repair_strategy": "fix_layout",
                "source": "deterministic",
            })

    # 0b. Obvious subject misclassification check (e.g. physics/math equations classified as humanities_research)
    subj = (subject_profile or {}).get("subject") or ""
    if subj == "humanities_research":
        all_txt = " ".join(" ".join(s.source_texts(False)) for s in deck.slides)
        if len(re.findall(r"(?:\b(?:sin|cos|tan|ln|log)\s*\(|m/s\^?2|\b(?:projectile|kinematics|thermodynamics|velocity|voltage|nernst|goldman|fick)\b|[∫∑∂∇])", all_txt, re.I)) >= 2:
            issues.append({
                "slide": 1,
                "kind": "wrong_subject_classification",
                "severity": "critical",
                "detail": f"STEM/Physics document {deck.name!r} was misclassified as 'humanities_research'.",
                "repair_strategy": "regenerate_multimodal",
                "source": "deterministic",
            })

    for entry in results:
        if entry.get("deleted"):
            continue
        snum = int(entry.get("slide") or 0)
        sp = entry.get("spec") or {}
        src = by_num.get(snum)

        # 1. Empty / titleless check
        title = str(sp.get("title") or "").strip()
        has_body = bool(
            str(sp.get("text") or "").strip()
            or str(sp.get("subtitle") or "").strip()
            or (sp.get("items") or [])
            or (sp.get("rows") or [])
            or (sp.get("figures") or [])
            or sp.get("left")
            or sp.get("right")
        )
        if not title and not has_body:
            issues.append({
                "slide": snum,
                "kind": "empty_slide",
                "severity": "critical",
                "detail": f"Slide {snum} rendered completely empty (no title or body content).",
                "repair_strategy": "regenerate_multimodal",
                "source": "deterministic",
            })
        elif not title and has_body:
            issues.append({
                "slide": snum,
                "kind": "inappropriate_layout",
                "severity": "warning",
                "detail": f"Slide {snum} has no slide title.",
                "repair_strategy": "regenerate_multimodal",
                "source": "deterministic",
            })

        # 2. Rendered HTML raw LaTeX, broken symbols, semantic math & placeholder diagram checks
        if run_dir is not None and snum:
            hp = run_dir / f"s{snum}_r1.html"
            if hp.is_file():
                html = hp.read_text(encoding="utf-8")
                leaks = board_math.detect_raw_math_syntax(html)
                if leaks:
                    issues.append({
                        "slide": snum,
                        "kind": "raw_latex_or_broken_symbols",
                        "severity": "critical",
                        "detail": f"Slide {snum} rendered raw math syntax in HTML: {leaks[:6]}",
                        "repair_strategy": "fix_math_syntax",
                        "source": "deterministic",
                    })
                if re.search(r"[\uf000-\uf8ff\ufffd]", html):
                    issues.append({
                        "slide": snum,
                        "kind": "raw_latex_or_broken_symbols",
                        "severity": "critical",
                        "detail": f"Slide {snum} rendered corrupted/PUA font characters in HTML.",
                        "repair_strategy": "regenerate_multimodal",
                        "source": "deterministic",
                    })
                if _MANGLED_MATHML_RE.search(html):
                    issues.append({
                        "slide": snum,
                        "kind": "scientific_or_math_error",
                        "severity": "critical",
                        "detail": f"Slide {snum} mangled Greek symbol, unit, or scientific abbreviation into a subscript in MathML.",
                        "repair_strategy": "fix_math_syntax",
                        "source": "deterministic",
                    })
                if _BROKEN_LN_FRAC_RE.search(html):
                    issues.append({
                        "slide": snum,
                        "kind": "scientific_or_math_error",
                        "severity": "critical",
                        "detail": f"Slide {snum} placed ln(...) inside a fraction numerator instead of taking ln of the ratio.",
                        "repair_strategy": "fix_math_syntax",
                        "source": "deterministic",
                    })
                if _PLACEHOLDER_SVG_RE.search(html):
                    issues.append({
                        "slide": snum,
                        "kind": "misleading_illustration",
                        "severity": "critical",
                        "detail": f"Slide {snum} contains a generic placeholder diagram ('Key Function' / 'Functional Result').",
                        "repair_strategy": "drop_misleading_visual",
                        "source": "deterministic",
                    })

        # 3. Layout overflow / clipping from Playwright checks
        for chk in (entry.get("checks") or []):
            if chk.get("name") == "layout" and chk.get("status") == "fail":
                issues.append({
                    "slide": snum,
                    "kind": "clipping_or_overlap",
                    "severity": "critical",
                    "detail": f"Slide {snum} failed Playwright layout check: {chk.get('summary') or 'overflow/clipping'}",
                    "repair_strategy": "fix_layout",
                    "source": "deterministic",
                })

        # 4. Missing source figure check
        if src is not None:
            src_real_figs = [f.id for f in src.figures if not f.vision_kind and not f.slot]
            rendered_figs = set(sp.get("figures") or [])
            if src_real_figs and not (set(src_real_figs) & rendered_figs) and sp.get("layout") != "title":
                issues.append({
                    "slide": snum,
                    "kind": "missing_figure",
                    "severity": "warning",
                    "detail": f"Slide {snum} omitted source figure(s) {src_real_figs}.",
                    "repair_strategy": "regenerate_multimodal",
                    "source": "deterministic",
                })

    return issues


def run_independent_review(
    results: list[dict[str, Any]],
    deck: Deck,
    run_dir: Path | None,
    *,
    ask: Callable[[str, str, list[bytes]], Any] | None = None,
    source_image: Callable[[SlideIR], bytes | None] | None = None,
    render_slide_png: Callable[[int], bytes | None] | None = None,
    multimodal_priority_pages: list[int] | None = None,
    max_multimodal_slides: int = 6,
    footer_text: str = "",
    subject_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run deterministic rendered checks + independent multimodal visual review on rendered PNGs."""
    det_issues = deterministic_rendered_checks(
        results, deck, run_dir, footer_text=footer_text, subject_profile=subject_profile
    )
    llm_issues: list[dict[str, Any]] = []
    reviewed_slides: list[int] = []
    tokens = {"input": 0, "output": 0, "calls": 0}

    if ask is not None and source_image is not None and render_slide_png is not None:
        by_num = {s.number: s for s in deck.slides}
        prio = set(multimodal_priority_pages or [])
        det_flagged = {i["slide"] for i in det_issues}
        candidates = [int(e["slide"]) for e in results if not e.get("deleted") and e.get("slide") in by_num]
        # Prioritize multimodal-flagged slides, deterministic-flagged slides, and equation/figure slides
        def _rank(snum: int) -> tuple[int, int, int]:
            s = by_num[snum]
            return (1 if snum in prio else 0, 1 if snum in det_flagged else 0, len(s.figures))
        chosen = sorted(candidates, key=_rank, reverse=True)[:max_multimodal_slides]
        chosen.sort()

        imgs: list[bytes] = []
        pair_desc: list[str] = []
        for snum in chosen:
            src_png = source_image(by_num[snum])
            ren_png = render_slide_png(snum)
            if src_png and ren_png:
                idx1 = len(imgs) + 1
                imgs.append(src_png)
                idx2 = len(imgs) + 1
                imgs.append(ren_png)
                pair_desc.append(f"- Slide {snum}: Image {idx1} = Original Source PDF Page, Image {idx2} = Generated Rendered Slide")
                reviewed_slides.append(snum)

        if imgs:
            user_prompt = (
                "Independently review the following generated slides against their original source PDF pages:\n"
                + "\n".join(pair_desc)
                + "\nReturn ONLY the JSON review object."
            )
            try:
                tokens["calls"] += 1
                res = ask(REVIEWER_SYSTEM, user_prompt, imgs)
                tokens["input"] += int(getattr(res, "input_tokens", 0) or 0)
                tokens["output"] += int(getattr(res, "output_tokens", 0) or 0)
                parsed, _ = replies.read_object(getattr(res, "text", "") or "")
                if isinstance(parsed, dict) and isinstance(parsed.get("reviews"), list):
                    for rev in parsed["reviews"]:
                        if not isinstance(rev, dict):
                            continue
                        snum = rev.get("slide")
                        for iss in (rev.get("issues") or []):
                            if not isinstance(iss, dict):
                                continue
                            llm_issues.append({
                                "slide": snum,
                                "kind": str(iss.get("kind") or "scientific_or_math_error"),
                                "severity": "critical" if iss.get("severity") == "critical" else "warning",
                                "detail": str(iss.get("detail") or "").strip(),
                                "repair_strategy": str(iss.get("repair_strategy") or "regenerate_multimodal"),
                                "source": "independent_multimodal_reviewer",
                            })
            except Exception as err:  # noqa: BLE001
                llm_issues.append({
                    "slide": 0,
                    "kind": "reviewer_error",
                    "severity": "warning",
                    "detail": f"Independent multimodal reviewer call failed: {str(err)[:160]}",
                    "repair_strategy": "none",
                    "source": "independent_multimodal_reviewer",
                })

    all_issues = det_issues + llm_issues
    critical = [i for i in all_issues if i.get("severity") == "critical"]
    warnings = [i for i in all_issues if i.get("severity") != "critical"]
    return {
        "reviewed_slides_multimodal": reviewed_slides,
        "deterministic_issues_count": len(det_issues),
        "multimodal_issues_count": len(llm_issues),
        "critical_issues": critical,
        "warnings": warnings,
        "passed": len(critical) == 0,
        "needs_review": len(critical) > 0,
        "delivery_status": "success" if len(critical) == 0 else "degraded",
        "actionable_errors": [
            f"Slide {i['slide']} ({i['kind']}): {i['detail']}" for i in critical
        ],
        "tokens": tokens,
    }


def bounded_repair_loop(
    critical_issues: list[dict[str, Any]],
    repair_slide_fn: Callable[[int, list[dict[str, Any]], int], dict[str, Any]],
    *,
    max_attempts: int = MAX_REPAIR_ATTEMPTS,
) -> dict[str, Any]:
    """Step 7: Bounded autonomous repair (max 3 attempts per failing slide).

    `repair_slide_fn(slide_num, issues, attempt)` must regenerate/re-render/re-validate ONLY
    the affected slide and return `{"resolved": bool, "remaining_issues": list[dict], "regressed": bool}`.
    """
    by_slide: dict[int, list[dict[str, Any]]] = {}
    for iss in critical_issues:
        snum = iss.get("slide")
        if isinstance(snum, int) and snum > 0:
            by_slide.setdefault(snum, []).append(iss)

    records: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []

    for snum, slide_issues in sorted(by_slide.items()):
        cur_issues = list(slide_issues)
        resolved = False
        attempts_used = 0
        for attempt in range(1, max_attempts + 1):
            attempts_used = attempt
            outcome = repair_slide_fn(snum, cur_issues, attempt)
            if outcome.get("regressed"):
                records.append({
                    "slide": snum,
                    "attempt": attempt,
                    "status": "reverted_regression",
                    "remaining_count": len(cur_issues),
                })
                break
            rem = list(outcome.get("remaining_issues") or [])
            records.append({
                "slide": snum,
                "attempt": attempt,
                "status": "resolved" if (outcome.get("resolved") or not rem) else "partial",
                "remaining_count": len(rem),
            })
            if outcome.get("resolved") or not rem:
                resolved = True
                cur_issues = []
                break
            cur_issues = rem
        if not resolved:
            unresolved.extend(cur_issues)

    return {
        "max_attempts_per_slide": max_attempts,
        "slides_targeted": sorted(by_slide.keys()),
        "attempts": records,
        "total_repair_attempts": len(records),
        "unresolved_critical_issues": unresolved,
        "all_resolved": len(unresolved) == 0,
        "needs_review": len(unresolved) > 0,
        "actionable_errors": [
            f"Slide {i['slide']} ({i['kind']}): {i['detail']}" for i in unresolved
        ],
    }
