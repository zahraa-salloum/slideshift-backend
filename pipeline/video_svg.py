"""Each section of a video chapter drawn as one model SVG scene (svg_scene), shown over the section's beats: the
scene's reveal groups appear as the voice goes on. A section whose drawing code or the second model refuses keeps
the scene it already had (Razan, 3 December 2026)."""
from __future__ import annotations

import base64
import math
import re
from xml.etree import ElementTree as ET

from . import svg_scene, video_render as draw
from .llm import LLMError

STAGE = [0, 0, 1600, 900]
# Only a section whose scene teaches nothing is drawn: an icon, a row of icons, plain lines or a safe text page. A good
# scene of the director or the lecture's own picture stays, which cut the drawing calls (BMEN: 36 calls, $0.25).
WEAK_SCENES = {"icon and label", "icon row", "lines", "source explanation", "not recorded"}


CRITIC_WEAK = 2         # the scene critic's score (of 5) at or under which a beat is drawn again


def weak(scene: dict | None) -> bool:
    """A beat worth drawing: one the scene critic scored CRITIC_WEAK or less, or, with no critic score (biology has
    no critic), an icon, plain lines or a safe text page. The lecture's own picture is never weak."""
    scene = scene or {}
    if scene.get("visual") == "book figure":
        return False
    if str(scene.get("scene", "")).startswith("semantic") and not scene.get("safe"):
        # The network rebuilt from the approved formulas: the backprop forward pass was redrawn as cards of raw
        # notation when the critic scored it 2 (run 6ec93f3ddbcf). It is never redrawn.
        return False
    if isinstance(scene.get("quality"), (int, float)):
        return scene["quality"] <= CRITIC_WEAK
    return bool(scene.get("safe")) or scene.get("scene", "not recorded") in WEAK_SCENES or scene.get("visual") == "icon"
# A lecture figure is redrawn when it is a plain diagram, and kept when it is a complex illustration (Razan,
# 3 December 2026: "I don't mind if it is redrawn correctly, the only exception is a complex illustration").
# Measured as the share of gentle tone changes, which shading, gradients and photographs have and flat line art
# does not. BMEN 610: the shaded four step Na-K pump 0.30, the grey 3D membranes 0.27 and 0.26, the ion membranes
# 0.11 to 0.16; flat diagrams, charts and equation pictures 0.04 to 0.06.
COMPLEX_SOFT = 0.10
MAX_PICTURES = 2


# Maths is never drawn by a model (Razan, 3 December 2026): its equations are worked step by step by code, on the
# network when there is one (network_scene), as typeset lines otherwise. The model drawings of the backprop
# exercise wrote "Z_1^(2)" and "e^(-0.48)" and replaced the network forward pass (run 6ec93f3ddbcf).
# An equation line: "= 0.48", a derivative, a weight or a sum, a power in brackets. Not a chemical formula: CO₂ and
# Na⁺ of a biology lecture keep their drawings.
EQUATION = re.compile(r"[=≈]\s*[-−(]?\s*\d|[∂ΘθΣ∑]|σ\s*\(|\^\s*\(|⁽")


def has_equations(source: str) -> bool:
    return any(EQUATION.search(line) for line in source.splitlines())


def picture_bytes(uri: str) -> bytes | None:
    if not isinstance(uri, str) or not uri.startswith("data:image/") or ";base64," not in uri or uri.startswith("data:image/svg"):
        return None
    try:
        return base64.b64decode(uri.split(",", 1)[1])
    except ValueError:
        return None


def soft_share(png: bytes) -> float:
    import io

    import numpy as np
    from PIL import Image
    image = Image.open(io.BytesIO(png)).convert("L")
    image.thumbnail((400, 400))
    tones = np.abs(np.diff(np.asarray(image, dtype=np.int16), axis=1))
    return float(((tones >= 2) & (tones <= 20)).mean()) if tones.size else 0.0


def complex_picture(png: bytes) -> bool:
    try:
        return soft_share(png) >= COMPLEX_SOFT
    except (OSError, ValueError):
        return True                      # a picture code can not read is kept, never drawn over blind


def figure_words(pictures: list[bytes]) -> str:
    """The words printed in the lecture's figures (local OCR), which a faithful redraw may use as labels."""
    try:
        from . import ocr
        return " ".join(line for png in pictures for line in ocr.read_bytes(png))
    except Exception:  # noqa: BLE001 - no OCR: the labels keep to the slide text
        return ""


def key(section: int, shown: int) -> str:
    return f"svg:{section}:{shown}"


def data_uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def shown_by(k: int, beats: int, reveals: int) -> tuple[int, int]:
    """(reveal groups already on screen when beat k of `beats` starts, groups shown by its end)."""
    before = 0 if k == 1 else math.ceil((k - 1) * reveals / beats)
    return before, max(1, math.ceil(k * reveals / beats), before)


def illustration_scene(heading: str, figure: str) -> str:
    """The lecture's own illustration, whole, under the section's heading."""
    from .illustrated_video import part_scene
    whole = (0.5, 0.5, 1.0)
    return part_scene(heading, figure, whole, whole, False, [])


def scene_code(section: int, before: int, upto: int, voice: float) -> str:
    """The beat's code: one picture of the scene as it stood, switched to each next stage on cue. One picture,
    never two stacked: two stacked stages were measured as overlapping parts, and the stage check sent 15 of 21
    drawn BMEN beats to a page of text (run 33dd7d21f830)."""
    quoted = draw.js_string
    first = max(1, before)
    lines = ["const p = panel(0);",
             f"const pic = SS_FOCUS(p, {quoted(key(section, first))}, {STAGE}, [.5, .5, 1], [.5, .5, 1], 0, .1);",
             f"show(pic, 0, {'.05' if before else '.4'});",
             "const img = pic.querySelector('image');"]
    new = list(range(first + 1, upto + 1))
    for i, shown in enumerate(new):
        at = round(0.6 + i * max(0.8, voice * 0.75) / max(1, len(new)), 2)
        lines.append(f"prog((q) => img.setAttribute('href', SS_FIGURES[q > 0 ? {quoted(key(section, shown))} : "
                     f"{quoted(key(section, shown - 1))}]), {at}, .05);")
    return "\n".join(lines)


def draw_sections(spec: dict, beats: list[dict], slides: list, media: list[dict], figures: dict[str, str],
                  fallbacks: dict[int, str], scenes: dict, theme, knobs: dict, ask, browser) -> dict:
    """Draw every section once. Changes `figures`, `fallbacks` and `scenes` for the accepted ones. Returns
    {"check", "results" (the LLM results, for the attempt log), "sections" (scores per section)}."""
    sections = spec.get("sections") or []
    by_number = {slide.number: slide for slide in slides}
    groups: dict[int, list[int]] = {}
    for n, beat in enumerate(beats, 1):
        if beat.get("section"):
            groups.setdefault(beat["section"], []).append(n)
    results: list = []
    report: list[dict] = []

    def call(system, user, context):
        # 6000: a drawing of at most 60 elements; 12000 let replies run to 1,600 words of SVG (BMEN, $0.25 of $0.30)
        result = ask(system, user, {**context, "effort": "low", "max_tokens": 6000, "repair": False, "attempt": 0})
        results.append((context["mode"], result))
        return result.text, 0.0                    # priced by ask, into the run's extra cost

    def author(system, user, pictures=()):
        return call(system, user, {"mode": "video_svg_author", "use_model": knobs.get("video_svg_model") or "",
                                   "images": list(pictures)})

    def reviewer(system, user, png):
        return call(system, user, {"mode": "video_svg_review", "use_model": knobs.get("video_svg_review_model") or "",
                                   "images": [png]})

    planned: list[tuple[int, list[int], svg_scene.Job]] = []
    for number, numbers in sorted(groups.items()):
        section = sections[number - 1] if 0 < number <= len(sections) else {}
        if section.get("component") == "quiz" or not any(weak(scenes.get(n)) for n in numbers):
            continue
        ids = [fid for fid in section.get("figures") or [] if picture_bytes(figures.get(fid, ""))]
        pictures = [picture_bytes(figures[fid]) for fid in ids]
        complex_ids = [fid for fid, png in zip(ids, pictures) if complex_picture(png)]
        if complex_ids:
            # The lecture's own illustration is shown on the section's weak beats, never an icon (BMEN run
            # 8a67732f0aed: 7 kept illustrations still showed a compass, 1 of 5).
            for n in numbers:
                if weak(scenes.get(n)):
                    fallbacks[n] = illustration_scene(media[n - 1].get("title") or "", complex_ids[0])
                    scenes[n] = {"scene": "section picture", "extras": [], "visual": "book figure",
                                 "anchor": complex_ids[0]}
            report.append({"section": number, "accepted": False, "kept_illustration": True,
                           "error": "a complex illustration of the lecture: shown as it is", "beats": numbers})
            continue
        pictures = pictures[:MAX_PICTURES]
        source = "\n".join(text for page in section.get("source_slides") or [] if page in by_number
                           for text in by_number[page].source_texts(knobs.get("include_notes", False)))
        if len(source.split()) < 4:
            continue
        if has_equations(source):
            report.append({"section": number, "accepted": False, "maths": True, "beats": numbers,
                           "error": "maths: explained step by step by code, never drawn by a model"})
            continue
        printed = figure_words(pictures) if pictures else ""
        narration = " ".join(re.sub(r"\[\[\w+\]\]", "", beats[n - 1].get("say") or "") for n in numbers)
        planned.append((number, numbers, svg_scene.Job(source, narration, pictures, printed)))
    try:
        drawn = svg_scene.draw_many([job for _, _, job in planned], theme.colors(), author, reviewer, browser)
    except (LLMError, RuntimeError, OSError) as error:
        drawn = [svg_scene.Scene([svg_scene.Attempt(1, error=str(error)[:200])]) for _ in planned]
    for (number, numbers, _), scene in zip(planned, drawn):
        chosen = scene.chosen
        last = chosen or (scene.attempts[-1] if scene.attempts else None)
        report.append({"section": number, "accepted": chosen is not None, "tries": len(scene.attempts),
                       "score": last.review["score"] if last and last.review else None,
                       "problems": [] if chosen else (last.feedback()[:6] if last else ["no drawing"]),
                       "beats": numbers})
        if chosen is None:
            continue
        root = ET.fromstring(chosen.svg)
        count = len(svg_scene.reveals(root))
        for shown in range(1, count + 1):
            figures[key(number, shown)] = data_uri(svg_scene.markup(root, shown))
        for k, n in enumerate(numbers, 1):
            before, upto = shown_by(k, len(numbers), count)
            fallbacks[n] = scene_code(number, before, upto, float(media[n - 1].get("voice") or 4))
            scenes[n] = {"scene": "drawn svg", "extras": [], "visual": "drawn diagram (model SVG)",
                         "svg_score": chosen.review["score"]}
    report_drawn = [r for r in report if not r.get("kept_illustration") and not r.get("maths")]
    accepted = [r for r in report if r["accepted"]]
    kept = [r for r in report if r.get("kept_illustration")]
    maths = [r for r in report if r.get("maths")]
    findings = [{"kind": "svg_refused", "detail": f"Section {r['section']}: kept its scene. "
                 + "; ".join(r.get("problems") or [r.get("error", "")])[:400]}
                for r in report if not r["accepted"] and not r.get("kept_illustration") and not r.get("maths")]
    check = {"name": "svg_scenes", "label": "Drawn scenes",
             "status": "pass" if report and not findings else "warn",
             "summary": f"{len(accepted)} of {len(report_drawn)} section(s) drawn by the model and accepted by code and "
                        f"a second model" + (f", scores {', '.join(str(r['score']) for r in accepted)}" if accepted else "")
                        + (f"; {len(kept)} complex illustration(s) of the lecture kept as they are" if kept else "")
                        + (f"; {len(maths)} maths section(s) worked step by step by code, not drawn" if maths else ""),
             "findings": findings[:25]}
    return {"check": check, "results": results, "sections": report}
