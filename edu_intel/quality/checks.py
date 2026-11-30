"""Educational quality checks that need no model.

Each check returns Result(name, status, score, reasons, suggestions). Status is "pass", "warn" or "fail"; every
non-pass result says why and what to change. These checks measure properties of the material (correct arithmetic,
explanation density, pacing, visual relevance). They do not measure whether students learn: that needs students.

Two inputs are supported:
  * a VisualComposition spec (edu_intel/prototypes/specs/*.json), and
  * a saved SlideShift chapter (script.json + measure.json), so old and new output are scored the same way.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction

MARK = re.compile(r"\[\[[a-z]\]\]")
EXPLAIN = re.compile(r"\b(because|so that|which means|this means|that is why|therefore|as a result|in other words|"
                     r"notice|imagine|for example|why|the reason|so the|so it|so we|instead|that is|since)\b", re.I)
AGENDA = re.compile(r"\b(lecture outline|our outline|in this (lecture|chapter|video) we (will )?(cover|study|learn)|"
                    r"^(first|second|third|fourth|fifth|next|finally),? we (cover|study|learn|explore|examine))", re.I)
MATH_TOKEN = re.compile(r"[=+\-×÷*/^_√∫Σ≤≥≈]|\b(equals|plus|minus|times|over|squared|sub)\b")
NUMBER = re.compile(r"(?<![\w.])[-−]?\d+(?:[.,]\d+)?(?![\w.])")
# a op b = c, with optional repeated "+ d"; numbers may be decimals or simple fractions.
NUM = r"[-−]?\d+(?:\.\d+)?(?:/\d+)?"
ARITH = re.compile(rf"(?P<lhs>{NUM}(?:\s*[+\-−×x*/÷]\s*{NUM})+)\s*=\s*(?P<rhs>{NUM})")
# Spoken arithmetic: "adding 0.535 and 0.214 gives 0.773", "6 divided by 12 is 0.5".
VERBAL = re.compile(rf"(?:(?:adding|add|the sum of)\s+(?P<a1>{NUM})\s+and\s+(?P<b1>{NUM})"
                    rf"|(?P<a2>{NUM})\s+(?P<op>plus|minus|times|divided by|multiplied by)\s+(?P<b2>{NUM}))"
                    rf"[^.\d]{{0,30}}?\b(?:is|are|gives|equals|makes|to get|reach(?:es)?)\s+(?:about\s+)?(?P<c>{NUM})", re.I)
UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
         "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
         "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "thousand": 1000}
WORDS_PER_SECOND_MAX = 3.0
WORDS_PER_SECOND_MIN = 1.3


@dataclass
class Result:
    name: str
    status: str
    score: float                    # 0..1, higher is better
    reasons: list[str] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9']+", MARK.sub("", text or ""))


def _num(s: str) -> Fraction:
    s = s.replace("−", "-")
    if "/" in s:
        a, b = s.split("/")
        return Fraction(a) / Fraction(b)
    return Fraction(s)


def _decimals(s: str) -> int:
    return len(s.split(".")[1]) if "." in s else 0


# ---------------------------------------------------------------------------------------------- arithmetic
def arithmetic(texts: list[str]) -> Result:
    """Every written 'a op b ... = c' must hold to the precision of c (a rounded result is accepted)."""
    wrong, checked = [], 0
    for text in texts:
        flat = text.replace("−", "-").replace("×", "*").replace("÷", "/")
        for m in ARITH.finditer(flat):
            lhs, rhs = m.group("lhs"), m.group("rhs")
            tokens = re.findall(rf"{NUM}|[+\-*/x]", lhs)
            try:
                # Left to right with * and / first, using exact fractions.
                values, ops = [_num(tokens[0])], []
                for op, val in zip(tokens[1::2], tokens[2::2]):
                    v = _num(val)
                    if op in "*x/":
                        values[-1] = values[-1] * v if op in "*x" else values[-1] / v
                    else:
                        values.append(v)
                        ops.append(op)
                total = values[0]
                for op, v in zip(ops, values[1:]):
                    total = total + v if op == "+" else total - v
                checked += 1
                tol = Fraction(1, 10 ** _decimals(rhs)) if _decimals(rhs) else Fraction(1, 2)
                operands = [t for t in tokens if t not in "+-*/x"]
                tol = max(tol, Fraction(len(operands), 10 ** max(_decimals(t) for t in operands)) if operands else tol)
                if abs(total - _num(rhs)) > tol:
                    wrong.append(f"'{m.group(0)}' is false: the left side is {float(total):.4g}")
            except (ZeroDivisionError, ValueError, IndexError):
                continue
        for m in VERBAL.finditer(text.replace("−", "-")):
            a, b = (m.group("a1"), m.group("b1")) if m.group("a1") else (m.group("a2"), m.group("b2"))
            op = (m.group("op") or "plus").lower()
            try:
                x, y, c = _num(a), _num(b), _num(m.group("c"))
                val = {"plus": x + y, "minus": x - y, "times": x * y, "multiplied by": x * y, "divided by": x / y}[op]
            except (ZeroDivisionError, ValueError, KeyError):
                continue
            checked += 1
            tol = max(Fraction(1, 10 ** max(_decimals(m.group("c")), 1)), Fraction(2, 10 ** max(_decimals(a), _decimals(b), 1)))
            if abs(val - c) > tol:
                wrong.append(f"'{m.group(0)}' is false: the result is {float(val):.4g}")
    if wrong:
        return Result("arithmetic", "fail", 0.0, wrong,
                      ["Correct the result, or if the source prints it, say the printed value is wrong and give the correct one."])
    return Result("arithmetic", "pass", 1.0, [f"{checked} written calculations hold"] if checked else ["no calculations written"])


def unsupported_numbers(narration: list[str], source: list[str], derived: list[str] = ()) -> Result:
    """Numbers spoken or shown must come from the source or from a checked calculation on source numbers."""
    allowed = {n.replace("−", "-").rstrip("0").rstrip(".") for t in [*source, *derived] for n in NUMBER.findall(t)}
    bad = []
    for t in narration:
        for n in NUMBER.findall(t):
            key = n.replace("−", "-").rstrip("0").rstrip(".")
            if key and key not in allowed and len(key.strip("-")) > 1:
                bad.append(n)
    if bad:
        return Result("source_numbers", "warn", max(0.0, 1 - len(bad) / 10), [f"numbers not found in the source: {sorted(set(bad))[:10]}"],
                      ["Use the source's numbers, or show the calculation that produces each new number."])
    return Result("source_numbers", "pass", 1.0)


# ---------------------------------------------------------------------------------------------- narration
def narration_quality(cues: list[str], titles: list[str] = ()) -> list[Result]:
    texts = [MARK.sub("", c) for c in cues]
    words = sum(len(_words(t)) for t in texts) or 1
    explain = sum(len(EXPLAIN.findall(t)) for t in texts) / words * 100
    agenda = [t[:60] for t in texts if AGENDA.search(t)]
    formula = [t[:60] for t in texts if len(MATH_TOKEN.findall(t)) >= 6 and len(_words(t)) < 40]
    heading = [t[:60] for t, h in zip(texts, titles) if h and len(_words(t)) < 14 and h.casefold() in t.casefold()]
    out = []
    if explain < 1.0:
        out.append(Result("explains", "fail", explain / 3, [f"{explain:.1f} explanatory connectives per 100 words (because, so, this means, for example)"],
                          ["For each step say why it happens and what it means, not only what it is."]))
    elif explain < 2.0:
        out.append(Result("explains", "warn", explain / 3, [f"{explain:.1f} explanatory connectives per 100 words"], ["Add the reason behind each statement."]))
    else:
        out.append(Result("explains", "pass", min(1.0, explain / 3), [f"{explain:.1f} explanatory connectives per 100 words"]))
    out.append(Result("no_agenda_reading", "fail" if agenda else "pass", 0.0 if agenda else 1.0,
                      [f"reads an outline: {agenda[:3]}"] if agenda else [],
                      ["Replace the outline with a question the lesson will answer."] if agenda else []))
    out.append(Result("no_formula_reading", "warn" if formula else "pass", max(0.0, 1 - len(formula) / max(1, len(texts))),
                      [f"{len(formula)} cues mostly read symbols aloud: {formula[:2]}"] if formula else [],
                      ["Let the screen show the formula; the voice says what each quantity means and why the formula holds."] if formula else []))
    out.append(Result("no_heading_reading", "warn" if heading else "pass", max(0.0, 1 - len(heading) / max(1, len(texts))),
                      [f"{len(heading)} cues repeat their title and add little: {heading[:2]}"] if heading else [],
                      ["Use the cue to explain the idea behind the heading."] if heading else []))
    return out


def pacing(cues: list[str], seconds: list[float]) -> Result:
    rates = [len(_words(t)) / s for t, s in zip(cues, seconds) if s > 0]
    fast = sum(r > WORDS_PER_SECOND_MAX for r in rates)
    slow = sum(r < WORDS_PER_SECOND_MIN for r in rates)
    if not rates:
        return Result("pacing", "warn", 0.5, ["no timing available"])
    if fast:
        return Result("pacing", "warn", 1 - fast / len(rates), [f"{fast} of {len(rates)} cues exceed {WORDS_PER_SECOND_MAX} words per second"],
                      ["Split long cues; give each new idea its own cue."])
    if slow > len(rates) / 3:
        return Result("pacing", "warn", 1 - slow / len(rates), [f"{slow} of {len(rates)} cues are very slow, below {WORDS_PER_SECOND_MIN} words per second"],
                      ["Shorten pauses or add explanation where the screen holds still."])
    return Result("pacing", "pass", 1.0, [f"median {sorted(rates)[len(rates) // 2]:.2f} words per second"])


# ---------------------------------------------------------------------------------------------- composition specs
def _visible_text(el: dict) -> str:
    parts = [str(el.get(k, "")) for k in ("label", "text", "title")]
    for s in el.get("steps", []) if isinstance(el.get("steps"), list) else []:
        parts.append(s if isinstance(s, str) else str(s.get("math", s.get("note", ""))))
    for key in ("items", "states", "rows", "header"):
        for it in el.get(key, []) or []:
            parts.append(it.get("label", "") if isinstance(it, dict) else " ".join(map(str, it)) if isinstance(it, list) else str(it))
    for side in ("left", "right"):
        if isinstance(el.get(side), dict):
            parts += [el[side].get("title", ""), *el[side].get("items", [])]
    if el.get("type") == "plot":
        parts += [el["x"].get("label", ""), el["y"].get("label", "")] + [s.get("label", "") for s in el.get("series", [])]
        parts += [m.get("label", "") for m in el.get("marks", [])]
    if el.get("root"):
        def walk(n):
            parts.append(n.get("label", ""))
            for c in n.get("children", []):
                walk(c)
        walk(el["root"])
    if el.get("type") == "network":
        parts += [n["label"] for layer in el["layers"] for n in layer["nodes"]]
    return " ".join(parts)


STOP = set("the a an of and or to in on at is are be it its this that with for by as from into than then so we you they "
           "each one two three what how why which when there here not no".split())


def spoken_numbers(text: str) -> str:
    """'nine point eight' -> '9.8', 'thirty' -> '30', 'one third' kept as words; good enough to match a screen."""
    def repl(m):
        words = m.group(0).lower().replace("-", " ").split()
        whole, frac, seen_point, cur = 0, "", False, 0
        for w in words:
            if w == "point":
                seen_point = True
            elif seen_point:
                frac += str(UNITS.get(w, 0))
            elif w == "hundred":
                cur = max(cur, 1) * 100
            elif w == "thousand":
                whole += max(cur, 1) * 1000; cur = 0
            else:
                cur += UNITS.get(w, 0)
        num = str(whole + cur) + ("." + frac if frac else "")
        return num
    pattern = r"\b(?:" + "|".join(UNITS) + r")(?:[ -](?:" + "|".join([*UNITS, "point"]) + r"))*\b"
    return re.sub(pattern, repl, text, flags=re.I)


def _terms(text: str) -> set[str]:
    text = spoken_numbers(text)
    words = {w.casefold().rstrip("s") for w in re.findall(r"[A-Za-zÀ-ÿ]{3,}", text) if w.casefold() not in STOP}
    numbers = {n.rstrip("0").rstrip(".") for n in re.findall(r"\d+(?:\.\d+)?", text) if n not in {"0", "1"}}
    return words | numbers


def visual_relevance(spec: dict) -> Result:
    """Share of cues whose narration shares key terms with what is on screen during that cue."""
    by_id = {e["id"]: e for e in spec["elements"]}
    shown: set[str] = set()
    weak = []
    for n in spec["narration"]:
        for op in spec["timeline"]:
            if op.get("cue") == n["id"]:
                for t in op.get("targets") or [op.get("target")]:
                    if t:
                        shown.add(t.split(".")[0])
        # What is on screen: visible text plus the element ids, which name what an element is (slope, current).
        screen = " ".join(_visible_text(by_id[i]) + " " + i.replace("_", " ") for i in shown if i in by_id)
        members = [m for i in shown for m in (by_id.get(i, {}).get("members") or [])]
        screen += " " + " ".join(_visible_text(by_id[m]) for m in members if m in by_id)
        overlap = _terms(n["text"]) & _terms(screen)
        if len(overlap) < 2:
            weak.append(n["id"])
    share = 1 - len(weak) / max(1, len(spec["narration"]))
    if weak:
        return Result("visual_relevance", "warn" if share >= 0.6 else "fail", share,
                      [f"cues {weak} share fewer than 2 key terms with what is on screen"],
                      ["Show the thing the cue talks about, or name what is shown."])
    return Result("visual_relevance", "pass", share)


def meaningful_animation(spec: dict) -> Result:
    from edu_intel.scene_spec.registry import OPS
    per_cue = {n["id"]: [] for n in spec["narration"]}
    for op in spec["timeline"]:
        per_cue.setdefault(op["cue"], []).append(op["op"])
    static = [c for c, ops in per_cue.items() if not ops]
    decorative = [c for c, ops in list(per_cue.items())[1:] if ops and not any(OPS.get(o, {}).get("explanatory") for o in ops)]
    share = 1 - (len(static) + len(decorative)) / max(1, len(per_cue))
    if static or decorative:
        return Result("meaningful_animation", "warn", share, [f"static cues {static}, show-only cues {decorative}"],
                      ["Make each cue change the picture in a way that demonstrates its claim."])
    return Result("meaningful_animation", "pass", 1.0)


def claim_coverage(spec: dict) -> Result:
    claims = {c["id"] for c in spec.get("source", {}).get("claims", [])}
    used = {c for n in spec["narration"] for c in n.get("claims", [])}
    missing = sorted(claims - used)
    if missing:
        return Result("objective_coverage", "warn", 1 - len(missing) / max(1, len(claims)), [f"claims never taught: {missing}"],
                      ["Teach every claim the scene lists, or remove it."])
    return Result("objective_coverage", "pass", 1.0)


def approximation_disclosed(spec: dict) -> Result:
    # Exact mathematics (a rotation, an exponential) is not an approximation; simulations and stylised motion are.
    simulated = any(e["type"] in {"particles", "trajectory"} or e.get("motion") for e in spec["elements"])
    if simulated and not spec.get("approximations"):
        return Result("approximations", "fail", 0.0, ["a simulation is shown without saying what it simplifies"],
                      ["State the approximation (ideal components, not to scale, stylised curve...)."])
    return Result("approximations", "pass", 1.0)


def score_spec(spec: dict) -> list[Result]:
    from edu_intel.scene_spec.registry import narration_times
    cues = [n["text"] for n in spec["narration"]]
    seconds = narration_times(spec)
    source = [c["text"] for c in spec.get("source", {}).get("claims", [])]
    shown_math = [s if isinstance(s, str) else s.get("math", "") for e in spec["elements"] if e["type"] == "expression" for s in e["steps"]]
    return [
        arithmetic(cues + shown_math + source),
        unsupported_numbers(shown_math, source + shown_math),
        *narration_quality(cues, [spec.get("title", "")] * len(cues)),
        pacing(cues, seconds),
        visual_relevance(spec),
        meaningful_animation(spec),
        claim_coverage(spec),
        approximation_disclosed(spec),
    ]


def score_saved_chapter(script: list[dict], measure: list[dict]) -> list[Result]:
    """The same narration checks on a saved SlideShift chapter, plus its stored visual signals."""
    cues = [MARK.sub("", b.get("spoken") or b.get("say") or "") for b in script]
    seconds = [float(b.get("duration") or 0) for b in script]
    titles = [((b.get("scene") or {}).get("title") or "") for b in script]
    results = [arithmetic(cues), *narration_quality(cues, titles), pacing(cues, seconds)]
    quality = [m["quality"] for m in measure if isinstance(m.get("quality"), int)]
    if quality:
        low = sum(q <= 2 for q in quality) / len(quality)
        results.append(Result("visual_relevance", "fail" if low > 0.4 else "warn" if low > 0.2 else "pass", 1 - low,
                              [f"the run's own critic rated {low:.0%} of beats 2 of 5 or lower"],
                              ["Choose visuals that show the claim, not icons or unrelated pictures."] if low > 0.2 else []))
    icons = sum((m.get("visual") in {"icon", "AI image"}) for m in measure) / max(1, len(measure))
    results.append(Result("meaningful_animation", "warn" if icons > 0.25 else "pass", 1 - icons,
                          [f"{icons:.0%} of beats show an icon or a generated picture instead of a built explanation"] if icons > 0.25 else []))
    return results


def overall(results: list[Result]) -> dict:
    return {"score": round(sum(r.score for r in results) / max(1, len(results)), 3),
            "fail": [r.name for r in results if r.status == "fail"], "warn": [r.name for r in results if r.status == "warn"]}
