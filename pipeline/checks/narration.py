"""Checks on the script of a chapter video (video.py), before any voice or frame is made.

The chapter's lesson page already passed its own checks. These guard what the script adds:

  narration_source  what the voice says ("say") comes from the book: content words covered as in the
                    lesson text check, every number exactly as in the book. Guiding words such as
                    "let us look at" or "next" are allowed.
  marks             each [[mark]] in the text has an action, and each action can be done: a reveal
                    count the section has, a highlight that is on the section's screen. A mark that
                    can not be done is removed by code (Papermorph's lint fails the page instead).
  ai_text           an explanation the model wrote in its own words ("explain"). Allowed only when
                    the lecturer allowed explanations. Shown on screen as "AI added" and listed for
                    the lecturer's approval, never checked against the book.
  video_length      the chapter stays within its length.
  sections_covered  sections the script skips are reported, not failed.
"""
from __future__ import annotations

import re

from .closeness import number_set, numbers
from .lesson_text import Source, _collect, stem
from .text_source import tokens

MARK = re.compile(r"\[\[([A-Za-z0-9_]{1,24})\]\]")

# Words a narrator uses to guide the listener. They carry no content, so they never count as added.
NARRATION_WORDS = frozenset(
    "let us look see here now next first second third then finally last start begin end notice "
    "remember recall consider important key main idea point points mean means show shows shown "
    "talk discuss explain explains cover covers move turn take part section slide slides lesson "
    "chapter today together quick quickly summary summarise summarize overview example examples term "
    "terms about again just more one two three four five each every both other another way ways "
    # Seen in Gemini's narration of a real chapter (run 72e01563): welcoming, guiding and linking words.
    "welcome explore exploring course covering begin beginning moving through learn learning also "
    "which called known so well what how why where when".split())
MAX_EXPLANATIONS = 3       # explanations in the model's own words, for the whole chapter
# Teacher narration (knob narration_style "teacher"): the model explains each step in its own words, like a
# teacher at the board. A beat passes with this share of its content words from the book, when every number
# and every symbol in it is the book's; the beats in its own words are listed for the lecturer's approval.
TEACHER_COVERAGE = 0.4
SYMBOL = re.compile(r"\b(?:[A-Za-z]*\d[A-Za-z\d]*|[A-Za-z]*[A-Z][A-Za-z]*[A-Z][A-Za-z\d]*)\b")   # VB, R1, 2N3904, IC


def symbols(text: str) -> list[str]:
    """Names of quantities and parts: a token with a digit or with two capitals (R1, VB, Vout is not: one)."""
    return [s for s in SYMBOL.findall(text) if not s.isdigit() and not re.fullmatch(r"\d+(\.\d+)?[a-zA-Z]{0,3}", s)]


def spoken(text: str) -> str:
    """The words the voice says: the text without its [[marks]]."""
    return " ".join(MARK.sub(" ", text).split())


def section_texts(page_html: str) -> dict[int, str]:
    """The visible text of each numbered section of the lesson page, and the title as section 0."""
    collector = _collect(page_html)
    texts: dict[int, list[str]] = {}
    for (text, role), section in zip(collector.segments, collector.sections):
        if role == "ui":
            continue
        number = int(section) if section.isdigit() else 0
        texts.setdefault(number, []).append(text)
    return {number: " ".join(parts) for number, parts in texts.items()}


def phrase_on(phrase: str, screen: str) -> bool:
    wanted = " ".join(tokens(phrase))
    return bool(wanted) and wanted in " ".join(tokens(screen))


def _mark_problem(action: dict, screen: str, steps: int) -> str:
    if "reveal" in action:
        count = action["reveal"]
        if not steps:
            return "this section has no list to reveal step by step"
        if not 1 <= count <= steps:
            return f"it reveals {count} parts, the section has {steps}"
        return ""
    if "highlight" in action:
        return "" if phrase_on(action["highlight"], screen) else f'"{action["highlight"][:80]}" is not on this screen'
    return "it has no action this video can do"


def check_script(beats: list[dict], source_texts: list[str], page_html: str, steps: dict[int, int],
                 strictness: float, max_seconds: float, seconds_per_word: float,
                 explanations: bool, headings: list[str] | None = None,
                 unspoken: set[int] | None = None, teacher: bool = False,
                 beat_words: int | None = None,
                 verified_numbers: dict[int, set[str]] | None = None,
                 max_explanations: int = MAX_EXPLANATIONS) -> tuple[list[dict], list[dict]]:
    """(checks, beats with every mark that can not be done removed, and explanations removed when
    they are not allowed). `steps` is how many parts each section can reveal one by one. `headings`
    are the lesson's section headings, which the lesson checks already allow, so the voice may say
    them. `unspoken` are sections the voice does not narrate (a quiz: the player asks it)."""
    screens = section_texts(page_html)
    source = Source(source_texts + [screens.get(0, "")] + list(headings or []), strictness)
    source.words |= {stem(word) for word in NARRATION_WORDS}
    allowed_numbers = number_set(source_texts)
    book_symbols = {s.lower() for text in source_texts + list(headings or []) for s in symbols(text)}
    # OCR reads a subscript apart ("V RC", "nV T"): a name is the book's when its letters stand together there.
    condensed = re.sub(r"\s+", "", " ".join(source_texts)).lower()

    def known_symbol(name: str) -> bool:
        return name.lower() in book_symbols or name.lower() in condensed

    added: list[dict] = []
    taught: list[dict] = []
    marks: list[dict] = []
    written: list[dict] = []
    cleaned: list[dict] = []
    words_said = 0
    for position, beat in enumerate(beats, start=1):
        at = f"Beat {position} (section {beat['section']})"
        text = spoken(beat["say"])
        words_said += len(tokens(text)) + len(tokens(beat.get("explain") or ""))
        permitted = allowed_numbers | (verified_numbers or {}).get(position, set())
        changed = [number for number in dict.fromkeys(numbers(text)) if number not in permitted]
        coverage = source.coverage(text)
        new_symbols = [s for s in dict.fromkeys(symbols(text)) if not known_symbol(s)] if teacher else []
        too_long = teacher and beat_words and len(tokens(text)) > beat_words * 1.3
        if too_long:
            # Gemini answered a repair by reciting a whole page of equations in one beat (200 words).
            added.append({"kind": "too_long", "beat": position,
                          "detail": f"{at} has {len(tokens(text))} words, at most {beat_words}: split it into two "
                                    "beats and explain each step in your own words instead of reading the equations out."})
        elif changed:
            added.append({"kind": "changed_number", "beat": position,
                          "detail": f'{at}: "{text[:160]}" says the number(s) {", ".join(changed[:5])}, '
                                    "which are not in the book."})
        elif new_symbols:
            added.append({"kind": "changed_symbol", "beat": position,
                          "detail": f'{at}: "{text[:160]}" names {", ".join(new_symbols[:5])}, which the book does not. '
                                    "Use the book's own names for quantities and parts."})
        elif teacher and coverage < strictness:
            # A teacher's own words around the book's facts: allowed, and listed for the lecturer.
            if coverage < TEACHER_COVERAGE:
                added.append({"kind": "added_text", "beat": position,
                              "detail": f'{at}: "{text[:160]}" is too far from the book ({coverage:.0%} of its '
                                        "words match). Explain the section's own step with its own terms."})
            else:
                taught.append({"kind": "teacher", "beat": position,
                               "detail": f'{at}, explained in the AI\'s words (numbers and names from the book): '
                                         f'"{text[:180]}"'})
        elif coverage < strictness:
            added.append({"kind": "added_text", "beat": position,
                          "detail": f'{at}: "{text[:160]}" is not from the book ({coverage:.0%} of its words '
                                    'match). Put your own explanation in "explain" instead.'})
        screen = screens.get(beat["section"], "")
        used = MARK.findall(beat["say"])
        kept_marks = {}
        for name in dict.fromkeys(used):
            action = beat["marks"].get(name)
            problem = "it has no action" if action is None else _mark_problem(action, screen, steps.get(beat["section"], 0))
            if problem:
                marks.append({"kind": "mark", "detail": f"{at}: mark [[{name}]] was removed, since {problem}."})
            else:
                kept_marks[name] = action
        for name in beat["marks"]:
            if name not in used:
                marks.append({"kind": "mark", "detail": f"{at}: mark [[{name}]] is never said, so it was removed."})
        say = MARK.sub(lambda m: m.group(0) if m.group(1) in kept_marks else "", beat["say"])
        explain = beat.get("explain") or ""
        if explain and not explanations:
            marks.append({"kind": "explain", "detail": f"{at}: an explanation was removed, since explanations "
                                                       "are switched off for this project."})
            explain = ""
        if explain and len(written) >= max_explanations:
            # Gemini wrote one for 17 beats of a chapter (run 72e01563): 17 approvals for one video.
            # A biology chapter keeps fewer (video_subject): the lecturer asked it to explain only a little.
            marks.append({"kind": "explain", "detail": f"{at}: an explanation was removed, since a chapter keeps "
                                                       f"at most {max_explanations}."})
            explain = ""
        if explain:
            written.append({"kind": "ai", "detail": f'New text, labelled AI added: "{explain[:180]}"',
                            "beat": position})
        cleaned.append({**beat, "say": " ".join(say.split()), "marks": kept_marks, "explain": explain})

    seconds = round(words_said * seconds_per_word, 1)
    covered = {beat["section"] for beat in beats}
    skipped = sorted(number for number in screens
                     if number and number not in covered and number not in (unspoken or set()))
    checks = [
        {"name": "narration_source", "label": "Narration comes from the book",
         "status": "fail" if added else "pass",
         "summary": f"{len(added)} beat(s) say something that is not in the book" if added
                    else "Every beat says only what is in the book",
         "findings": added[:25], "beats": sorted({item["beat"] for item in added})},
        {"name": "marks", "label": "Every mark can be shown",
         "status": "warn" if marks else "pass",
         "summary": f"{len(marks)} mark(s) or explanation(s) removed by code" if marks
                    else "Every mark has an action that can be shown",
         "findings": marks[:25]},
        {"name": "ai_text", "label": "AI written text",
         "status": "warn" if written or taught else "pass",
         "summary": (f"{len(taught)} beat(s) explained in the AI's words and {len(written)} explanation(s) need your "
                     "approval" if taught else f"{len(written)} explanation(s) in the model's own words need your approval")
                    if written or taught else "The narration has no text of the model's own",
         "findings": (taught + written)[:40], "taught": sorted({item["beat"] for item in taught})},
        {"name": "video_length", "label": "Chapter video stays within its length",
         "status": "fail" if seconds > max_seconds else "pass",
         "summary": f"About {seconds:.0f} seconds of narration, the limit is {max_seconds:.0f}",
         "findings": [] if seconds <= max_seconds else [{"kind": "too_long",
                      "detail": f"The script has {words_said} words, about {seconds:.0f} seconds. "
                                f"Say less so it fits in {max_seconds:.0f} seconds."}],
         "seconds": seconds},
        {"name": "sections_covered", "label": "Every section is narrated",
         "status": "warn" if skipped else "pass",
         "summary": f"Section(s) {', '.join(map(str, skipped))} have no narration" if skipped
                    else "Every section has narration",
         "findings": [{"kind": "skipped", "detail": f"Section {number} is not in the video."} for number in skipped]},
    ]
    return checks, cleaned
