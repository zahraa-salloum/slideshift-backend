"""Checks on the animation code the model writes for a chapter video (video_code.py).

The model writes JavaScript for Papermorph's engine (video_assets/papermorph), as Papermorph's own
picture step does. This is the guard the rest of the project gets from writing JSON only. Two steps:

  lint   before the code runs. Only Papermorph's drawing, motion and camera functions, SlideShift's
         helpers (LINES, BOX, FIGURE, LINK), COL, Math, m and D, numbers, strings, local names,
         arrays and arrow functions. mk() only for plain shapes. No DOM, no window, no network, no
         eval, no sound, no questions of its own, no loops that can run forever (only for...of and
         forEach), no "</" that could end the script tag, no colour values (colours are COL names).
  page   in the browser, each beat frozen at its middle and its end with the engine's own seek() and
         evalTo(), then measured:
           errors     the beat's code threw, or its script did not load;
           colors     every colour on the stage is one of the theme colours or a mix the palette makes;
           text       every text on the stage is from the book, or a short label (listed for the
                      lecturer); every number in it is the book's;
           overlap    texts and pictures do not cover each other;
           blank      something is on the stage at the end of the beat.
A beat that fails gets the repair loop, then the animation written by code (video_render.fallback_code).
"""
from __future__ import annotations

import re

from . import equations
from .closeness import number_set, numbers
from .lesson_text import Source
from .text_source import tokens

MAX_CODE = 6000
MAX_LABEL_WORDS = 6
OVERLAP_SHARE = 0.06
COLOR_SLACK = 4

# Papermorph's engine (engine.md, Drawing, Timing, World clock and camera) and SlideShift's helpers.
ENGINE = {"panel", "header", "T", "path", "G", "mk", "put", "tw", "prog", "show", "hide", "draw", "pop", "pulse",
          "stream", "clockRun", "camera", "COL", "io", "out", "back", "lin", "soft",
          "LINES", "BOX", "FIGURE", "LINK", "STACK"}
COLOURS = {"chalk", "dim", "faint", "task", "good", "bad", "board", "nat", "whole", "int", "rat", "irr", "real"}
CAMERA = {"to", "cut", "shake", "world", "el", "layer", "at", "screen", "track"}
ARRAY = {"length", "forEach", "map", "slice", "push", "concat", "join", "indexOf", "includes", "filter",
         "toFixed", "min", "max", "round", "floor", "ceil", "abs", "sqrt", "sin", "cos", "PI", "atan2", "pow"}
KEYS = {"x", "y", "s", "r", "o", "d", "z", "w", "h", "size", "fill", "stroke", "font", "weight", "anchor", "tone",
        "middle", "box", "bg", "tail", "cx", "cy", "rx", "ry", "width", "height", "points", "x1", "y1", "x2", "y2",
        "lead"}
WORDS = {"const", "let", "for", "of", "if", "else", "return", "true", "false", "null", "undefined", "m", "D", "Math"}
SHAPES = {"rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "g", "text"}
FORBIDDEN = {"document", "window", "globalThis", "self", "parent", "top", "frames", "eval", "Function",
             "constructor", "prototype", "__proto__", "import", "fetch", "XMLHttpRequest", "WebSocket", "location",
             "cookie", "localStorage", "sessionStorage", "innerHTML", "outerHTML", "style", "setAttribute",
             "while", "do", "function", "class", "new", "this", "async", "await", "yield", "with", "delete",
             "debugger", "setTimeout", "setInterval", "requestAnimationFrame", "navigator", "alert",
             "sfx", "music", "quiz", "choice", "seek", "start", "boot", "reset", "BEATS", "TIMINGS", "CHAPTER",
             "P", "S", "SND", "TX", "M", "findWords", "SS_BEAT", "SS_FAILED", "SS_FIGURES", "SS_DATA", "SS_ERRORS"}
_STRING = re.compile(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"")
_COLOR = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|\b(?:rgba?|hsla?)\s*\(", re.IGNORECASE)
_IDENT = re.compile(r"[A-Za-z_$][\w$]*")
_NUMBER = re.compile(r"\b\d+(?:\.\d+)?(?:e[+-]?\d+)?\b")
_MK = re.compile(r"\bmk\s*\(\s*(?:'([^']*)'|\"([^\"]*)\"|([^,)]*))")


def declared(code: str) -> set[str]:
    names = set(re.findall(r"\b(?:const|let)\s+([A-Za-z_$][\w$]*)", code))
    for group in re.findall(r"\(([^()]*)\)\s*=>", code):
        names |= {part.strip() for part in group.split(",") if re.fullmatch(r"[A-Za-z_$][\w$]*", part.strip())}
    names |= set(re.findall(r"\b([A-Za-z_$][\w$]*)\s*=>", code))
    return names


def lint(code: str) -> list[str]:
    """The problems that stop a beat's code from running at all. Empty when it may run."""
    problems = []
    if not code.strip():
        return ["The beat has no code."]
    if len(code) > MAX_CODE:
        problems.append(f"The code is {len(code)} characters, more than {MAX_CODE}.")
    if "</" in code or "<!--" in code or "-->" in code:
        problems.append('The code contains "</" or an HTML comment.')
    if "`" in code:
        problems.append("Template strings (backticks) are not allowed. Use quotes.")
    if re.search(r"\\u|\\x", code):
        problems.append("Escaped characters (\\u, \\x) are not allowed in strings.")
    strings = [s[1:-1] for s in _STRING.findall(code)]
    if any(_COLOR.search(s) for s in strings) or _COLOR.search(_STRING.sub("''", code)):
        problems.append("Colours are COL names only (COL.chalk, COL.task, COL.quiz...), never colour values.")
    for match in _MK.finditer(code):
        tag = match.group(1) or match.group(2)
        if tag is None or tag not in SHAPES:
            problems.append("mk() may only make plain shapes: " + ", ".join(sorted(SHAPES)) + ".")
            break
    bare = _NUMBER.sub(" 0 ", _STRING.sub("''", code))
    if re.search(r"\]\s*\(|\)\s*\(|[\w$)\]]\s*\[\s*''", bare):
        problems.append("Computed calls and string keys (x['name'], f()()) are not allowed.")
    for_loops = re.findall(r"\bfor\s*\(([^)]*)\)", bare)
    if any(not re.match(r"\s*(?:const|let)\s+[A-Za-z_$][\w$]*\s+of\s", loop) for loop in for_loops):
        problems.append("Only for (const x of list) loops are allowed.")
    local = declared(code)
    bad: list[str] = []
    for match in _IDENT.finditer(bare):
        name = match.group(0)
        before = bare[:match.start()].rstrip()
        after = bare[match.end():].lstrip()
        if name in FORBIDDEN:
            bad.append(name)
        elif before.endswith("."):
            if name not in COLOURS | CAMERA | ARRAY:
                bad.append(name)
        elif after.startswith(":") and not before.endswith("?"):
            if name not in KEYS | local:
                bad.append(name)
        elif name not in WORDS | ENGINE | local:
            bad.append(name)
    if bad:
        problems.append("Only Papermorph's engine, the SlideShift helpers, COL, Math, m, D and your own names may be "
                        "used. Not allowed: " + ", ".join(sorted(set(bad))[:12]) + ".")
    return problems


# --------------------------------------------------------------- in the page
PROBE_JS = r"""
([count]) => {
  const W = 1600, H = 900, stage = document.getElementById('stage'), ids = BEATS.map((b) => b.id);
  const cover = document.getElementById('cover'); if (cover) cover.hidden = true;
  const measure = () => {
    const box = stage.getBoundingClientRect(), sx = W / box.width, sy = H / box.height, seen = [];
    const lineGroups = new Map();
    let nextGroup = 1;
    for (const el of document.querySelectorAll('#scene text, #scene image, #scene rect, #scene circle, #scene ellipse, #scene path, #scene line, #scene polygon, #scene polyline')) {
      let o = 1;
      for (let n = el; n && n.id !== 'stage'; n = n.parentNode) {
        const cs = getComputedStyle(n);
        if (cs.display === 'none' || cs.visibility === 'hidden') { o = 0; break; }
        o *= parseFloat(cs.opacity || '1');
      }
      if (o < 0.05) continue;
      let r = el.getBoundingClientRect();
      // A picture zoomed inside a frame (SS_FOCUS) is cut to the frame: measure what is seen.
      const clip = el.closest ? el.closest('[data-clip]') : null, frame = clip && clip.querySelector('[data-frame]');
      if (frame && frame !== el) {
        const c = frame.getBoundingClientRect(), left = Math.max(r.left, c.left), top = Math.max(r.top, c.top);
        r = { left, top, width: Math.max(0, Math.min(r.right, c.right) - left), height: Math.max(0, Math.min(r.bottom, c.bottom) - top) };
      }
      if (r.width < 1 && r.height < 1) continue;
      const cs = getComputedStyle(el), tag = el.tagName.toLowerCase(), colors = [];
      if (tag === 'text') colors.push(cs.fill);
      else if (tag !== 'image') {
        if (cs.fill !== 'none' && tag !== 'line') colors.push(cs.fill);
        if (cs.stroke !== 'none' && parseFloat(cs.strokeWidth) > 0) colors.push(cs.stroke);
      }
      let lineGroup = 0;
      if (tag === 'text' && el.closest) {
        const lg = el.closest('[data-lines]');
        if (lg) {
          if (!lineGroups.has(lg)) lineGroups.set(lg, nextGroup++);
          lineGroup = lineGroups.get(lg);
        }
      }
      const overlay = Boolean(el.closest && el.closest('[data-overlay]'));
      const roleEl = el.closest && el.closest('[data-role]');
      const role = roleEl ? roleEl.getAttribute('data-role') : '';
      seen.push({ kind: tag, textual: tag === 'text' || tag === 'image',
                  text: tag === 'text' ? el.textContent.replace(/\s+/g, ' ').trim() : '',
                  lineGroup, overlay, role,
                  box: [(r.left - box.left) * sx, (r.top - box.top) * sy, r.width * sx, r.height * sy], colors });
    }
    return seen;
  };
  const frames = [], ends = [];
  for (let beat = 0; beat < count; beat++) {
    const i = ids.indexOf('b' + (beat + 1));
    seek(i, false);
    const end = P.end;
    ends.push(end);
    const last = Math.max(0, end - .05);
    const samples = [0.2, 0.35, 0.55, 0.75, 0.9].map(fraction => end * fraction).concat(last);
    for (const t of samples) {
      seek(i, false); P.t = t; evalTo(t);
      frames.push({ beat, t, share: t === end * .9 ? .9 : null, end: t === last,
                    failed: SS_FAILED[beat] || '', objects: measure() });
    }
  }
  return { frames, ends, errors: SS_ERRORS.slice(), defined: Object.keys(SS_BEAT) };
}
"""

_RGB = re.compile(r"rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)(?:[,\s/]+([\d.]+))?\s*\)")


def _color_ok(value: str, allowed: set[tuple[int, int, int]]) -> bool:
    match = _RGB.search(value)
    if not match:
        return True                          # a keyword such as currentcolor resolves to a color checked elsewhere
    if match.group(4) is not None and float(match.group(4)) == 0:
        return True
    rgb = tuple(int(match.group(i)) for i in (1, 2, 3))
    return any(all(abs(a - b) <= COLOR_SLACK for a, b in zip(rgb, color)) for color in allowed)


def _overlap(a: list[float], b: list[float]) -> float:
    width = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    height = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    return width * height / max(1.0, min(a[2] * a[3], b[2] * b[3]))


def check_frames(probe: dict, model_beats: set[int], source_texts: list[str], strictness: float,
                 allowed: set[tuple[int, int, int]], coded: set[int] | None = None) -> dict[int, list[dict]]:
    """{beat (0 based): findings} for `model_beats`. A beat with no finding passed. `coded` are the beats
    that must have the model's code loaded (default: all of `model_beats`); the others play code's."""
    source = Source(source_texts, strictness)
    book_numbers = number_set(source_texts)
    found: dict[int, list[dict]] = {beat: [] for beat in model_beats}
    defined = set(probe.get("defined") or [])
    for beat in (model_beats if coded is None else coded):
        if f"m{beat + 1}" not in defined:
            found[beat].append({"kind": "error", "detail": "The code did not load (a syntax error?). "
                                + "; ".join(probe.get("errors") or [])[:200]})
    for frame in probe.get("frames") or []:
        beat = frame["beat"]
        if beat not in found:
            continue
        at = f"at {frame['t']:.1f} s"
        if frame.get("failed"):
            found[beat].append({"kind": "error", "detail": f"The code failed {at}: {frame['failed']}"})
            continue
        objects = frame.get("objects") or []
        textual = [o for o in objects if o.get("textual")]
        if frame.get("end") and not textual:
            found[beat].append({"kind": "blank", "detail": f"Nothing is on the stage {at}."})
        grouped_lines: dict[int, list[str]] = {}
        for o in objects:
            wrong = [c for c in o.get("colors") or [] if not _color_ok(c, allowed)]
            if wrong:
                found[beat].append({"kind": "color", "detail": f"A {o['kind']} {at} has the color {wrong[0]}, "
                                                               "which is not a theme color."})
            text = o.get("text") or ""
            if not text:
                continue
            changed = [n for n in dict.fromkeys(numbers(text)) if n not in book_numbers]
            words = tokens(text)
            if changed:
                found[beat].append({"kind": "number", "detail": f'"{text[:120]}" {at} shows {", ".join(changed[:4])}, '
                                                                "which is not in the book."})
            # Interface text the fixed renderer writes (data-role ui, as in the lesson pages) is allowed; its
            # numbers are still checked above. The network's 'Forward pass: ...' line made beat 3 of run
            # 5aac0ee26077 a safe scene of plain book lines.
            elif len(words) > MAX_LABEL_WORDS and o.get("role") != "ui" and not source.covers(text):
                found[beat].append({"kind": "added_text", "detail": f'"{text[:120]}" {at} is not from the book '
                                                                    f"({source.coverage(text):.0%} of its words match)."})
            lg = o.get("lineGroup") or 0
            if lg:
                grouped_lines.setdefault(lg, []).append(text)
            else:
                # Words of the book, so the text check passes them: "√ ab = √" and "25 = 4 × 5 = 20" (row R32).
                # Only a short line with "=" is taken as an equation, so a wrapped paragraph line is not.
                if "=" in text and len(re.findall(r"[A-Za-z]{3,}", text)) <= 6 and not equations.sound(text):
                    found[beat].append({"kind": "equation", "detail": f'"{text[:120]}" {at} is a cut or false '
                                                                      "equation."})
        for parts in grouped_lines.values():
            joined = " ".join(parts)
            if "=" in joined and len(re.findall(r"[A-Za-z]{3,}", joined)) <= 6 and not equations.sound(joined):
                found[beat].append({"kind": "equation", "detail": f'"{joined[:120]}" {at} is a cut or false '
                                                                  "equation."})
        for o in textual:
            x, y, width, height = o["box"]
            if x < -2 or y < -2 or x + width > 1602 or y + height > 902:
                found[beat].append({"kind": "clipped", "detail": f'"{(o.get("text") or o["kind"])[:80]}" '
                                                               f'extends outside the stage {at}.'})
        for i, a in enumerate(textual):
            for b in textual[i + 1:]:
                if (a.get("overlay") and b["kind"] == "image") or (b.get("overlay") and a["kind"] == "image"):
                    continue
                if _overlap(a["box"], b["box"]) > OVERLAP_SHARE:
                    found[beat].append({"kind": "overlap", "detail": f"Two parts overlap {at}: "
                                        f'"{(a.get("text") or a["kind"])[:50]}" and "{(b.get("text") or b["kind"])[:50]}".'})
    for beat, items in found.items():
        unique, seen = [], set()
        for item in items:
            if item["detail"] not in seen:
                seen.add(item["detail"])
                unique.append(item)
        found[beat] = unique[:12]
    return found


def empty_stage(probe: dict, minimum: float = .35) -> list[dict]:
    """Warn on the union of visible boxes at 90 percent of each beat."""
    findings = []
    for frame in probe.get("frames") or []:
        if frame.get("share") != .9 or frame.get("failed"):
            continue
        boxes = []
        for item in frame.get("objects") or []:
            x, y, w, h = item["box"]
            a, b, c, d = max(x, 0), max(y, 0), min(x + w, 1600), min(y + h, 900)
            if c > a and d > b:
                boxes.append((a, b, c, d))
        bounds = sorted({x for a, _, c, _ in boxes for x in (a, c)})
        area = 0.0
        for left, right in zip(bounds, bounds[1:]):
            intervals = sorted((b, d) for a, b, c, d in boxes if a < right and c > left)
            height = 0.0
            upto = 0.0
            for top, bottom in intervals:
                height += max(0, bottom - max(top, upto))
                upto = max(upto, bottom)
            area += (right - left) * height
        share = area / (1600 * 900)
        if share < minimum:
            beat = frame["beat"] + 1
            findings.append({"kind": "empty_stage", "beat": beat,
                             "detail": f"Beat {beat}: drawn objects cover {share:.0%} of the stage at 90% of the beat."})
    return findings


def labels(probe: dict, source_texts: list[str], strictness: float) -> list[str]:
    """Short texts the model put on the stage that are not from the book, for the lecturer to see."""
    source = Source(source_texts, strictness)
    seen = []
    for frame in probe.get("frames") or []:
        for o in frame.get("objects") or []:
            text = o.get("text") or ""
            if text and o.get("role") != "ui" and not source.covers(text) and text not in seen:
                seen.append(text)
    return seen[:40]
