"""Video mode: one narrated, animated and interactive video for each chapter of a book or deck,
after Papermorph (github.com/DozenTwelve/Papermorph, MIT). For each chapter:

  1. the lesson planner (pipeline._lesson_outcome) plans, renders and checks the chapter's lesson,
     with every check and repair of lesson mode. Its sections are what the video explains;
  2. the model writes the script, as Papermorph's "beats": what the voice says over each section,
     with [[marks]] before the words where something happens on screen. It may add a short
     explanation in its own words ("explain"), shown as "AI added" and listed for approval;
  3. checks/narration.py checks the script against the book, with the repair loop of a run;
  4. tts.py speaks each beat and gives the time of every word, so each mark has a time;
  5. the model writes each beat's animation as code for the stage engine, as Papermorph does
     (video_code.py). It is linted, run and measured (checks/animation.py); a beat that fails is
     repaired once, then plays the animation written by code (video_render.fallback_code);
  6. the whole chapter is measured once more, beat by beat (colors, text, overlap, blank);
  7. the interactive player (one HTML file), captions (.srt) and an MP4 are written. The MP4 is
     filmed frame by frame by seeking the stage, as Papermorph's export does; questions are left out.
"""
from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from . import board_math, video_subject, video_svg
from . import chapters as chapter_limits, claim_evidence, config, illustration, network_scene, visual_scene, operation_words, sync_check, icons, illustrated_video, math_scenes, images, lesson, storyboard, video_critic, video_art, video_director, video_measure as measure, video_visuals, web_video_art, prompts, readable, replies, semantic_scenes, tts, vector_scenes, video_code, video_plan, video_render
from .checks.animation import empty_stage, PROBE_JS, check_frames, labels
from .checks.closeness import number_set, numbers as numbers_in
from .checks import math_narration
from .checks.lesson_text import Source
from .checks.text_source import tokens
from .checks.narration import MARK, MAX_EXPLANATIONS, check_script, spoken
from .lesson import LessonPlan
from .llm import LLMError
from .lesson_render import render_lesson
from .schemas import Theme

FILES = ("video.html", "video.srt", "video.mp4", "script.json", "animation.json", "measure.json", "education_plan.json", "semantic-scenes.json")
# A mathematical chapter: no model drawn scene and no generated picture. Its equations are shown by code, worked
# step by step on the board and, for a network, on the network itself.
MATH_KNOBS = {"video_svg_scenes": False, "video_ai_images": False, "video_online_art": False}
MAX_MARK_ACTIONS = 12
MAX_PHRASE_CHARS = 80
MAX_EXPLAIN_CHARS = 400
CAPTION_WORDS = 10

SYSTEM_VIDEO = """You write the narration of a short animated explainer video for university students, one chapter of a book. While a voice reads your narration, an animation builds each section on screen: lists appear item by item, ideas are connected, terms light up.

Return one JSON object and nothing else:
{"beats": [{"section": 1, "say": "First, [[a]]the three stages of sleep. [[b]]Light sleep comes first.", "marks": {"a": {"highlight": "three stages of sleep"}, "b": {"reveal": 1}}, "explain": ""}]}

section  the number of a section, as numbered below. Section 0 is the title screen. Keep the sections in order. Leave out quiz sections: the video asks those questions itself.
say      {say_rule}
marks    put [[name]] right before the word where something should happen on screen, and give each name one action:
         {"highlight": "a phrase copied exactly from that section"} lights the phrase up while it is said;
         {"reveal": n} shows the first n parts of the section's list, so a list is built step by step.
explain  {explain_rule}

Open with the first idea the learner needs to understand. Limit the course title and administrative context to one
short opening sentence in total. Preserve each substantive source objective. Briefly connect each new beat to the
previous idea instead of repeating the title or reading a second outline.
Write in clear US English, including transitions and examples. Keep names and technical terminology as written.
The whole chapter is at most {seconds} seconds, about {total_words} words."""

EXPLAIN_ON = ("optional, at most one short sentence in your own words that helps a student understand the section, "
              "such as an everyday example. It is shown as AI added and checked by the lecturer. Use it in at most 3 "
              "beats of the whole chapter, only where it helps most, and leave it empty everywhere else.")
EXPLAIN_OFF = "always empty. Explanations are switched off."
MATH_TEACHING = """

For each worked math problem, start with what we want to find and what the symbols count or measure.
Break the reasoning into short beats. Ask the learner to notice the relevant cases, region or quantities in the
figure. Explain why we count, add, subtract, condition or integrate before saying the result in English.
Let the board carry formulas and intermediate arithmetic. Speak a key value only if it helps interpret the result.
For a magnitude or resultant, first identify the displacement and why it is broken into components. Explain what
combining those components measures before giving the source result. Use normalization only if the source explains it.
Use simple prompts such as "Which counts are inside this interval?" followed by the reason and the next action.
Introduce each exercise before solving it and finish it before moving on. Say each calculation once.
Check calculations, rounding, support, and whether a conditioning event has positive probability or density.
When printed answers disagree, use the independently verified calculation or explain the method without an unverified total.
Never copy broken PDF symbols, read long equation chains, or switch the language in an example."""
# Teacher narration (knob narration_style "teacher"): "say" explains like a teacher, its numbers and names the book's
# (checks/narration.py). Replaces the "say" rule of SYSTEM_VIDEO.
SAY_BOOK = ('what the voice says, one to three short sentences, at most {scene_words} words. Every fact, name and number '
            'in it comes from that section. Short guiding words such as "Let us look at", "Next" and "Notice" are welcome.')
SAY_TEACHER = ("what the voice says, at most {scene_words} words: explain the section like a teacher at the board, to a "
               "student seeing it for the first time. Say what this step does, why it is done, and how it connects to "
               "the step before. The screen writes each equation of the section beside its figure, so do not read the "
               "arithmetic out: name what is found, why, and from which parts, then its result (\"the divider R1 and R2 "
               "sets the base voltage, so we find Vth first: 1.36V\"). Use your own sentences, but every number, "
               "symbol and part name (R1, VB, 2N3904, 1kHz) exactly as the section writes it, in digits, and no fact "
               "the section does not give. Never read a heading or a list of labels aloud. One idea at a time: when "
               "a section lists several rules, examples or steps, give EACH its own beat in the list's order, saying "
               "what it states, why it holds or when it is used, and walking through the section's own example of it "
               "(\"log_2(8) = 3: we ask which power of 2 gives 8, and 2 cubed is 8\"). Never sum a list up in one "
               "sentence, and never name two rules in one breath.")

USER_VIDEO = """The chapter "{title}", as numbered sections of its lesson:

{plan}

Write the script."""

REPAIR_VIDEO = """Your script failed these automatic checks:

{findings}

Your previous reply:
{previous}

Fix it and return the corrected JSON in exactly the same format. Return nothing else."""
# Teacher narration: a refused beat is fixed by using the book's numbers and names, never by copying the page.
REPAIR_TEACHER = ("\n\nKeep explaining like a teacher in your own sentences: fix only the numbers and names the checks "
                  "name, using the section's own. Code cuts a long beat into shorter ones itself. Do not read the "
                  "equations or the page out.")


class VideoError(RuntimeError):
    """A chapter video that could not be made. The message is shown to the lecturer."""


def outline_of(spec: dict) -> list[str]:
    """The sections the video covers, for its cover and its closing scene: the headings of the plan, in order, without
    the quiz and without repeats ("1. What Is a Logarithm?" becomes "What Is a Logarithm?")."""
    out: list[str] = []
    for section in spec.get("sections") or []:
        heading = re.sub(r"^\s*\d{1,2}[.)]\s*", "", (section.get("heading") or "").strip())
        if heading and section.get("component") != "quiz" and heading not in out:
            out.append(heading)
    return out


def heading_of(spec: dict, number: int, title: str) -> str:
    """The heading a scene of section `number` shows: its own, or the one of the nearest section before it that has
    one (a callout or a list of points under "1. What Is a Logarithm?"), and the chapter's title only before any."""
    sections = spec.get("sections") or []
    for index in range(min(number, len(sections)) - 1, -1, -1):
        if (sections[index].get("heading") or "").strip():
            return sections[index]["heading"]
    return title


def values_of(knobs: dict) -> dict:
    return {"voice": knobs.get("video_voice", "edge"), "minutes": min(int(knobs.get("video_minutes", 6) or 6), chapter_limits.MAX_MINUTES),
            "scene_words": knobs.get("video_scene_words", 45), "explanations": bool(knobs.get("video_explanations", True)),
            "strictness": knobs.get("narration_strictness", 0.8), "mp4": bool(knobs.get("video_mp4", True)),
            "animation": knobs.get("video_animation", "model"), "fps": int(knobs.get("video_fps", 24)),
            "online_art": bool(knobs.get("video_online_art", False)),
            "ai_images": bool(knobs.get("video_ai_images", True)),
            "visuals": knobs.get("video_visuals", "balanced"),
            "questions": bool(knobs.get("video_questions", True)),
            "comprehension": float(knobs.get("video_comprehension", 2.5)),
            "teacher": knobs.get("narration_style", "book") == "teacher",
            "spoken": bool(knobs.get("video_spoken_words", True)),
            "max_explanations": int(knobs.get("video_max_explanations") or MAX_EXPLANATIONS)}


# Words for the ear (Razan, 29 November 2026): the voice read "v_be" and "≠" as they are printed. After the script
# passes its checks, one call rewrites each beat as a lecturer would SAY it; the script (captions of the book's names,
# the checks) is unchanged. Code keeps a rewrite only when its numbers and [[marks]] are the beat's and it is not much
# longer; any other beat is said by readable.for_voice.
SYSTEM_EAR = """You turn a video narration into words for a voice to speak aloud, smoothly, as the lecturer of this course
would say them in English. Keep the prose, the language and the meaning fixed. You get the course chapter's title, the lines of the book that use its symbols, and the narration.
For each line, rewrite only how symbols and notation are said, never what is said:
- a symbol is said by what it means in THIS chapter. Look it up in book_lines first: when a line names it ("VBE is the
  base to emitter voltage", "the collector current I_C"), say that name ("the base to emitter voltage"). The same
  letters mean different things in different courses, so the book's meaning wins over what you know. When book_lines
  do not name it, use the standard meaning in this chapter's subject only if you are sure, otherwise say its letters
  ("V B E", "I C"), never the word "underscore". Greek letters by name ("β" is "beta", "r_π" is "r pi");
- every symbol in words: "=" is "equals" or "is", ">" is "greater than", "<" is "less than";
- "≠" is "is different from", "≈" is "is about", "=" in a sentence is "is" or "equals", "→" is "gives" or "leads to",
  "≫" is "much larger than", "x^2" is "x squared", "a/b" is "a over b";
- part names that are a letter and a number stay as they are (R1, Q1, C2, 2N3904);
- keep every number in digits exactly as written (1.36, 0.7, 10), with its unit in words ("1.36 volts", "2 milliamps").
Keep every [[mark]] exactly once and in the same place. Add no fact, drop no fact, change no word that is not
notation: every ordinary word stays as written. Each line at most a few words longer.
Reply with JSON only: {"spoken": ["line 1", "line 2", ...]}, one line per input line, in order."""


def ear_check(said: str, ear: str) -> str | None:
    """Why the rewrite of one beat can not be spoken, or None when it can."""
    if not isinstance(ear, str) or not ear.strip():
        return "empty"
    if MARK.findall(ear) != MARK.findall(said):
        return "marks moved or lost"
    if sorted(numbers_in(spoken(ear))) != sorted(numbers_in(spoken(said))):
        return "numbers changed"
    if len(spoken(ear).split()) > len(spoken(said).split()) * 1.8 + 12:
        return "much longer"
    # Accept pronunciation expansions of notation, while keeping the approved prose in order.
    prose = re.sub(r"\b(?:V(?:th|out|in|ref|bias)|I(?:bias|ref|out|in)|R(?:th|eq))\b", "", spoken(said))
    ordinary = re.findall(r"(?<![A-Za-z0-9_])[A-Z]?[a-z]{2,}(?![A-Za-z0-9_])", prose)
    read = iter(re.findall(r"(?<![A-Za-z0-9_])[A-Za-z]{2,}(?![A-Za-z0-9_])", spoken(ear).lower()))
    if any(not any(word.lower() == candidate for candidate in read) for word in ordinary):
        return "explanation changed"
    return None


def symbol_lines(source_texts: list[str], beats: list[dict], limit: int = 6000) -> list[str]:
    """The book's lines that use a symbol of the narration (VBE, I_C, β, g_m), so the model learns what each one means in
    this course, not in another."""
    from .checks.narration import symbols

    said = " ".join(beat["say"] for beat in beats)
    names = {n.lower() for n in symbols(said)} | {m.lower() for m in re.findall(r"[A-Za-zα-ωΑ-Ω]+_\{?\w+\}?", said)}
    names |= {c for c in said if "Ͱ" <= c <= "Ͽ"}
    out, size = [], 0
    for line in dict.fromkeys(" ".join(t.split()) for t in source_texts):
        low = line.lower()
        if line and any(n in low for n in names) and size + len(line) < limit:
            out.append(line)
            size += len(line)
    return out


def for_the_ear(beats: list[dict], ask: Callable[[str, str, dict], object], title: str = "",
                source_texts: list[str] | None = None) -> tuple[list[str | None], list[str]]:
    """Each beat's narration as it is said (one call for the chapter), None where the rewrite was refused, and why.
    The model reads the chapter's title and the book's lines that use the symbols, so a symbol is said by what it means
    in this course."""
    lines = [beat["say"] for beat in beats]
    user = json.dumps({"chapter": title, "book_lines": symbol_lines(source_texts or [], beats), "lines": lines},
                      ensure_ascii=False)
    try:
        result = ask(SYSTEM_EAR, user, {"mode": "video_ear", "effort": "low"})
        reply, _ = replies.read_object(result.text)
        ears = reply.get("spoken") if isinstance(reply, dict) else None
    except LLMError:
        return [None] * len(beats), ["The pronunciation rewrite was unavailable. Used the approved narration."]
    except Exception as error:  # noqa: BLE001 - no rewrite: every beat is said by code
        return [None] * len(beats), [f"the words for the voice could not be made ({str(error)[:100]})"]
    if not isinstance(ears, list) or len(ears) != len(beats):
        return [None] * len(beats), ["the words for the voice did not match the beats"]
    out, notes = [], []
    for k, (said, ear) in enumerate(zip(lines, ears), start=1):
        why = ear_check(said, ear)
        out.append(None if why else " ".join(ear.split()))
        if why:
            notes.append(f"beat {k}: {why}, said by code")
    return out, notes


# -------------------------------------------------------------- the script
def _action(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    if "reveal" in value:
        try:
            return {"reveal": int(value["reveal"])}
        except (TypeError, ValueError):
            return None
    if isinstance(value.get("highlight"), str) and value["highlight"].strip():
        return {"highlight": " ".join(value["highlight"].split())[:MAX_PHRASE_CHARS]}
    return None


def parse_script(reply: str, last_section: int) -> tuple[list[dict] | None, list[str]]:
    """The beats in a reply, each {"section", "say", "marks", "explain"}. Anything else is dropped.
    None and the problems when the reply can not be used."""
    from .pipeline import _strip_fences      # pipeline imports this module
    def joined(pairs):
        # Gemini wrote {"beats": [...], "beats": [...], ...}, one key per section: plain JSON keeps only the
        # last, and a chapter of 8 beats became 1 (run boardvideo02). Lists under one key are joined in order.
        out: dict = {}
        for key, value in pairs:
            out[key] = out[key] + value if isinstance(value, list) and isinstance(out.get(key), list) else value
        return out

    try:
        text = _strip_fences(reply or "")
        start = text.find("{")
        if start < 0:
            raise ValueError("no JSON object")
        data, _ = json.JSONDecoder(object_pairs_hook=joined).raw_decode(text, start)
    except json.JSONDecodeError as error:
        return None, [f"The JSON is not valid: {error.msg} at character {error.pos}."]
    except ValueError:
        return None, ["The reply does not contain a JSON object."]
    data = replies.unescape_literal(data)          # row R118: Greek letters written as escape codes
    raw = data.get("beats") if isinstance(data, dict) else None
    if not isinstance(raw, list) or not raw:
        return None, ['The reply must be {"beats": [...]} with at least one beat.']
    beats, problems = [], []
    for position, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            problems.append(f"Beat {position} is not an object.")
            continue
        section = item.get("section")
        if isinstance(section, str) and section.strip().isdigit():
            section = int(section)
        if not isinstance(section, int) or isinstance(section, bool) or not 0 <= section <= last_section:
            problems.append(f"Beat {position} names section {section!r}. Use a number from 0 to {last_section}.")
            continue
        say = " ".join(str(item.get("say") or "").split())
        # Credit sentences are dropped, and a beat that only read a credit line is left out (row R99).
        if video_plan.CREDIT_LINE.search(say):
            say = video_plan.without_credits(say)
            if not spoken(say):
                continue
        if not spoken(say):
            problems.append(f"Beat {position} has nothing to say.")
            continue
        marks = {}
        for name, value in list((item.get("marks") or {}).items())[:MAX_MARK_ACTIONS] if isinstance(item.get("marks"), dict) else []:
            action = _action(value)
            if action and MARK.fullmatch(f"[[{name}]]"):
                marks[str(name)] = action
        explain = " ".join(str(item.get("explain") or "").split())[:MAX_EXPLAIN_CHARS]
        beat = {"section": section, "say": say, "marks": marks, "explain": explain}
        if scene := video_plan.parse_scene(item.get("scene")):
            beat["scene"] = scene
        if planned := illustrated_video.visual_plan(item.get("visual")):
            beat["visual"] = planned
        if picture := video_visuals.picture_text(item.get("picture")):
            beat["picture"] = picture
        beats.append(beat)
    if problems:
        return None, problems
    return beats, []


def format_check(problems: list[str]) -> dict:
    return {"name": "format", "label": "Script can be read", "status": "fail" if problems else "pass",
            "summary": "; ".join(problems[:3]) if problems else "The script is valid JSON in the right format",
            "findings": [{"kind": "format", "detail": problem} for problem in problems[:10]]}


def steps_of(spec: dict) -> dict[int, int]:
    """How many parts each section can reveal one by one: its list items, table rows or groups."""
    counts = {}
    for position, section in enumerate(spec.get("sections") or [], start=1):
        counts[position] = len(section.get("items") or section.get("rows") or section.get("groups") or [])
    return counts


def check_beats(beats: list[dict], spec: dict, source_texts: list[str], page_html: str,
                values: dict) -> tuple[list[dict], list[dict]]:
    sections = spec.get("sections") or []
    content = values.get("education_plan")
    verified_numbers = {n: number_set([item["equation"] for item in video_plan.board_calculations(beat, content)])
                        for n, beat in enumerate(beats, 1)} if content else None
    explained = []
    if values.get("teacher") and values.get("explanations"):
        # Row R116: a worked exercise read as bare equations failed every beat. Code names the operation in an
        # added explanation (fixed words, no numbers), shown as AI added.
        beats = [dict(beat) for beat in beats]
        explained = operation_words.explain_bare_equations(beats, math_narration.equation_dump)
    checks, cleaned = check_script(beats, source_texts, page_html, steps_of(spec), values["strictness"],
                        values["minutes"] * 60, tts.MOCK_SECONDS_PER_WORD, values["explanations"],
                        headings=[s.get("heading") or "" for s in sections],
                        unspoken={n for n, s in enumerate(sections, start=1) if s.get("component") == "quiz"},
                        teacher=bool(values.get("teacher")), beat_words=int(values["scene_words"]),
                        verified_numbers=verified_numbers,
                        max_explanations=values.get("max_explanations", MAX_EXPLANATIONS))
    if content:
        if values.get("diagram_tour"):
            cleaned = video_subject.tour_objectives(cleaned, values["diagram_tour"])
        cleaned, tidied = video_plan.tidy_scenes(cleaned, content)
        findings = video_plan.check_scenes(cleaned, content)
        checks.append({"name": "education_scenes", "label": "Scene plan and verified claims",
                       "status": "fail" if findings else "warn" if tidied else "pass",
                       "summary": f"{len(findings)} scene(s) need revision" if findings else
                                  f"Scenes cite checked claims ({len(tidied)} fixed by code)" if tidied else
                                  "Scenes cite checked claims",
                       "findings": (findings + [{"kind": "scene_tidy", "detail": t} for t in tidied])[:25]})
    if content or math_scenes.looks_mathematical(" ".join(source_texts)):
        conflicts = math_narration.source_conflicts(source_texts)
        findings = []
        support_by_section = values.get("density_support", {})
        for number, beat in enumerate(cleaned, 1):
            for text in (beat["say"], beat["explain"]):
                # The beat's own explanation explains its equation (row R116): the rule is about the beat.
                explain = bool(values.get("teacher")) and not (text is beat["say"] and math_narration.explains(beat["explain"]))
                result = math_narration.check(text, conflicts, explain=explain,
                                              support=support_by_section.get(beat["section"]))
                if result:
                    kind, detail = result
                    findings.append({"kind": kind, "beat": number, "detail": f"Beat {number}: {detail}"})
        checks.append({"name": "math_narration", "label": "Math reasoning and accuracy",
                       "status": "fail" if findings else "warn" if explained else "pass",
                       "summary": f"{len(findings)} issue(s) to revise" if findings else
                                  f"{len(explained)} bare equation(s) explained by code" if explained else
                                  "Math narration passed its checks",
                       "findings": (findings + [{"kind": "explained_by_code", "beat": n,
                                                 "detail": f"Beat {n}: the step is named in an added explanation."}
                                                for n in explained])[:25]})
    return checks, cleaned


def split_long(beats: list[dict], words: int) -> list[dict]:
    """Teacher narration: a beat longer than `words` cut into beats of whole sentences, in order, in the same
    section; each mark stays with its sentence and the explanation with the first part. A worked example needs
    130 words, and Gemini, told to shorten it, dropped the explaining and listed the steps (run 009334b07075)."""
    out = []
    for beat in beats:
        if len(tokens(spoken(beat["say"]))) <= words:
            out.append(beat)
            continue
        parts: list[str] = [""]
        for sentence in re.split(r"(?<=[.!?])\s+", beat["say"]):
            if parts[-1] and len(tokens(spoken(parts[-1] + " " + sentence))) > words:
                parts.append("")
            parts[-1] = (parts[-1] + " " + sentence).strip()
        for k, part in enumerate(p for p in parts if p):
            names = set(MARK.findall(part))
            out.append({**beat, "say": part, "marks": {n: a for n, a in beat["marks"].items() if n in names},
                        "explain": beat["explain"] if k == 0 else ""})
    return out


# Pace (logarithms sheet, 29 November 2026): five rules were named in one beat of 15 seconds and the student could
# not follow. A section that lists several things gets at least PACE_WORDS words of narration for each of them.
PACE_WORDS = 22
# Checks that ask the repair for a better script but, still failing after it, only warn: a fast,
# crowded or long video, flagged for the lecturer, is better than none (pace; video_subject.tour_check;
# video_length: a chapter 43 seconds over its 3 minutes was not made at all, benchmark 2 December 2026).
SOFT_CHECKS = ("pace", "tour_parts", "video_length")


def pace_check(beats: list[dict], spec: dict) -> dict:
    """Sections whose list (items, table rows, groups) is narrated too fast to be explained."""
    said: dict[int, int] = {}
    for beat in beats:
        said[beat["section"]] = said.get(beat["section"], 0) + len(tokens(spoken(beat["say"])))
    findings = []
    for number, count in steps_of(spec).items():
        section = (spec.get("sections") or [])[number - 1]
        if count < 3 or section.get("component") == "quiz" or number not in said:
            continue
        if said[number] < PACE_WORDS * count:
            findings.append({"kind": "rushed", "section": number,
                             "detail": f'Section {number} ("{section.get("heading", "")}") lists {count} things but '
                                       f"its narration has {said[number]} words, too fast to follow: give each one "
                                       f"its own beat of about {PACE_WORDS} words or more, saying what it states "
                                       "and walking through the section's example of it."})
    return {"name": "pace", "label": "Pace", "status": "fail" if findings else "pass",
            "summary": f"{len(findings)} section(s) rushed" if findings else "Every listed section is explained one item at a time",
            "findings": findings}


def evaluate(reply: str, spec: dict, source_texts: list[str], page_html: str, values: dict) -> dict:
    last = len(spec.get("sections") or [])
    beats, problems = parse_script(reply, last)
    if beats is None:
        return {"raw": reply, "beats": None, "checks": [format_check(problems)]}
    if values.get("teacher"):
        beats = split_long(beats, int(values["scene_words"]))
    checks, cleaned = check_beats(beats, spec, source_texts, page_html, values)
    if values.get("teacher"):
        checks.append(pace_check(cleaned, spec))
    if values.get("diagram_tour"):
        checks.append(video_subject.tour_check(cleaned, values["diagram_tour"]))
    return {"raw": reply, "beats": cleaned, "checks": [format_check([])] + checks}


def book_narration(beat: dict, spec: dict, slides: list, title: str, words: int, include_notes: bool,
                   used: set[str] | None = None) -> dict:
    """A beat narrated by code: the words of the slides its section came from, read as they are in the
    book. Used for a beat whose own narration still failed the book check after the repair (run
    72e01563: Gemini paraphrased 11 beats of a chapter and the whole chapter made no video).

    Only lines a person would read out (readable.speakable): the labels of a drawn circuit and the pieces of a
    formula were read as "V. 1. Circuit: Vcc Vcc. Vcc. V1 15..." (run c87547d00f88). The lines that share most
    words with the section come first, and a line already read by an earlier beat (`used`) is not read again:
    two sections of one slide both read its first lines. With nothing left, the section's heading alone."""
    used = used if used is not None else set()
    section = {} if beat["section"] == 0 else (_section(spec, beat["section"]) or {})
    heading = readable.clean(section.get("heading") or "") if section else ""
    if beat["section"] == 0:
        texts = [spec.get("title") or title]
    else:
        numbers = set(section.get("source_slides") or [])
        lines = [readable.clean(text) for slide in slides if slide.number in numbers
                 for text in slide.source_texts(include_notes)]
        lines = [line for line in dict.fromkeys(lines) if readable.speakable(line) and line not in used]
        about = set(re.findall(r"[a-z]{4,}", " ".join([heading, *video_render._items(section)]).lower()))
        share = [len(about & set(re.findall(r"[a-z]{4,}", line.lower()))) for line in lines]
        ranked = sorted((k for k in range(len(lines)) if share[k]), key=lambda k: -share[k])[:6] or list(range(len(lines)))[:3]
        texts = [lines[k] for k in sorted(ranked)] or [heading or title]
    said = []
    for text in texts:
        line = " ".join(str(text).split())
        if not line:
            continue
        used.add(line)
        said.append(line if line[-1] in ".!?:" else line + ".")
        if sum(len(s.split()) for s in said) >= words:
            break
    say = " ".join(" ".join(said).split()[:words]) or (spec.get("title") or title)
    return {**beat, "say": say, "marks": {}, "narrated_by": "code"}


def book_section(section: dict | None, slides: list, book: Source, include_notes: bool) -> dict | None:
    """A lesson section as the fallback animation draws it: its items when their words are the book's,
    else the lines of the slides it came from. Gemini's lesson plans reword a line ("An Agent is an
    autonomous system that observes, reasons, and acts") and the fallback drew it as it was, so the stage
    showed text that is not in the book (run 8fd7e80e, beat 3). The heading stays: a short label."""
    if section is None:
        return None
    numbers = set(section.get("source_slides") or [])
    heading = section.get("heading") or ""
    # Four words are enough to fail the stage check ("The Role of the Sodium-Potassium Pump", 25% of its words in
    # the book, run ebdffcfd5b6d): any heading of three words or more must be the book's.
    if not set(numbers_in(heading)) <= book.numbers or (len(heading.split()) >= 3 and not book.covers(heading)):
        # A whole reworded sentence as the heading (run dbd8c68db7d4, beat 3): the slide's own title instead.
        titles = [slide.title for slide in slides if slide.number in numbers and slide.title]
        section = {**section, "heading": titles[0] if titles else ""}
    texts = video_render._items(section)
    kept = [text for text in texts if book.covers(text) and set(numbers_in(text)) <= book.numbers]
    if texts and len(kept) == len(texts):
        return section
    # Only lines a person would read: a drawn circuit's labels and the pieces of a formula are not drawn as
    # points ("R1 27k", "V. mA. mV."; run c87547d00f88). The slide's picture shows them where they belong.
    lines = [readable.clean(text) for slide in slides if slide.number in numbers
             for text in slide.source_texts(include_notes) if text != slide.title and readable.speakable(text)]
    return {**section, "text": "", "rows": [], "groups": [],
            "items": [{"title": text} for text in (lines or kept)]}


def narration_check(beats: list[dict]) -> dict:
    by_code = sum(1 for beat in beats if beat.get("narrated_by") == "code")
    return {"name": "narration", "label": "Narration written by the model",
            "status": "warn" if by_code else "pass",
            "summary": f"{len(beats) - by_code} of {len(beats)} beat(s) narrated by the model, {by_code} read "
                       "from the book by code" if by_code else f"All {len(beats)} beat(s) narrated by the model",
            "findings": [{"kind": "book", "detail": f"Beat {n}: the model's words failed the book check, so the "
                                                    "voice reads the slides as they are."}
                         for n, beat in enumerate(beats, start=1) if beat.get("narrated_by") == "code"][:25],
            "model": len(beats) - by_code, "code": by_code}


def read_failing_beats(best: dict, spec: dict, slides: list, title: str, source_texts: list[str], page_html: str,
                       values: dict, include_notes: bool) -> dict:
    """When the only failure left is beats whose words are not from the book, those beats are read from
    the book by code and the script is checked again. Otherwise the outcome is returned unchanged."""
    failing = [check for check in best["checks"] if check["status"] == "fail"]
    if values.get("education_plan") or best["beats"] is None or [check["name"] for check in failing] != ["narration_source"]:
        return best
    wrong = set(failing[0].get("beats") or [])
    used: set[str] = set()              # a line read by one beat is not read again by the next (one slide, two sections)
    beats = [book_narration(beat, spec, slides, title, values["scene_words"], include_notes, used) if n in wrong
             else beat for n, beat in enumerate(best["beats"], start=1)]
    checks, cleaned = check_beats(beats, spec, source_texts, page_html, values)
    for beat, before in zip(cleaned, beats):
        if before.get("narrated_by"):
            beat["narrated_by"] = before["narrated_by"]
    return {**best, "beats": cleaned, "checks": [format_check([])] + checks + [narration_check(cleaned)]}


# Checks whose findings name single beats: when only these fail, the failing beats can be left out (row R98).
BEAT_CHECKS = {"education_scenes", "math_narration", "narration_source", "marks"}


def _failing_beats(checks: list[dict]) -> set[int] | None:
    """The beats named by failing beat level checks, or None when a chapter level check fails."""
    beats: set[int] = set()
    for check in checks:
        if check["status"] != "fail":
            continue
        if check["name"] not in BEAT_CHECKS:
            return None
        named = set(check.get("beats") or []) | {f["beat"] for f in check.get("findings") or [] if isinstance(f.get("beat"), int)}
        if not named:
            return None
        beats |= named
    return beats


def drop_failing_beats(best: dict, spec: dict, source_texts: list[str], page_html: str, values: dict,
                       rounds: int = 2) -> tuple[dict, list[dict]]:
    """After the repairs, beats that still fail a beat level check are left out (and listed) when at least half the
    beats survive, so one bad scene no longer costs the whole chapter (CNN chapters 1 and 2, row R98)."""
    dropped: list[dict] = []
    for _ in range(rounds):
        failing = _failing_beats(best["checks"])
        if not failing or best["beats"] is None:
            break
        keep = [b for n, b in enumerate(best["beats"], 1) if n not in failing]
        if len(keep) * 2 < len(best["beats"]) or not keep:
            break
        reasons = {f["beat"]: f["detail"] for c in best["checks"] if c["status"] == "fail"
                   for f in c.get("findings") or [] if isinstance(f.get("beat"), int)}
        dropped += [{"say": b["say"][:200], "section": b["section"], "reason": reasons.get(n, "failed a check")}
                    for n, b in enumerate(best["beats"], 1) if n in failing]
        checks, cleaned = check_beats(keep, spec, source_texts, page_html, values)
        best = {**best, "beats": cleaned, "checks": [format_check([])] + checks + [narration_check(cleaned)]}
    if dropped:
        best["checks"].append({"name": "dropped_beats", "label": "Scenes left out", "status": "warn",
                               "summary": f"{len(dropped)} scene(s) still failed after repair and were left out",
                               "findings": [{"kind": "dropped", "detail": f"Section {d['section']}: {d['reason']}"}
                                            for d in dropped][:25]})
    return best, dropped


def _fails(checks: list[dict]) -> int:
    return sum(1 for check in checks if check["status"] == "fail")


def write_script(spec: dict, title: str, source_texts: list[str], page_html: str, values: dict,
                 ask: Callable[[str, str, dict], object], repair_loops: int) -> tuple[dict, list[dict]]:
    """The model writes the script, then the repair loop: (best outcome, attempts). `ask(system, user,
    context)` makes one model call and returns its LLMResult; LLMError is left to the caller."""
    from .llm import LLMError
    total_words = int(values["minutes"] * 60 / tts.MOCK_SECONDS_PER_WORD)
    say_rule = (SAY_TEACHER if values.get("teacher") else SAY_BOOK).replace("{scene_words}", str(values["scene_words"]))
    system = prompts.fill(SYSTEM_VIDEO, {"scene_words": str(values["scene_words"]), "seconds": str(values["minutes"] * 60),
                                         "total_words": str(total_words), "say_rule": say_rule,
                                         "explain_rule": EXPLAIN_ON if values["explanations"] else EXPLAIN_OFF})
    if values.get("animation") == "illustrated":
        system += math_scenes.PROMPT
        system += """

Also give each scene a visual field, for example
{"kind": "steps", "nodes": [{"label": "Read data", "icon": "book"}, {"label": "Decision making", "icon": "branch"}]}.
Decide what drawing would explain the idea even when no picture is supplied.
Use concept for one visual metaphor, steps for a process, or compare for contrasting ideas.
Choose one to four short labels copied exactly from the narrated section.
Optionally put "callout": {"text": "one short source phrase", "mark": "a"} inside visual.
The phrase should explain a key point beyond the heading and contain 2 to 12 words.
The mark must be a narration mark near the words being explained. Leave out the callout when it would repeat what's shown.
Icons: agent, code, book, chart, compass, dial, layers, branch, target, atom, nucleus, proton, neutron, electron.
Use a dial for a parameter, layers for a stack, or a branch for a choice.
Do not write coordinates, equations, colors, or code in visual.
The app preserves original figures and equations on its own."""
        if values.get("ai_images"):
            many = {"few": "only where a picture clearly helps", "many": "for almost every scene"}.get(
                values.get("visuals", "balanced"), "for most scenes that explain an idea")
            system += f"""

Also give a "picture" field {many}: one plain sentence of at most 25 words saying what a picture
would show to help a student see the idea, for example "a cube built from 64 small cubes, four on each side".
Describe only what the narration is about. No words, letters, numbers or labels in the picture.
Leave it out for a scene whose section has its own figure."""
    user = prompts.fill(USER_VIDEO, {"title": title, "plan": lesson.numbered_plan(spec)})
    if values.get("diagram_tour"):
        system += prompts.fill(video_subject.TOUR_PROMPT, {
            "labels": "\n".join(f"{n}. {label}" for n, label in enumerate(values["diagram_tour"], 1)),
            "explains": str(values.get("max_explanations", MAX_EXPLANATIONS))})
    if math_scenes.looks_mathematical(" ".join(source_texts)):
        if values.get("teacher"):
            system += MATH_TEACHING
        corrections = math_narration.source_conflicts(source_texts)
        if corrections and not values.get("education_plan"):
            user += "\n\nChecked calculations that disagree with the worksheet:\n" + "\n".join(
                f"- {item.calculation} (the worksheet prints {item.printed})." for item in corrections[:10])
    if re.search(r"\b(?:vector algebra|position vector|differential volume|planes intersection)\b",
                 " ".join(source_texts), re.I):
        system += ("\nFor Cartesian vectors, describe the supplied point and how to reach it along x, y and z "
                   "before moving to the resultant. Describe the perpendicular planes, differential length, "
                   "areas and volume in separate beats. State the original coordinates and the dimensions in "
                   "the same order the drawing builds them. For a worked Cartesian vector, introduce a_x, a_y and a_z "
                   "as the unit directions. Explain one signed component at a time in x, y, z order. Say each source "
                   "value next to its direction, using a short phrase such as 'move 3 units along x'. End by connecting "
                   "the origin to the point and explaining why the components add to the position vector. Preserve the "
                   "source example and skip that example when the source does not give a point.")
    if content := values.get("education_plan"):
        system += video_plan.SCENES
        if mechanism := values.get("semantic_system"):
            system += "\n" + semantic_scenes.PROMPTS[mechanism["system"]]
            system += ("\nEach beat teaches one numbered section. All scene claim_ids must be in that section's "
                       "allowed list below, even when two sections cite the same PDF page. Use separate beats "
                       "for claims in different lists. On repair, check every beat against the list again.")
            allowed: dict[int, list[str]] = {}
            for claim_id, claim in content["approved"].items():
                allowed.setdefault(claim["section"], []).append(claim_id)
            user += "\n\nClaim IDs allowed per section:\n" + "\n".join(
                f"Section {n}: {', '.join(ids)}" for n, ids in sorted(allowed.items()))
        user += "\n\nChecked content and objectives. Content requiring review may not be narrated as fact:\n" + json.dumps(
            {key: content[key] for key in ("subject", "level", "topics", "approved", "findings")}, ensure_ascii=False)
    listed_art = video_art.prompt_of(values.get("art_choices", {}))
    if listed_art:
        system += "\nYou may add visual.asset as one of the asset IDs offered for this section. Use it only to clarify what is narrated. Avoid repeating the same illustration. Omit it when the built-in animation explains the idea better."
        user += "\n\nAvailable local SVGs:\n" + listed_art
    context = {"mode": "video_script", "spec": spec, "scene_words": values["scene_words"],
               "explanations": values["explanations"], "repair": False, "attempt": 0}
    if values.get("education_plan"):
        context |= {"response_schema": video_plan.response_schema(video_plan.Script), "effort": "low"}
    result = ask(system, user, context)
    best = evaluate(result.text, spec, source_texts, page_html, values)
    attempts = [_attempt(result, "generate", best["checks"])]
    unreadable_retry = True        # a reply that is not valid JSON gets one more try (a teacher script broke twice)
    while _fails(best["checks"]) and (repair_loops > 0 or (unreadable_retry and best["beats"] is None)):
        if repair_loops > 0:
            repair_loops -= 1
        else:
            unreadable_retry = False
        findings = "\n".join(f"- [{c['label']}] {f['detail']}" for c in best["checks"] if c["status"] == "fail"
                             for f in c["findings"][:6])
        repair = prompts.fill(REPAIR_VIDEO, {"findings": findings, "previous": best["raw"][:12000]}) + (
            REPAIR_TEACHER if values.get("teacher") else "")
        try:
            result = ask(system, user + "\n\n" + repair, {**context, "repair": True, "attempt": len(attempts)})
        except LLMError as error:
            attempts.append({"kind": "repair", "note": f"Repair call failed: {error}", "input_tokens": 0,
                             "output_tokens": 0, "latency": 0.0, "raw": "", "checks": {}})
            break
        candidate = evaluate(result.text, spec, source_texts, page_html, values)
        attempts.append(_attempt(result, "repair", candidate["checks"]))
        if _fails(candidate["checks"]) <= _fails(best["checks"]) and candidate["beats"] is not None:
            best = candidate
    # Sections the script left out: Gemini narrated 12 of the 21 sections of a BJT chapter and stopped (run
    # bjtvideo01). It is asked once for the missing ones; the new script is kept when it covers more and fails
    # no more checks than before.
    missing = skipped_sections(best)
    if missing and best["beats"] is not None:
        heads = [f"{n} ({(spec.get('sections') or [])[n - 1].get('heading', '')})" for n in missing[:20]
                 if 0 < n <= len(spec.get("sections") or [])]
        repair = prompts.fill(REPAIR_VIDEO, {
            "findings": f"- Sections {', '.join(heads)} have no narration. Keep every beat you wrote and add beats "
                        "for these sections, in order, so the video covers the whole chapter.",
            "previous": best["raw"][:12000]}) + (REPAIR_TEACHER if values.get("teacher") else "")
        try:
            result = ask(system, user + "\n\n" + repair, {**context, "repair": True, "attempt": len(attempts)})
            candidate = evaluate(result.text, spec, source_texts, page_html, values)
            attempts.append(_attempt(result, "coverage", candidate["checks"]))
            best = prefer_coverage(best, candidate, missing, spec, source_texts, page_html, values)
        except LLMError as error:
            attempts.append({"kind": "coverage", "note": f"Coverage call failed: {error}", "input_tokens": 0,
                             "output_tokens": 0, "latency": 0.0, "raw": "", "checks": {}})
    # Approved steps the script did not narrate: run e0ede4d084e0 taught 5 of 14 approved claims in 85 seconds, and
    # the drawing had nothing to show for the rest. Asked once, kept when it narrates more and fails no more checks.
    content = values.get("education_plan")
    uncited = uncited_claims(best.get("beats"), content)
    if content and uncited and best["beats"] is not None and len(uncited) * 4 >= len(content["approved"]):
        listed = "\n".join(f"  {cid}: {content['approved'][cid].get('statement', '')[:160]}" for cid in uncited[:25])
        repair = prompts.fill(REPAIR_VIDEO, {
            "findings": "- These approved claims are not narrated by any beat. Keep every beat you wrote and add one "
                        "beat for each, in order, citing its claim ID in scene.claim_ids and explaining the step:\n"
                        + listed,
            "previous": best["raw"][:12000]}) + (REPAIR_TEACHER if values.get("teacher") else "")
        try:
            result = ask(system, user + "\n\n" + repair, {**context, "repair": True, "attempt": len(attempts)})
            candidate = evaluate(result.text, spec, source_texts, page_html, values)
            attempts.append(_attempt(result, "claims", candidate["checks"]))
            best = prefer_claims(best, candidate, uncited, content, spec, source_texts, page_html, values)
        except LLMError as error:
            attempts.append({"kind": "claims", "note": f"Claim coverage call failed: {error}", "input_tokens": 0,
                             "output_tokens": 0, "latency": 0.0, "raw": "", "checks": {}})
    if content and best.get("beats") is not None:
        left = uncited_claims(best["beats"], content)
        best["checks"].append({"name": "claims_covered", "label": "Approved steps narrated",
                               "status": "warn" if left else "pass",
                               "summary": f"{len(content['approved']) - len(left)} of {len(content['approved'])} "
                                          "approved claims narrated",
                               "findings": [{"kind": "uncited", "detail": f"{cid} is not narrated: "
                                             f"{content['approved'][cid].get('statement', '')[:120]}"} for cid in left[:25]]})
    # A script still rushed after its repairs is made all the same, flagged for the lecturer: no video at all
    # would be worse than a fast one.
    for check in best.get("checks") or []:
        if check["name"] in SOFT_CHECKS and check["status"] == "fail":
            check["status"] = "warn"
    return best, attempts


def prefer_coverage(best: dict, candidate: dict, missing: list[int], spec: dict, source_texts: list[str],
                    page_html: str, values: dict) -> dict:
    """The coverage attempt is kept when it narrates more sections. CNN chapter 2 kept a one beat script covering
    1 of 17 sections because the coverage attempt had two failing beats (row R106): those beats are left out first,
    and a rushed pace only warns, as it does for the final script."""
    if candidate["beats"] is None or len(skipped_sections(candidate)) >= len(missing):
        return best
    for check in candidate["checks"]:
        if check["name"] in SOFT_CHECKS and check["status"] == "fail":
            check["status"] = "warn"
    if _fails(candidate["checks"]) > _fails(best["checks"]):
        candidate, _ = drop_failing_beats(candidate, spec, source_texts, page_html, values)
    if _fails(candidate["checks"]) <= _fails(best["checks"]) and len(skipped_sections(candidate)) < len(missing):
        return candidate
    return best


def _explain_images(visual, n: int, beat: dict, figures: dict, source: str, ask, record: dict,
                    web_credit: dict | None = None):
    """Resolve each image part of a beat's visual (a deck figure, or a Commons search) and explain it with labels a
    vision call places; an image that can not be found, or does not show the narration's idea, is left out with the
    labels that point at it. Returns (visual, attempts, notes)."""
    import base64
    from . import commons_images
    attempts, notes, keep = [], [], []
    dropped = set()
    for part in visual.parts:
        if part.kind != "image":
            keep.append(part)
            continue
        key, credit, found = part.figure if part.figure in figures else "", "", None
        if key in (web_credit or {}):                          # a ready image found by code before planning
            found = web_credit[key]
            credit = found["credit"]
        if not key and part.query:
            found = commons_images.lookup(part.query)
            if found:
                key = f"commons:{n}:{part.id}"
                figures[key] = found["uri"]
                credit = found["credit"]
        if not key:
            dropped.add(part.id)
            notes.append({"kind": "image_not_found", "beat": n, "detail": f"Beat {n}: no free image for '{part.query or part.figure}'."})
            continue
        png = video_critic.small_png(base64.b64decode(figures[key].split(",", 1)[1]))
        fits, spots, tried = visual_scene.annotate(png, re.sub(r"\[\[\w\]\]", "", beat.get("say", "")), source, ask)
        attempts += tried
        if not fits:
            dropped.add(part.id)
            notes.append({"kind": "image_not_fitting", "beat": n, "detail": f"Beat {n}: the image did not show the narration's idea."})
            continue
        resolved = part.model_copy(update={"figure": key, "credit": credit})
        keep.append(resolved)
        visual = visual_scene.explain_image(visual.model_copy(update={"parts": keep}), resolved, spots)
        keep = list(visual.parts)
        if found:
            record.setdefault("web_illustrations", {})[str(n)] = {k: found[k] for k in ("title", "source", "license", "artist")}
    keep = [p for p in keep if p.id not in dropped and p.to not in dropped and p.source not in dropped]
    steps = [s.model_copy(update={"show": [i for i in s.show if i not in dropped]}) for s in visual.steps]
    return visual.model_copy(update={"parts": keep, "steps": steps}), attempts, notes


def uncited_claims(beats: list[dict] | None, content: dict | None) -> list[str]:
    """Approved claims no beat cites, in plan order."""
    if not beats or not content:
        return []
    cited = {cid for beat in beats for cid in (beat.get("scene") or {}).get("claim_ids") or []}
    return [cid for cid in content.get("approved") or {} if cid not in cited]


def prefer_claims(best: dict, candidate: dict, uncited: list[str], content: dict, spec: dict, source_texts: list[str],
                  page_html: str, values: dict) -> dict:
    """The claim coverage attempt is kept when it narrates more approved claims and fails no more checks (its failing
    beats left out first, a rushed pace only warning), as prefer_coverage does for sections."""
    if candidate["beats"] is None or len(uncited_claims(candidate["beats"], content)) >= len(uncited):
        return best
    for check in candidate["checks"]:
        if check["name"] in SOFT_CHECKS and check["status"] == "fail":
            check["status"] = "warn"
    if _fails(candidate["checks"]) > _fails(best["checks"]):
        candidate, _ = drop_failing_beats(candidate, spec, source_texts, page_html, values)
    if (_fails(candidate["checks"]) <= _fails(best["checks"])
            and len(uncited_claims(candidate["beats"], content)) < len(uncited)):
        return candidate
    return best


def skipped_sections(outcome: dict) -> list[int]:
    """The sections the script has no beat for, from its sections_covered check."""
    check = next((c for c in outcome.get("checks") or [] if c["name"] == "sections_covered"), None)
    if not check or check["status"] == "pass":
        return []
    return sorted({int(n) for f in check.get("findings") or [] for n in re.findall(r"Section (\d+)", f.get("detail", ""))})


def _attempt(result, kind: str, checks: list[dict]) -> dict:
    from .llm import lifecycle
    return {"kind": kind, "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
            "latency": result.latency, "raw": result.text[:20000], **lifecycle(result),
            "checks": {check["name"]: check["status"] for check in checks}}


# ---------------------------------------------------------------- captions
def captions(words: list[tuple[str, float, float]], text: str, duration: float) -> list[dict]:
    if not words:
        return [{"at": 0.0, "end": duration, "text": text}]
    lines = []
    for start in range(0, len(words), CAPTION_WORDS):
        chunk = words[start:start + CAPTION_WORDS]
        lines.append({"at": chunk[0][1], "end": chunk[-1][2], "text": " ".join(word for word, _, _ in chunk)})
    return lines


def book_words(cues: list[dict], book: str) -> list[dict]:
    """The same captions with the book's own words: each book word goes to the caption where the voice says it.
    The captions were cut from the voice's words, so a subtitle read 'Z 1 superscript 2 equals 0.48' for the
    book's 'Z_1^(2) = 0.48', although the setting promises that captions keep the book's symbols (phase 6).
    When the voice reworded the line (words for the voice), the book's words are shared out in proportion."""
    tokens = book.split()
    if not cues or not tokens:
        return cues
    sizes = [len(cue["text"].split()) for cue in cues]
    total = sum(sizes)
    said = [len(readable.for_voice(token).split()) for token in tokens]
    starts, position = [], 0
    for count in said:
        starts.append(position)
        position += count
    if position != total:                      # reworded: proportional positions
        starts = [round(i * total / len(tokens)) for i in range(len(tokens))]
    bounds, position = [], 0
    for size in sizes:
        position += size
        bounds.append(position)
    groups = [[] for _ in cues]
    for token, at in zip(tokens, starts):
        groups[next((k for k, bound in enumerate(bounds) if at < bound), len(cues) - 1)].append(token)
    return [{**cue, "text": " ".join(group) or cue["text"]} for cue, group in zip(cues, groups)]


def _book_cues(cues: list[dict], beat: dict) -> list[dict]:
    """A beat's captions in the book's words (narration) and the explanation's own words (marked AI added)."""
    said = [cue for cue in cues if not cue.get("ai")]
    added = [cue for cue in cues if cue.get("ai")]
    return book_words(said, spoken(beat["say"])) + book_words(added, spoken(beat.get("explain") or ""))


def beat_cues(words: list[tuple[str, float, float]], said: str, explain: str, duration: float) -> list[dict]:
    """The captions of one beat. The explanation's captions are marked "ai", so the player shows them
    labelled AI added while they are spoken."""
    if not explain:
        return captions(words, said, duration)
    count = len(said.split())
    total = count + len(explain.split())
    split = count if len(words) == total else round(count * len(words) / max(total, 1))
    first = captions(words[:split], said, words[split][1] if split < len(words) else duration) if split else []
    rest = captions(words[split:], explain, duration) if split < len(words) else []
    return first + [{**cue, "ai": True} for cue in rest]


def _clock(seconds: float) -> str:
    millis = int(round(seconds * 1000))
    hours, millis = divmod(millis, 3_600_000)
    minutes, millis = divmod(millis, 60_000)
    secs, millis = divmod(millis, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def srt(beats: list[dict], offsets: list[float] | None = None) -> str:
    """Captions for the whole chapter, each beat starting where the one before ended."""
    blocks, offset, number = [], 0.0, 1
    for index, beat in enumerate(beats):
        if offsets is not None:
            offset = offsets[index]
        for line in beat["cues"]:
            text = ("[AI added] " if line.get("ai") else "") + line["text"]
            blocks.append(f"{number}\n{_clock(offset + line['at'])} --> {_clock(offset + line['end'])}\n{text}\n")
            number += 1
        offset += beat["length"]
    return "\n".join(blocks)


# ------------------------------------------------------------------- pages
def lesson_page(spec: dict, slides: list, theme: Theme, knobs: dict, sources: dict) -> str:
    """The chapter's lesson as one scrolling page, built by code. The script check reads each section's
    text from it, so a highlight must be words that are really on the section."""
    plan = LessonPlan.model_validate({key: spec.get(key) for key in ("title", "subtitle", "sections")
                                      if spec.get(key) is not None})
    covers = Source(lesson.source_texts(slides, knobs["include_notes"]), knobs["text_match"]).covers
    return render_lesson(plan, theme, covers, knobs["ai_explanations"], layout="scroll", figures=sources,
                         template=knobs.get("lesson_template", "classic"),
                         template_css=knobs.get("lesson_template_css") or None, font_name=knobs.get("font", ""))


def _section(spec: dict, number: int) -> dict | None:
    sections = spec.get("sections") or []
    return sections[number - 1] if 1 <= number <= len(sections) else None


def stage_figures(spec: dict, sources: dict) -> dict[str, str]:
    """The pictures of the chapter's sections that the stage may show, as data URIs."""
    found = {}
    for section in spec.get("sections") or []:
        for figure in section.get("figures") or []:
            src = (sources.get(figure) or {}).get("src", "")
            if isinstance(src, str) and src.startswith("data:image/"):
                found[figure] = src
    return found


def stage_check(probe: dict | None, count: int, source_texts: list[str], strictness: float, theme: Theme,
                reason: str, coded: set[int] = frozenset(), *, density: bool = False,
                extra_colors: set[str] = frozenset()) -> dict:
    """Every beat of the finished chapter, as it will play (the model's code or the fallback).
    `coded` are the beats (1 based) that play the model's code."""
    if probe is None:
        return {"name": "stage", "label": "Every beat is drawn cleanly", "status": "skipped",
                "summary": reason or "No browser to measure the animation", "findings": []}
    # A maths scene's named colours ("4 white balls") are the book's (math_scenes.py, R85).
    allowed = video_render.allowed_colors(theme) | {video_render._rgb(c) for c in extra_colors}
    found = check_frames(probe, set(range(count)), source_texts, strictness, allowed,
                         coded={n - 1 for n in coded})
    findings = [{"kind": item["kind"], "detail": f"Beat {beat + 1}: {item['detail']}", "beat": beat + 1}
                for beat, items in sorted(found.items()) for item in items]
    sparse = empty_stage(probe) if density else []
    summary = (f"{len(findings)} problem(s) on the stage" if findings else
               f"{len(sparse)} beat(s) leave most of the stage empty" if sparse else
               "Theme colors only, text from the book, nothing overlapping or blank")
    return {"name": "stage", "label": "Every beat is drawn cleanly",
            "status": "fail" if findings else "warn" if sparse else "pass",
            "summary": summary, "findings": (findings + sparse)[:25],
            "labels": labels(probe, source_texts, strictness),
            "beats": sorted({f["beat"] for f in findings})}


def animation_check(used: dict[int, str], fallback: dict[int, str], mode: str) -> dict:
    model = sum(1 for how in used.values() if how == "model")
    findings = [{"kind": "fallback", "detail": f"Beat {n}: the model's animation failed ({why[:200]}), so the "
                                               "animation written by code plays instead."}
                for n, why in sorted(fallback.items())]
    summary = (f"{model} of {len(used)} beat(s) animated by the model, {len(used) - model} by code"
               if mode == "model" else f"All {len(used)} beat(s) animated by code")
    if mode == "illustrated":
        summary = f"All {len(used)} scene(s) drawn in the illustrated style"
    return {"name": "animation", "label": "Animation style",
            "status": "warn" if findings else "pass", "summary": summary, "findings": findings[:25],
            "model": model, "code": len(used) - model}


# --------------------------------------------------------------------- MP4
def ffmpeg_path() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001 - not installed, or no binary for this machine
        return None


def frame_boundaries(beats: list[dict], fps: int) -> list[int]:
    """Round cumulative boundaries once for both the audio and the picture."""
    boundaries = [0]
    elapsed = 0.0
    for beat in beats:
        elapsed += beat["length"]
        boundaries.append(round(elapsed * fps))
    return boundaries


def build_mp4(capture_page: str, beats: list[dict], target: Path, ffmpeg: str, browser, fps: int) -> None:
    """Film the chapter: seek every frame of every beat on the stage (as Papermorph's export does,
    never a recording), pipe the pictures to ffmpeg with the voice of each beat held to the beat's
    length. Written to a temporary name and renamed on success. Raises RuntimeError."""
    def run(arguments: list[str], stdin=None) -> subprocess.Popen | None:
        return subprocess.Popen([ffmpeg, "-y", "-loglevel", "error", *arguments], stdin=stdin,
                                stderr=subprocess.PIPE)

    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        listing = []
        boundaries = frame_boundaries(beats, fps)
        for index, beat in enumerate(beats):
            # Not b{index}.wav: a wav voice (the Windows voice) would be ffmpeg's input and output at once.
            source = folder / f"voice{index}.{beat['extension']}"
            source.write_bytes(beat["audio"])
            padded = folder / f"b{index}.wav"
            samples = round(boundaries[index + 1] * 44100 / fps) - round(boundaries[index] * 44100 / fps)
            done = subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(source),
                                   "-af", f"aresample=44100,apad=whole_len={samples},atrim=end_sample={samples}",
                                   "-ar", "44100", "-ac", "1",
                                   str(padded)], capture_output=True, timeout=600)
            if done.returncode:
                raise RuntimeError("ffmpeg could not read the voice: " + done.stderr.decode("utf-8", "replace")[-200:])
            listing.append(f"file '{padded.name}'")
        (folder / "voice.txt").write_text("\n".join(listing) + "\n", encoding="utf-8")
        voice = folder / "voice.wav"
        done = subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i",
                               str(folder / "voice.txt"), "-c", "copy", str(voice)], capture_output=True, timeout=600)
        if done.returncode:
            raise RuntimeError("ffmpeg could not join the voice: " + done.stderr.decode("utf-8", "replace")[-200:])
        frames = [(index, round(k / fps, 4)) for index in range(len(beats))
                  for k in range(boundaries[index + 1] - boundaries[index])]
        partial = target.with_suffix(".tmp.mp4")
        encoder = run(["-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg", "-i", "-", "-i", str(voice),
                       "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p", "-c:v", "libx264", "-crf", "20",
                       "-preset", "medium", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart",
                       str(partial)], stdin=subprocess.PIPE)
        try:
            browser.film(capture_page, frames, encoder.stdin.write)
        finally:
            encoder.stdin.close()
            error = encoder.stderr.read().decode("utf-8", "replace")
            if encoder.wait(timeout=1800):
                partial.unlink(missing_ok=True)
                raise RuntimeError("ffmpeg failed: " + error.strip()[-300:])
        partial.replace(target)


# --------------------------------------------------------------- a chapter
def _section_figures(spec: dict, slides: list, figures: dict[str, str]) -> dict[int, list[dict]]:
    """Each section's book figures the stage can show, with a few words on each for the director."""
    by_number = {slide.number: slide for slide in slides}
    found: dict[int, list[dict]] = {}
    for number, section in enumerate(spec.get("sections") or [], start=1):
        own = []
        for slide_number in section.get("source_slides") or []:
            slide = by_number.get(slide_number)
            for figure in slide.figures if slide else []:
                if (figure.id in figures and not (figure.logo or figure.cover or figure.slot or figure.scan)
                        and not equation_picture(figure)):
                    about = ("labels: " + ", ".join(figure.labels[:8])) if figure.labels else \
                        f"a picture on the slide titled {slide.title[:80]!r}"
                    own.append({"id": figure.id, "about": about})
        found[number] = own
    return found


def direct_pictures(spec: dict, beats: list[dict], slides: list, figures: dict[str, str], drawn: dict,
                    knobs: dict, theme: Theme, title: str, ask, fallbacks: dict, scenes: dict,
                    keep: set[int] = frozenset()) -> dict:
    """The visual director's pictures (row R45): one call plans them, code checks the plan, the AI
    images it asks for are made, and each beat of a part is drawn with its picture and camera.
    Changes `figures`, `fallbacks` and `scenes`. Returns what was done, for the chapter record."""
    done = {"beats": [], "images": 0, "cost": 0.0, "failed": [], "ai_images": [], "attempts": [], "check": None}
    if not knobs.get("video_director", True) or len(keep) == len(beats):
        return done
    limit = int(knobs.get("video_ai_image_limit", 10)) if knobs.get("video_ai_images", True) else 0

    def ask_director(system: str, user: str, context: dict):
        return ask(system, user, {**context, "use_model": knobs.get("video_director_model") or "", "effort": "low"})
    try:
        plan, notes, result = video_director.direct(spec, beats, _section_figures(spec, slides, figures), limit,
                                                    ask_director)
        done["attempts"].append(_attempt(result, "director", []))
    except LLMError as error:
        plan, notes = [], [f"The visual director could not be reached ({str(error)[:160]}), so code chose the visuals."]
    provider = config.get_provider(knobs.get("image_provider") or "mock")
    model = knobs.get("image_model") or "mock-image"
    for index, part in enumerate(plan, start=1):
        if all(n in keep for n in part["beats"]):
            continue
        visual = part["visual"]
        first_section = spec["sections"][part["sections"][0] - 1]
        if visual["kind"] == "image":
            prompt = images.creative_prompt(first_section.get("heading") or title, visual["prompt"], "flat", "",
                                            theme.colors())
            try:
                uri, price = video_visuals.make(prompt, provider, model)
            except LLMError as error:
                done["failed"].append({"kind": "ai_image", "beat": part["beats"][0],
                                       "detail": f"Beat {part['beats'][0]}: no AI image ({str(error)[:160]})."})
                continue
            key = f"ai:part{index}"
            figures[key] = uri
            done["images"] += 1
            done["cost"] += price
            done["ai_images"].append({"id": f"img{part['beats'][0]}", "beat": part["beats"][0], "approved": False,
                                      "text": f"{video_visuals.AI_CAPTION}: {visual['prompt']}"})
        else:
            key = visual["figure"]
        previous = "whole"
        for n in part["beats"]:
            if n in keep:
                continue
            _, section = drawn.get(n, (None, None))
            points = ([text for text in video_render._items(section) if video_render._drawn_equation_ok(text)]
                      if section else [])
            heading = (section or {}).get("heading") or title
            region = part["focus"].get(n, "whole")
            fallbacks[n] = illustrated_video.part_scene(heading, key, video_director.REGIONS[previous],
                                                        video_director.REGIONS[region], visual["kind"] == "image", points)
            scenes[n] = {"scene": "director picture", "extras": [],
                         "visual": "AI image" if visual["kind"] == "image" else "book figure"}
            done["beats"].append(n)
            previous = region
    done["cost"] = round(done["cost"], 4)
    figures_used = sum(1 for part in plan if part["visual"]["kind"] == "figure")
    done["check"] = {"name": "director", "label": "Visual director", "status": "warn" if notes else "pass",
                     "summary": f"{len(plan)} part(s) planned: {figures_used} with a book figure, "
                                f"{done['images']} with an AI image, covering {len(done['beats'])} of {len(beats)} beat(s)",
                     "findings": [{"kind": "plan", "detail": note} for note in notes[:25]]}
    return done


# Characters of written maths: digits, signs, and the maths letters a PDF writes equations in (𝑪, 𝟗).
_MATH_CHARS = set("0123456789=+-−×÷·/^_()[]{},.<>≤≥≈≠∑∫√%") | {chr(c) for c in range(0x1D400, 0x1D800)}


def equation_picture(figure) -> bool:
    """A "figure" that is only written maths: a row of equations the PDF drew as shapes ("f(0,0) = C²₄/C²₉ = 0.02777,
    ..."). It was taken for the chapter's circuit and stayed on all 32 scenes of a probability video, its pieces read
    as labels (run d1cb809b6390). Its maths belongs on the board, never as the picture a scene is about."""
    if figure.vision_kind == "calculation":
        return True
    if figure.vision_kind in ("circuit", "chart", "photo", "illustration"):
        return False
    text = "".join(figure.labels or []).replace(" ", "")
    if len(text) < 30:                 # a short label on a graph ("24sin(30)=12") is the graph's
        return False
    letters = [c for c in text if c.isalpha() and ord(c) < 0x1D400]
    words = re.findall(r"[A-Za-z]{4,}", "".join(figure.labels or []))
    return sum(c in _MATH_CHARS for c in text) / len(text) >= 0.45 and len(words) <= 1 and len(letters) < len(text) * 0.4


def draw_math_scenes(beats: list[dict], drawn: dict, assets: list[list[dict]], title: str, fallbacks: dict,
                     scenes: dict, protected: set[int], media: list[dict] | None = None) -> None:
    """Beats with a checked maths scene are drawn as it, last, so no director or art library replaces it, and the
    critic leaves them alone (keep). The beat's equations are written beside the scene."""
    for n, beat in enumerate(beats, 1):
        checked, section = drawn.get(n, ({}, None))
        if not checked.get("math"):
            continue
        heading = (section or {}).get("heading") or title
        equations = [asset for asset in assets[n - 1] if "equation" in asset]
        plan = checked["math"]
        geometry = plan["scene"] in vector_scenes.TITLES
        if geometry or plan["scene"] == "intervals":
            equations = []   # dimensions or intervals are drawn by the scene itself
        cue = None
        if geometry and media:
            clip = media[n - 1]
            if plan["scene"] == "components":
                cue = vector_scenes.component_cues(plan, clip)
                plan = {**plan, "component_cues": cue}
            else:
                plan = {**plan, "phases": vector_scenes.timing(plan, clip)}
        fallbacks[n] = illustrated_video.math_scene(heading, plan, equations)
        scenes[n] = {"scene": ("geometry " if geometry else "math ") + plan["scene"],
                     "extras": ["equation build"] * bool(equations),
                     "visual": "drawn diagram"}
        if cue:
            scenes[n]["component_cues"] = cue
        protected.add(n)


def circuit_ids(slides: list) -> set[str]:
    """The book's circuits and drawn diagrams: what a worked example is about, shown instead of any AI picture."""
    return {f.id for slide in slides for f in slide.figures
            if (f.vision_kind == "circuit" or f.drawn) and not (f.logo or f.cover or f.slot or f.scan)
            and not equation_picture(f)}


def section_anchors(spec: dict, beats: list[dict], slides: list, figures: dict[str, str], knobs: dict,
                    theme: Theme, ask, skip_sections: set[int] = frozenset()) -> tuple[dict, dict]:
    """Resolve section pictures once, before any storyboard or critic requests."""
    offered = _section_figures(spec, slides, figures)
    sections = spec.get("sections") or []
    # A source page can contain several topics. Use the plan's own references as a
    # fallback, and let the Gemini director judge the actual figures when available.
    chosen = {n: [figure for figure in offered[n] if figure["id"] in (section.get("figures") or [])]
              for n, section in enumerate(sections, 1)}
    briefs = {}
    attempts = []
    shots = {}
    for figure_id in dict.fromkeys(f["id"] for n, group in offered.items()
                                   if n not in skip_sections for f in group):
        try:
            shots[figure_id] = video_critic.small_png(base64.b64decode(figures[figure_id].split(",", 1)[1]))
        except (ValueError, IndexError, RuntimeError):
            continue
        if len(shots) >= 12:
            break
    reviewed = set()
    if shots:
        candidates = {n: [f for f in offered[n] if f["id"] in shots]
                      for n, section in enumerate(sections, 1)
                      if n not in skip_sections and section.get("component") != "quiz"}
        lines = ["Pictures, in attachment order: " + ", ".join(shots)]
        for n, options in candidates.items():
            section = sections[n - 1]
            lesson_text = " ".join(video_render._items(section))[:420]
            lines.append(f"Section {n}: {section.get('heading', '')}. {lesson_text} "
                         f"Offered figure IDs: {', '.join(f['id'] for f in options) or 'none'}.")
        try:
            result = ask(video_visuals.SYSTEM_ANCHORS, "\n".join(lines),
                         {"mode": "video_anchors", "images": list(shots.values()),
                          "use_model": knobs.get("video_director_model") or "", "effort": "low",
                          "candidates": candidates, "fallback_figures": chosen})
            attempts.append(_attempt(result, "anchors", []))
            matches, briefs = video_visuals.match_figures(result.text, candidates)
            reviewed = matches.keys() | briefs.keys()
            for n in reviewed:
                chosen[n] = matches.get(n, [])
        except LLMError:
            pass
    # A worked example keeps the book's own circuit: the director left the DC steps of the amplifier without it,
    # and they got an AI picture of a different, made-up circuit ("RTH", "OPEN CIRCUIT"; run teachvideo01).
    circuits = circuit_ids(slides)
    for n, options in offered.items():
        if not chosen.get(n):
            circuit = [f for f in options if f["id"] in circuits]
            if circuit:
                chosen[n] = circuit[:1]
    # A derivation is written on the board beside the circuit it is about, not beside a picture of the same
    # equations: "Determining rπ" showed a crop of its own equations (BJT run bjtvideo02). A section with
    # equations whose picture is not a circuit gets the chapter's latest circuit up to its own pages.
    order = [(slide.number, f.id) for slide in slides for f in slide.figures if f.id in circuits and f.id in figures]
    by_number = {slide.number: slide for slide in slides}
    for n, section in enumerate(sections, 1):
        pages = section.get("source_slides") or []
        if not pages or (chosen.get(n) and chosen[n][0]["id"] in circuits):
            continue
        has_equations = any(illustrated_video.book_equations(by_number[p].source_texts(False))
                            for p in pages if p in by_number)
        earlier = [fid for number, fid in order if number <= max(pages)]
        if has_equations and earlier:
            chosen[n] = [{"id": earlier[-1], "about": "the circuit this derivation is about"}]
    limit = int(knobs.get("video_ai_image_limit", 10)) if knobs.get("video_ai_images", True) else 0
    requests = video_visuals.anchor_requests(spec, beats, chosen, limit, briefs, skip_sections)
    anchors = {}
    info = {"images": 0, "cost": 0.0, "failed": [], "ai_images": [], "attempts": attempts, "reviewed": reviewed}
    provider = config.get_provider(knobs.get("image_provider") or "mock")
    model = knobs.get("image_model") or "mock-image"
    for section, anchor in requests:
        if anchor["kind"] == "figure":
            anchors[section] = anchor
            continue
        prompt = images.creative_prompt(anchor["heading"], anchor["subject"], "flat", "", theme.colors())
        try:
            uri, price = video_visuals.make(prompt, provider, model)
        except LLMError as error:
            n = anchor["beat"]
            info["failed"].append({"kind": "ai_image", "beat": n,
                                   "detail": f"Beat {n}: section image could not be made ({str(error)[:120]})."})
            continue
        key = f"ai:section{section}"
        figures[key] = uri
        anchors[section] = {**anchor, "figure": key, "about": anchor["subject"]}
        info["images"] += 1
        info["cost"] += price
        info["ai_images"].append({"id": f"img{anchor['beat']}", "beat": anchor["beat"], "approved": False,
                                  "text": f"{video_visuals.AI_CAPTION}: {anchor['subject']}"})
    info["cost"] = round(info["cost"], 4)
    return anchors, info


# Every word printed on a figure, (x, y, width, height) as shares of the figure: the marks of a worked example
# keep clear of all of them. Filled by _locate_figure_anchors for the chapter being made.
FIGURE_WORDS: dict[str, list[tuple[float, float, float, float]]] = {}


DRAWN_KINDS = ("circuit", "chart", "illustration")       # a picture of equations is not re-cropped: it grew into text


def _clear_of_cut_text(page, rect):
    """The box with each edge that cuts through printed words moved in past them ("-signal equivalent circuit
    above", "(Fi", "Version A." sliced at the top), by at most a quarter of the box, so no half-cut text shows."""
    import pymupdf

    words = [pymupdf.Rect(w[:4]) for w in page.get_text("words")]
    for _ in range(3):
        moved = False
        for word in words:
            if not word.intersects(rect) or word in rect:
                continue
            if word.y0 < rect.y0 <= word.y1 and word.y1 - rect.y0 < rect.height * .25:
                rect.y0, moved = word.y1 + 1, True
            elif word.y0 <= rect.y1 < word.y1 and rect.y1 - word.y0 < rect.height * .25:
                rect.y1, moved = word.y0 - 1, True
            elif word.x0 < rect.x0 <= word.x1 and word.x1 - rect.x0 < rect.width * .25:
                rect.x0, moved = word.x1 + 1, True
            elif word.x0 <= rect.x1 < word.x1 and rect.x1 - word.x0 < rect.width * .25:
                rect.x1, moved = word.x0 - 1, True
        if not moved or rect.is_empty:
            break
    return rect


def refine_crop(page, box: list[float], rounds: int = 4) -> tuple[list[float], str] | None:
    """(a better box, its picture as a data URI) for a drawing on a PDF page, or None when the crop is fine or
    the area is a photo. A side with ink on its edge grows by 4% of the page (up to `rounds` times); then the box
    is trimmed to the ink with a small margin, so the drawing fills its frame instead of sitting small in it."""
    import pymupdf
    from PIL import Image

    def ink(rect) -> "Image.Image":
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=rect, alpha=False)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L")

    page_rect = page.rect
    rect = pymupdf.Rect(*box) & page_rect
    if rect.is_empty or rect.width < 20 or rect.height < 20:
        return None
    step_x, step_y = page_rect.width * 0.04, page_rect.height * 0.04
    rect = _clear_of_cut_text(page, rect)          # cut text first, so it never blocks growing a side
    for _ in range(rounds):
        gray = ink(rect)
        w, h = gray.size
        dark = gray.point(lambda v: 255 if v < 200 else 0)
        if sum(dark.histogram()[255:]) > 0.45 * w * h:
            return None                                   # mostly dark: a photo, left as it is
        edges = {"left": dark.crop((0, 0, 3, h)), "right": dark.crop((w - 3, 0, w, h)),
                 "top": dark.crop((0, 0, w, 3)), "bottom": dark.crop((0, h - 3, w, h))}
        touching = {side for side, strip in edges.items() if strip.getbbox() is not None}
        # Grow only where a drawing is cut, never into a paragraph: a side crossed by a printed word stays.
        words = [pymupdf.Rect(w[:4]) for w in page.get_text("words")]
        # The strip each side would add: a side grows only when no printed word is in it.
        lines = {"left": pymupdf.Rect(rect.x0 - step_x, rect.y0, rect.x0 + 1, rect.y1),
                 "right": pymupdf.Rect(rect.x1 - 1, rect.y0, rect.x1 + step_x, rect.y1),
                 "top": pymupdf.Rect(rect.x0, rect.y0 - step_y, rect.x1, rect.y0 + 1),
                 "bottom": pymupdf.Rect(rect.x0, rect.y1 - 1, rect.x1, rect.y1 + step_y)}
        touching = {side for side in touching if not any(word.intersects(lines[side]) for word in words)}
        if not touching:
            break
        rect = pymupdf.Rect(rect.x0 - (step_x if "left" in touching else 0), rect.y0 - (step_y if "top" in touching else 0),
                            rect.x1 + (step_x if "right" in touching else 0), rect.y1 + (step_y if "bottom" in touching else 0)) & page_rect
    rect = _clear_of_cut_text(page, rect)
    if rect.is_empty or rect.width < 20 or rect.height < 20:
        return None
    gray = ink(rect)
    found = gray.point(lambda v: 255 if v < 200 else 0).getbbox()
    if not found:
        return None
    scale = rect.width / gray.size[0]
    pad = 8
    tight = pymupdf.Rect(rect.x0 + found[0] * scale - pad, rect.y0 + found[1] * scale - pad,
                         rect.x0 + found[2] * scale + pad, rect.y0 + found[3] * scale + pad) & page_rect
    tight = _clear_of_cut_text(page, tight)        # the margin must not bring a sliver of text back
    if all(abs(a - b) < 3 for a, b in zip(tight, box)):
        return None
    zoom = min(3.0, 1400 / max(tight.width, tight.height))
    png = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=tight, alpha=False).tobytes("png")
    return [tight.x0, tight.y0, tight.x1, tight.y1], "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def _locate_figure_anchors(slides: list, figures: dict[str, str], deck_dir: Path | None = None) -> dict[str, dict[str, tuple[float, float]]]:
    """Locate printed labels inside each book figure as normalized (x, y) coordinates (0..1) via PDF/OCR."""
    located: dict[str, dict[str, tuple[float, float]]] = {}
    pdf_doc = None
    try:
        if deck_dir is not None:
            import pymupdf
            from . import diagrams

            pdf = diagrams.source_pdf(deck_dir)
            if pdf.is_file():
                pdf_doc = pymupdf.open(pdf)
        for slide in slides:
            page = pdf_doc[slide.number - 1] if (pdf_doc is not None and 1 <= slide.number <= len(pdf_doc)) else None
            for fig in slide.figures:
                if fig.id not in figures or fig.id.startswith("ai:"):
                    continue
                anchors_map: dict[str, tuple[float, float]] = {}
                box = list(fig.box)
                if page is not None and len(box) == 4 and page.rotation == 0 and (fig.drawn or fig.vision_kind in DRAWN_KINDS):
                    # A drawing cut at an edge or lost in white space (BJT run bjtvideo01): the crop is made
                    # again from the page, grown where lines run out of it and trimmed to the drawing.
                    better = refine_crop(page, box)
                    if better is not None:
                        box, figures[fig.id] = better
                if page is not None and len(box) == 4 and page.rotation == 0:
                    x0, y0, x1, y1 = box
                    fw, fh = max(1.0, x1 - x0), max(1.0, y1 - y0)
                    words: list[tuple[float, float, float, float]] = []
                    for wx0, wy0, wx1, wy1, word, *_ in page.get_text("words"):
                        cx, cy = (wx0 + wx1) / 2, (wy0 + wy1) / 2
                        if x0 <= cx <= x1 and y0 <= cy <= y1:
                            # Every word printed on the figure, with its size: marks keep clear of all of them
                            # (the third "Vcc" of the amplifier was covered, only the first was known).
                            words.append(((cx - x0) / fw, (cy - y0) / fh, (wx1 - wx0) / fw, (wy1 - wy0) / fh))
                            clean = readable.clean(word).strip(".,:;()")
                            if clean and clean not in anchors_map:
                                anchors_map[clean] = ((cx - x0) / fw, (cy - y0) / fh)
                    if words:
                        FIGURE_WORDS[fig.id] = words     # kept apart: label maps hold (x, y) pairs only
                if anchors_map:
                    # The picture's width over height: the stage fits it in its frame with margins, and the
                    # circles and badges must land on the picture, not on the frame (run boardvideo01).
                    if len(box) == 4:
                        ratio = max(1.0, box[2] - box[0]) / max(1.0, box[3] - box[1])
                        anchors_map["__aspect__"] = (ratio, ratio)
                    located[fig.id] = anchors_map
    except Exception:  # noqa: BLE001 - optional grounding; unanchored labels fall back cleanly
        pass
    finally:
        if pdf_doc is not None:
            pdf_doc.close()
    return located


def draw_section_anchors(beats, anchors, drawn, assets, title, fallbacks, scenes, safe,
                         figure_anchors: dict[str, dict[str, tuple[float, float]]] | None = None,
                         skip: set[int] = frozenset()) -> None:
    """Use a section's image persistently across its beats, layering on-figure badges and step equations."""
    carried_by_section: dict[int, list[dict]] = {}
    board_by_anchor: dict[str, list[dict]] = {}       # the equations written so far beside this figure
    for n, beat in enumerate(beats, 1):
        if n in skip:
            continue
        sec_num = beat["section"]
        anchor = anchors.get(sec_num)
        if not anchor:
            continue
        key = anchor["figure"]
        checked, section = drawn[n]
        heading = (section or {}).get("heading") or title
        prior = assets[n - 1]
        extras = [art for art in prior if art.get("figure") != key]
        eq_extras = [art for art in extras if "equation" in art]
        fig_extras = [art for art in extras if "figure" in art]
        points = [line for line in video_render._items(section or {}) if video_render._drawn_equation_ok(line)]
        ai = anchor["kind"] == "image"
        whole = video_director.REGIONS["whole"]
        label_map = anchor.get("labels") or (figure_anchors or {}).get(key) or {}
        new_badges = illustrated_video.extract_figure_badges(eq_extras, spoken(beat["say"]), label_map)
        prev_badges = [{**b, "past": True} for b in carried_by_section.get(sec_num, [])
                       if all(b["text"] != nb["text"] for nb in new_badges)]
        all_badges = prev_badges + new_badges
        if new_badges:
            carried_by_section[sec_num] = (carried_by_section.get(sec_num, []) + new_badges)[-6:]
        if checked.get("power"):
            fallbacks[n] = illustrated_video.draw_with_assets(
                checked, section, title, [{"figure": key, "ai": ai}, *extras])
        elif fig_extras:
            use = {**checked, "library_asset": {"key": key, "kind": "diagram", "ai": ai}}
            fallbacks[n] = illustrated_video.draw_with_assets(use, section, title, extras)
        elif eq_extras or all_badges:
            # Keep the circuit/figure persistently visible instead of hiding it before equations. The board
            # beside it keeps the lines already written for this figure (faded), so a student sees the whole
            # derivation build up, and the parts the new lines use are circled on the circuit.
            past = [{**e, "past": True} for e in board_by_anchor.get(key, [])
                    if all(e["equation"] != c["equation"] for c in eq_extras)][-4:]
            board_by_anchor[key] = (board_by_anchor.get(key, []) + eq_extras)[-8:]
            rings = illustrated_video.part_rings(eq_extras, label_map)
            said = " ".join([spoken(beat["say"]), *[e["equation"] for e in eq_extras], *points])
            fallbacks[n] = illustrated_video.annotated_figure_scene(
                heading, key, ai, all_badges, past + eq_extras, points, rings,
                aspect=(label_map.get("__aspect__") or (0.0, 0.0))[0],
                opens=illustrated_video.opened_parts(said, label_map),
                avoid=[{"x": round(x, 3), "y": round(y, 3), "w": round(w, 3), "h": round(h, 3)}
                       for x, y, w, h in FIGURE_WORDS.get(key) or []])
        else:
            fallbacks[n] = illustrated_video.part_scene(heading, key, whole, whole, ai, points)
        safe[n] = video_render.safe_code(section, title, [key] + [a["figure"] for a in extras if "figure" in a])
        scenes[n] = {"scene": "section picture", "extras": [], "visual": "AI image" if ai else "book figure",
                     "anchor": key}


def tour_scenes(beats: list[dict], spec: dict, sources: dict[str, dict], figures: dict[str, str], title: str,
                fallbacks: dict, scenes: dict, safe: dict) -> dict | None:
    """The slide tour (video_subject): every beat of a section made from a slide shown as a diagram shows that
    diagram, with the parts the voice has explained so far drawn in full and the part it explains now boxed. A
    diagram simple enough to redraw (lines, boxes, labels) is redrawn by code and built up beat by beat; a complex
    one is the slide's picture. Returns the chapter's check, or None when the chapter has no such slide."""
    sections = spec.get("sections") or []
    toured = [key for key, source in sources.items() if source.get("slide_picture") and key in figures]
    if not toured:
        return None
    said = [spoken(beat["say"]) for beat in beats]
    boxed, redrawn = 0, 0
    for key in toured:
        source = sources[key]
        parts = source.get("parts") or []
        own = [n for n, beat in enumerate(beats, 1) if beat.get("section")
               and key in (sections[beat["section"] - 1].get("figures") or [])]
        if not own:
            continue
        spots = video_subject.tour_spots([said[n - 1] for n in own], parts)
        named = {i for i, part in enumerate(parts) if any(video_subject.mentions(said[n - 1], part["label"])
                                                           for n in own)}
        layers = source.get("layers")
        aspect = (source.get("width") or 1) / max(1, source.get("height") or 1)
        explained: set[int] = set()
        for n, beat_spots in zip(own, spots):
            explained |= {i for i, part in enumerate(parts) for spot in beat_spots if not spot["past"]
                          and [spot["x"], spot["y"], spot["w"], spot["h"]] == part["box"]}
            picture = key
            if layers:
                # Parts the voice never names are drawn from the start, so the finished diagram is complete.
                picture = f"{key}b{n}"
                figures[picture] = video_subject.redraw_svg(layers, explained | (set(range(len(parts))) - named))
            section = sections[beats[n - 1]["section"] - 1]
            fallbacks[n] = illustrated_video.annotated_figure_scene(
                video_subject.plain_heading(section.get("heading") or title), picture, False, [], [], [],
                aspect=aspect, spots=beat_spots)
            safe[n] = video_render.safe_code(section, title, [key])
            scenes[n] = {"scene": "slide tour", "extras": [], "visual": "book figure", "anchor": key,
                         "redrawn": bool(layers)}
            boxed += any(not spot["past"] for spot in beat_spots)
            redrawn += bool(layers)
    count = sum(1 for scene in scenes.values() if scene.get("scene") == "slide tour")
    if not count:
        return None
    return {"name": "slide_tour", "label": "Diagram explained part by part",
            "status": "pass" if boxed else "warn",
            "summary": (f"{count} beat(s) walk through the slide's diagram"
                        + (", redrawn by code from the slide" if redrawn else ", shown as the slide's picture")
                        + f"; {boxed} of them point at the part they explain"),
            "findings": [] if boxed else [{"kind": "tour", "detail": "No beat names a part of the diagram, so "
                                                                     "nothing on it is pointed at."}]}


def is_icon_only(scene: dict, script: str) -> bool:
    return scene.get("visual") == "icon" or ("SS_ICON(" in script and "FIGURE(" not in script)


def limit_icon_runs(beats, drawn, title, fallbacks, scenes) -> list[dict]:
    """Break a run of icon-only scenes with a grounded, simple scene."""
    count = 0
    findings = []
    for n in range(1, len(beats) + 1):
        icon_only = is_icon_only(scenes.get(n, {}), fallbacks.get(n, ""))
        count = count + 1 if icon_only else 0
        if count <= 2:
            continue
        _, section = drawn.get(n, (None, None))
        fallbacks[n] = video_render.safe_code(section, title, [])
        scenes[n] = {"scene": "source explanation", "extras": [], "visual": ""}
        findings.append({"kind": "icon_run", "beat": n, "detail": f"Beat {n}: replaced a third icon-only scene."})
        count = 0
    return findings


def direct_storyboard(spec: dict, beats: list[dict], slides: list, figures: dict[str, str], drawn: dict,
                      knobs: dict, theme: Theme, title: str, ask, fallbacks: dict, scenes: dict, media: list[dict],
                      only: set[int] | None = None, critique: str = "", image_limit: int | None = None,
                      anchors: dict[int, dict] | None = None, keep: set[int] = frozenset(),
                      reviewed: set[int] = frozenset(),
                      figure_anchors: dict[str, dict[str, tuple[float, float]]] | None = None) -> dict:
    """The storyboard director (row R47): one call plans each beat as a template with its objects and
    the book's words, code checks it and draws it. Changes `figures`, `fallbacks` and `scenes`."""
    done = {"beats": [], "images": 0, "cost": 0.0, "failed": [], "ai_images": [], "attempts": [], "check": None}
    if not knobs.get("video_director", True):
        return done                              # no director at all: code draws every scene
    limit = int(knobs.get("video_ai_image_limit", 10)) if knobs.get("video_ai_images", True) else 0
    if image_limit is not None:
        limit = min(limit, image_limit)        # what the first plan left of the chapter's images
    if anchors is not None:
        limit = 0  # Only the section anchor step may purchase images.
    sections = spec.get("sections") or []
    by_number = {slide.number: slide for slide in slides}
    section_figures = _section_figures(spec, slides, figures)
    books, shortlists, beat_figures, checkers = {}, {}, {}, {}
    budget = {"left": limit, "prompts": []}
    chapter_book = [text for slide in slides for text in slide.source_texts(knobs["include_notes"])]
    for n, beat in enumerate(beats, start=1):
        section = sections[beat["section"] - 1] if beat["section"] else {}
        if n in keep or section.get("component") == "quiz" or (only is not None and n not in only):
            continue
        own = section.get("source_slides") or ([1] if not beat["section"] else [])
        book = [text for number in own if number in by_number
                for text in by_number[number].source_texts(knobs["include_notes"])]
        heading = heading_of(spec, beat["section"], title)
        books[n] = book
        found = icons.shortlist(" ".join([heading, spoken(beat["say"])] + book[:6]), 20)
        shortlists[n] = list(dict.fromkeys(found + storyboard.CORE_ICONS))[:45]
        beat_figures[n] = [] if beat["section"] in reviewed else list(section_figures.get(beat["section"], []))
        anchor = (anchors or {}).get(beat["section"])
        if anchor and not any(f["id"] == anchor["figure"] for f in beat_figures[n]):
            beat_figures[n].append({"id": anchor["figure"], "about": anchor.get("about", "")})
        checkers[n] = storyboard._Checker(book, heading, beat_figures[n], knobs.get("narration_strictness", 0.8), budget,
                                          chapter_book, anchor["figure"] if anchor else "")
    if not checkers:
        return done

    def ask_director(system: str, user: str, context: dict):
        return ask(system, user, {**context, "use_model": knobs.get("video_director_model") or "", "effort": "low"})
    user = storyboard.prompt_user(spec, beats, books, beat_figures, shortlists, limit, critique, anchors)
    try:
        result = ask_director(storyboard.SYSTEM_STORYBOARD, user,
                              {"mode": "video_storyboard", "books": books, "shortlists": shortlists,
                               "anchor_figures": {n: checker.anchor for n, checker in checkers.items()},
                               "repair": False, "attempt": 0})
        done["attempts"].append(_attempt(result, "storyboard", []))
        planned, notes = storyboard.parse(result.text, beats, checkers)
    except LLMError as error:
        planned, notes = {}, [f"The storyboard director could not be reached ({str(error)[:160]}), so code drew the scenes."]
    keys: dict = {}
    provider = config.get_provider(knobs.get("image_provider") or "mock")
    model = knobs.get("image_model") or "mock-image"
    previous: dict = {}
    for n, scene in sorted(planned.items()):
        objects = [scene[k] for k in ("a", "b", "left", "right", "subject") if k in scene]
        if (only is not None and objects and all("icon" in obj for obj in objects)
                and not is_icon_only(scenes.get(n, {}), fallbacks.get(n, ""))):
            notes.append(f"Beat {n}: kept the existing scene instead of adding another icon-only scene.")
            continue
        ok = True
        for obj in objects:
            if "icon" in obj and ("icon", obj["icon"]) not in keys:
                key = "icon:" + obj["icon"]
                figures[key] = icons.data_uri(obj["icon"], theme.primary)
                keys[("icon", obj["icon"])] = key
            elif "figure" in obj:
                keys[("figure", obj["figure"])] = obj["figure"]
            elif "image" in obj and ("image", obj["image"]) not in keys:
                prompt = images.creative_prompt(scene["title"], obj["image"], "flat", "", theme.colors())
                try:
                    uri, price = video_visuals.make(prompt, provider, model)
                except LLMError as error:
                    done["failed"].append({"kind": "ai_image", "beat": n,
                                           "detail": f"Beat {n}: no AI image ({str(error)[:160]}), so code drew it."})
                    ok = False
                    break
                key = storyboard.image_key(obj["image"])
                figures[key] = uri
                keys[("image", obj["image"])] = key
                done["images"] += 1
                done["cost"] += price
                done["ai_images"].append({"id": f"img{n}", "beat": n, "approved": False,
                                          "text": f"{video_visuals.AI_CAPTION}: {obj['image']}"})
        if not ok:
            continue
        section = drawn.get(n, (None, None))[1]
        points = ([text for text in video_render._items(section) if video_render._drawn_equation_ok(text)]
                  if section else [])
        fallbacks[n] = storyboard.scene_code(scene, keys, media[n - 1].get("words") or [], media[n - 1]["voice"],
                                             points, previous, figure_anchors=figure_anchors)
        visual = ("AI image" if any("image" in o for o in objects) else
                  "AI image" if any(str(o.get("figure", "")).startswith("ai:") for o in objects) else
                  "book figure" if any("figure" in o for o in objects) else
                  "icon" if objects else "drawn diagram")
        scenes[n] = {"scene": "storyboard " + scene["template"], "extras": [], "visual": visual}
        done["beats"].append(n)
    done["cost"] = round(done["cost"], 4)
    kinds: dict[str, int] = {}
    for n in done["beats"]:
        name = scenes[n]["scene"].split()[-1]
        kinds[name] = kinds.get(name, 0) + 1
    drawn_as = ", ".join(f"{count} {name}" for name, count in sorted(kinds.items(), key=lambda kv: -kv[1]))
    done["check"] = {"name": "director", "label": "Storyboard director", "status": "warn" if notes else "pass",
                     "summary": f"{len(done['beats'])} of {len(beats)} beat(s) drawn from the storyboard "
                                f"({drawn_as or 'none'}), {done['images']} AI image(s)",
                     "findings": [{"kind": "plan", "detail": note} for note in notes[:25]]}
    return done


# A generated picture must score at least this (of 5) after its replan, or the beat shows its safe scene (R97).
MIN_PICTURE_SCORE = 3
GENERATED_VISUALS = {"AI image", "icon", "library illustration"}


def critic_pass(beats: list[dict], media: list[dict], scenes: dict, render_page, browser, ask, knobs: dict,
                record: dict, replan, fallbacks: dict[int, str], safe: dict[int, str] | None = None) -> dict:
    """The scene critic (row R48): score a picture of every beat, plan the weak storyboard scenes again
    once with the critic's words (`replan(only, notes, images_left)`), and keep the scores in `scenes`
    for the measurement. Returns {"check", "attempts"}."""
    numbers = [n for n in range(1, len(beats) + 1)]
    attempts: list[dict] = []

    def ask_critic(system: str, user: str, context: dict):
        return ask(system, user, {**context, "use_model": knobs.get("video_director_model") or "", "effort": "low"})
    try:
        scores, result = video_critic.critique(beats, media, numbers, render_page([], capture=True), browser, ask_critic)
        attempts.append(_attempt(result, "critic", []))
    except (LLMError, RuntimeError, AttributeError, OSError, ValueError) as error:
        return {"check": {"name": "critic", "label": "Scenes are clear", "status": "skipped",
                          "summary": f"The scene critic could not run ({str(error)[:160]})", "findings": []},
                "attempts": attempts}
    for n, score in scores.items():
        scenes.setdefault(n, {"scene": "not recorded", "extras": []}).update(
            quality_first=score["score"], quality=score["score"])
    # The network rebuilt from the approved formulas is never planned again: run 6ec93f3ddbcf swapped it for cards.
    weak = sorted(n for n, score in scores.items() if score["score"] <= video_critic.WEAK
                  and not (str((scenes.get(n) or {}).get("scene", "")).startswith("semantic")
                           and not (scenes.get(n) or {}).get("safe")))
    replanned: list[int] = []
    retained: set[int] = set()
    rescored = {}
    review_note = ""
    if weak:
        old_scenes = {n: dict(scenes[n]) for n in weak}
        old_code = {n: fallbacks[n] for n in weak}
        left = max(0, int(knobs.get("video_ai_image_limit", 10)) - len(record.get("ai_images") or []))
        again = replan(set(weak), video_critic.notes_for(scores, weak), left)
        replanned = sorted(set(again["beats"]) & set(weak))
        attempts += again["attempts"]
        if replanned:
            try:
                rescored, result = video_critic.critique(
                    beats, media, replanned, render_page([], capture=True), browser, ask_critic)
                attempts.append(_attempt(result, "critic_replan", []))
            except (LLMError, RuntimeError, AttributeError, OSError, ValueError) as error:
                review_note = f"Replanned scenes could not be scored ({str(error)[:120]})."
        for n in replanned:
            first = scores[n]["score"]
            second = rescored.get(n, {}).get("score")
            if second is None or second < first:
                scenes[n], fallbacks[n] = old_scenes[n], old_code[n]
                final = first
            else:
                retained.add(n)
                final = second
            scenes[n].update(quality_first=first, quality_replanned=second, quality=final,
                             replanned=True, replan_kept=n in retained)
        record["ai_images"] = (record.get("ai_images") or []) + [
            image for image in again["ai_images"] if image["beat"] in retained]
        record["image_cost"] = round(float(record.get("image_cost") or 0) + again["cost"], 4)
    replaced = floor_pictures(weak, scenes, fallbacks, safe or {}, record)
    average = sum(s["score"] for s in scores.values()) / max(1, len(scores))
    final_scores = {n: scenes[n]["quality"] for n in scores}
    final_average = sum(final_scores.values()) / max(1, len(final_scores))
    findings = [{"kind": "unclear", "beat": n,
                 "detail": f"Beat {n}: {scores[n]['score']} of 5. {scores[n]['problem']}"
                           + (f" Replan scored {rescored[n]['score']} of 5; "
                              + ("kept." if n in retained else "original restored.") if n in rescored
                              else " No second score; original restored." if n in replanned else "")
                           + (f" Still below {MIN_PICTURE_SCORE} of 5, so the beat shows its source lines and "
                              "figures instead of the generated picture." if n in replaced else "")}
                for n in weak]
    if review_note:
        findings.append({"kind": "rescore_unavailable", "detail": review_note})
    return {"check": {"name": "critic", "label": "Scenes are clear",
                      "status": "warn" if weak or review_note else "pass",
                      "summary": f"Average {average:.1f} before, {final_average:.1f} after (of 5) over "
                                 f"{len(scores)} scene(s); {len(weak)} weak, {len(replanned)} planned again, "
                                 f"{len(retained)} kept",
                      "findings": findings[:25],
                      "scores_first": {str(n): score["score"] for n, score in scores.items()},
                      "scores_replanned": {str(n): score["score"] for n, score in rescored.items()},
                      "scores": {str(n): score for n, score in final_scores.items()}},
            "attempts": attempts}


def floor_pictures(weak: list[int], scenes: dict, fallbacks: dict[int, str], safe: dict[int, str],
                   record: dict) -> set[int]:
    """Beats whose generated picture still scores below MIN_PICTURE_SCORE: they show their safe scene (the book's
    lines and figures) instead, and their AI image is dropped from the record. Returns the replaced beats."""
    replaced = set()
    for n in weak:
        scene = scenes.get(n) or {}
        if scene.get("visual") in GENERATED_VISUALS and (scene.get("quality") or 0) < MIN_PICTURE_SCORE and n in safe:
            scenes[n] = {**scene, "safe": True, "low_score_replaced": True, "visual": "book lines and figures"}
            fallbacks[n] = safe[n]
            replaced.add(n)
    if replaced:
        record["ai_images"] = [image for image in record.get("ai_images") or [] if image.get("beat") not in replaced]
    return replaced


def printed_text(deck_dir: Path | None, slides: list) -> list[str]:
    """The text printed on the chapter's PDF pages, read by OCR (local, no model): the numbers of a worked
    example live in its equations, which the PDF stores as symbol pieces ("0.65mA" came out as \\x03 \\x04 \\x05),
    so a teacher's "IC is 0.65mA" was refused as a number not in the book (run 009334b07075). Empty when the
    deck has no PDF or OCR is not available."""
    if deck_dir is None:
        return []
    try:
        import pymupdf

        from . import diagrams, ocr

        pdf = diagrams.source_pdf(deck_dir)
        if not pdf.exists():
            return []
        lines: list[str] = []
        with pymupdf.open(pdf) as doc:
            for slide in slides:
                if 1 <= slide.number <= doc.page_count:
                    page = doc[slide.number - 1]
                    lines += [line.text for line in ocr.read(page, page.rect) if line.text.strip()]
        return lines
    except Exception:  # noqa: BLE001 - without OCR the slides' own text is still the book
        return []


def make_chapter(folder: Path, title: str, spec: dict, slides: list, theme: Theme, knobs: dict, sources: dict,
                 browser, ask: Callable[[str, str, dict], object],
                 stage: Callable[[str], None] = lambda name: None, *, number: int = 1,
                 deck_dir: Path | None = None, next_title: str = "", use_source_plan: bool = False,
                 earlier_claims: dict | Callable[[], dict] | None = None) -> dict:
    """Script, voice, animation, checks and files of one chapter whose lesson passed its checks.
    Returns the chapter's video record. Raises LLMError when the model can not be reached.
    `stage(name)` is told when "script", "voice", "animation" and "video" start, for the progress page."""
    source_texts = lesson.source_texts(slides, knobs["include_notes"]) + printed_text(deck_dir, slides)
    mathematical = math_scenes.looks_mathematical(" ".join(source_texts))
    if mathematical:
        # Maths is explained step by step by code, on the diagram and the board (Razan, 3 December 2026: "for math
        # we will not be generating images, only for illustration"). The model drawings of the backprop exercise
        # wrote Z_1^(2) as code and replaced the network; the first version, the network lighting up step by
        # step, was the best.
        knobs = {**knobs, **MATH_KNOBS}
    values = values_of(knobs)
    if mathematical:
        slide_text = {slide.number: slide.source_texts(knobs["include_notes"]) for slide in slides}
        values["density_support"] = {
            n: math_narration.rectangular_support([line for page in section.get("source_slides", [])
                                                    for line in slide_text.get(page, [])])
            for n, section in enumerate(spec.get("sections") or [], 1)
        }
    font = knobs.get("font", "")
    if tour := video_subject.tour_labels(sources):
        # A slide shown as a diagram is walked through part by part, explained like a teacher (video_subject).
        values |= {"diagram_tour": tour, "teacher": True, "explanations": True,
                   "max_explanations": max(values["max_explanations"], min(video_subject.MAX_TOUR_EXPLAINS, len(tour)))}
    folder.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        (folder / name).unlink(missing_ok=True)

    content = None
    mechanism = {}
    review_checks = []
    if use_source_plan:
        stage("plan")
        content = video_plan.analyze(title, spec, slides, knobs["include_notes"], ask)
        if knobs.get("video_evidence", True) and content.get("approved"):
            # Phase 4: facts looked up in scholarly indexes, quotes checked by code. It is part of the "plan" stage:
            # the app and the frontend know a fixed list of stages, and a new name stopped a real run (row R113).
            claim_evidence.attach(content, ask)
        values["education_plan"] = content
        (folder / "education_plan.json").write_text(json.dumps({key: value for key, value in content.items()
                                                                if key != "attempts"}, ensure_ascii=False, indent=1),
                                                   encoding="utf-8")
        # A corrected value is checked source content: the narration may say it (row R95).
        source_texts += [f"{c['expression']} = {c['correct']}" for c in content.get("corrections") or []]
        bad = content["status"] == "fail" or not content["approved"]
        review_checks = [{"name": "education_review", "label": "Source understanding and verification",
                          "status": "fail" if bad else content["status"],
                          "summary": f"{len(content['approved'])} claim(s) approved, {len(content['blocked'])} withheld",
                          "findings": content["findings"][:25]}]
        if bad:
            reason = next((item["detail"] for item in content["findings"]), "No claims could be verified.")
            return _tokens({"status": "fail", "checks": review_checks, "beats": None, "attempts": content["attempts"],
                            "voice": values["voice"], "seconds": None, "has_player": False, "has_mp4": False,
                            "note": f"Source review stopped the chapter. {reason}",
                            "ai_texts": [], "questions": 0, "animation": {"model": 0, "code": 0}})

    stage("script")
    illustrated = values["animation"] == "illustrated"
    online_art = illustrated and values["online_art"]
    art_choices = video_art.for_sections(spec) if illustrated and not online_art else {}
    values["art_choices"] = art_choices
    if illustrated and content:
        entries, _ = video_plan.source_entries(slides, knobs["include_notes"])
        if callable(earlier_claims):             # the parts before it may still be under review
            earlier_claims = earlier_claims()
        mechanism = semantic_scenes.source_system(entries, content, earlier_claims)
        values["semantic_system"] = mechanism
        if mechanism and earlier_claims:
            # The network of an earlier part shows its values: approved claims of the same chapter.
            source_texts += [claim["statement"] for claim in earlier_claims.values() if claim.get("statement")]
            # A value an earlier part corrected (0.505 printed, 0.5055 worked out) is checked content here too: run
            # 6ec93f3ddbcf showed it on the carried network and the number check blanked 2 beats of part 2.
            source_texts += [f"{(claim.get('correction') or {}).get('expression', '')} = {claim['correction']['correct']}"
                             for claim in earlier_claims.values()
                             if isinstance(claim.get("correction"), dict) and claim["correction"].get("correct")]
    page_html = lesson_page(spec, slides, theme, knobs, sources)
    best, attempts = write_script(spec, title, source_texts, page_html, values, ask, knobs.get("repair_loops", 1))
    best = read_failing_beats(best, spec, slides, title, source_texts, page_html, values, knobs["include_notes"])
    if content:
        attempts = content["attempts"] + attempts
        best["checks"] = review_checks + best["checks"]
    record = {"status": "fail", "checks": best["checks"], "beats": best["beats"], "attempts": attempts,
              "voice": values["voice"], "seconds": None, "has_player": False, "has_mp4": False, "note": "",
              "ai_texts": [], "questions": 0, "animation": {"model": 0, "code": 0}}
    if best["beats"] is not None and _fails(best["checks"]):
        best, dropped = drop_failing_beats(best, spec, source_texts, page_html, values)
        record.update(checks=best["checks"], beats=best["beats"])
        if dropped:
            record["dropped_beats"] = dropped
    if best["beats"] is None or _fails(best["checks"]):
        record["note"] = "The script still failed its checks, so no video was made for this chapter."
        return _tokens(record)
    beats = best["beats"]
    # Give the maths planner each beat's narration so a diagram changes with the subject.
    math_plans = {}
    density_beats = set()
    if illustrated and math_scenes.looks_mathematical(" ".join(source_texts)):
        density_beats = math_scenes.density_derivations(beats)
        try:
            math_plans, math_result = math_scenes.plan_beats(spec.get("sections") or [], beats, ask, video_render._items)
            if math_result is not None:
                attempts.append(_attempt(math_result, "math_scenes", []))
        except LLMError:
            pass
    # Every scene shows a heading: a section with none (a callout, a list of points) shows the one before it, not
    # the chapter's title (heading_of). The script was checked against the plan as it was.
    spec = {**spec, "sections": [
        section if (section.get("heading") or "").strip() or section.get("component") == "quiz"
        else {**section, "heading": heading_of(spec, number, title)}
        for number, section in enumerate(spec.get("sections") or [], start=1)]}

    stage("voice")
    ears, ear_notes = (for_the_ear(beats, ask, title, source_texts) if values["spoken"] and values["voice"] != "mock"
                       else ([None] * len(beats), []))
    for beat, ear in zip(beats, ears):
        if ear:
            beat["spoken"] = ear                       # kept with the beat, so the lecturer sees what was said

    def voice_all(voice: str) -> list[dict]:
        media = []
        for beat, ear in zip(beats, ears):
            # The voice hears the beat as a lecturer says it (for_the_ear), then formulas in words and no broken
            # symbols (readable.py); the script keeps the book's text, which the checks compared.
            say = readable.for_voice(ear or beat["say"])
            explain = readable.for_voice(beat["explain"]) if beat["explain"] else ""
            text = spoken(say) + (" " + explain if explain else "")
            speech = tts.speak(text, voice)
            section = _section(spec, beat["section"]) or {}
            media.append({"audio": speech.audio, "extension": speech.extension, "voice": speech.duration,
                          "length": round(speech.duration + video_render.HOLD, 3),
                          "title": board_math.readable((beat.get("scene") or {}).get("title") or section.get("heading") or title)[:80],
                          "marks": video_render.mark_times(say, explain, speech.words),
                          "cues": _book_cues(beat_cues(speech.words, spoken(say), explain, speech.duration), beat),
                          "words": speech.words, "estimated_timing": speech.estimated_timing})
        return media

    voice_note = None
    try:
        media = voice_all(values["voice"])
    except tts.VoiceError as error:
        # Row R41: the Edge voice could not be reached and the chapter made no video (runs 1d3786dce7ce,
        # 7142f8370113). The whole chapter is spoken again by the offline voice, so it never mixes two.
        other = tts.fallback_voice(values["voice"])
        try:
            if other is None:
                raise error
            media = voice_all(other)
        except tts.VoiceError as final:
            # Row R104: Edge was unreachable for hours and every chapter failed at its last step. The chapter is
            # made silent with even timing and marked for review, so the work is kept and the voice can be redone.
            failed = str(final) + ("" if other is None else f" The {other} voice failed too.")
            media = voice_all("mock")
            other = "mock"
            record["voice_missing"] = failed
            voice_note = {"name": "voice", "label": "Voice", "status": "warn",
                          "summary": f"{failed} The chapter is silent; make the voice again when the voice is reachable.",
                          "findings": [{"kind": "voice_missing", "detail": failed}]}
            record["voice"] = other
        else:
            voice_note = {"name": "voice", "label": "Voice", "status": "warn",
                          "summary": f"{error} The chapter is spoken by the {other} voice instead.",
                          "findings": [{"kind": "fallback", "detail": str(error)}]}
            record["voice"] = other

    stage("animation")
    figures = stage_figures(spec, sources)
    book = Source(source_texts, values["strictness"])
    if illustrated:
        sections = spec.get("sections") or []
        figures = {figure.id: sources[figure.id]["src"]
                   for slide in slides for figure in slide.figures if figure.id in sources
                   and str(sources[figure.id].get("src", "")).startswith("data:image/")}
        assets = illustrated_video.source_assets(beats, sections, slides, figures)
        # A biology slide shown as its own picture (video_subject.slide_pictures) stays on screen on every beat that
        # narrates its slide, not on one beat only: the voice explains what the learner sees on the slide.
        for figure_id, source in sources.items():
            if source.get("slide_picture") and figure_id in figures:
                for beat, group in zip(beats, assets):
                    if (beat.get("section") and figure_id in (sections[beat["section"] - 1].get("figures") or [])
                            and not any(asset.get("figure") == figure_id for asset in group)):
                        group.insert(0, {"figure": figure_id})
        # An equation goes on the board only when every number in it is printed on the page (its text or OCR):
        # the clean lines of a calculation are a vision model's transcription of the page (figure_vision).
        printed = number_set(source_texts)
        assets = [[a for a in group if "equation" not in a or set(numbers_in(a["equation"])) <= printed]
                  for group in assets]
        if content:
            equation_figures = {f.id for slide in slides for f in slide.figures if equation_picture(f)}
            assets = [[asset for asset in group if "figure" in asset and asset["figure"] not in equation_figures]
                      + video_plan.verified_source_equations(beat, content, group)
                      + video_plan.board_calculations(beat, content) for beat, group in zip(beats, assets)]
            source_texts += [asset["equation"] for group in assets for asset in group if "equation" in asset]
            source_texts += [cell for claim in content["approved"].values() if (table := claim.get("table"))
                             for row in table["cells"] for cell in row]
    fallbacks = {}
    safe: dict[int, str] = {}        # the safe scene of each beat, used when its own scene fails (row R39)
    scenes: dict[int, dict] = {}
    drawn: dict[int, tuple[dict, dict | None]] = {}    # illustrated: each beat's checked plan and book section
    used_art = {}
    web_credits = {}
    math_notes: list[str] = []
    blocked_sections = {item["section"] for item in content["blocked"]} if content else set()
    checked_topics = set()
    geometry_source = {
        slide.number: " ".join([*slide.source_texts(knobs["include_notes"]),
                                *(label for figure in slide.figures for label in figure.labels)])
        for slide in slides
    } if illustrated else {}
    for n, beat in enumerate(beats, start=1):
        original = _section(spec, beat["section"])
        section = book_section(original, slides, book, knobs["include_notes"])
        if content and beat["section"] in blocked_sections:
            # Avoid drawing the conflicting page text through the legacy safe fallback.
            section = {"heading": (section or {}).get("heading") or title, "items": []}
        if illustrated:
            # Every planning label must appear verbatim in this section's source slides.
            own = set((original or {}).get("source_slides") or [])
            section_text = [text for slide in slides if slide.number in own
                            for text in slide.source_texts(knobs["include_notes"])]
            source = " ".join(section_text)
            source_words = f" {' '.join(tokens(source))} "
            script_plan = beat.get("visual") or {}
            plan = math_plans.get(n, script_plan)
            if content and plan.get("scene") == "table" and (table := video_plan.verified_table(beat, content)):
                same_axes = plan["rows"] == table["rows"] and plan["cols"] == table["columns"]
                plan = {**plan, "rows": table["rows"], "cols": table["columns"], "cells": table["cells"],
                        "highlight": plan["highlight"] if same_axes else []}
                source += " " + " ".join(table["rows"] + table["columns"] + sum(table["cells"], []))
            if plan.get("kind") == "math":
                if (n in density_beats and plan["scene"] == "bars") or not math_scenes.applies_to_beat(plan, spoken(beat["say"])):
                    plan = {}
                else:
                    scene, notes = math_scenes.check(plan, source)
                    math_notes.extend(f"Beat {n}: {note}" for note in notes)
                    plan = scene or {}
            if n in density_beats and (intervals := math_scenes.piecewise_density(section_text)):
                plan = intervals
                section = {**(section or {}), "heading": "Probability density"}
            nodes = []
            for node in plan.get("nodes") or []:
                label = " ".join(tokens(node["label"]))
                if label and f" {label} " in source_words:
                    nodes.append(node)
            if content and beat.get("scene"):
                proposed_title = beat["scene"]["title"]
                if len(tokens(proposed_title)) <= 6 or book.covers(proposed_title):
                    if set(numbers_in(proposed_title)) <= book.numbers:
                        section = {**(section or {}), "heading": proposed_title}
            if own:
                vicinity = " ".join(text for page, text in geometry_source.items()
                                    if any(abs(page - member) <= 1 for member in own))
                if geometry := vector_scenes.infer(beat["say"], vicinity):
                    plan = geometry
                    section = {**(section or {}), "heading": vector_scenes.TITLES[geometry["scene"]]}
                    source_texts.extend(f"{coord:g}" for coord in geometry.get("point", []))
            heading = (section or {}).get("heading") or title
            callout = illustrated_video.checked_callout(beat, source_words, heading)
            checked = {**beat, "visual": {**plan, "nodes": nodes}, "callout": callout}
            if plan.get("kind") == "math":
                checked["math"] = plan
                beat["visual"] = plan
            elif script_plan.get("kind") == "math":
                beat.pop("visual", None)
            power = illustrated_video.narrated_power(spoken(beat["say"]), source)
            if power:
                checked["power"] = power
            requested = plan.get("asset", "")
            # Keep the custom motion when the narration animates subatomic particles or routing.
            topic = f"{heading} {spoken(beat['say'])}".lower()
            custom_motion = bool(power) or plan.get("scene") in vector_scenes.TITLES or (
                "static code" in topic and "intelligent agents" in topic) or (
                len(nodes) > 1 and any(illustrated_video.choose_icon(node["label"]) in
                                      {"proton", "neutron", "electron", "nucleus"} for node in nodes)
            )
            offered = art_choices.get(beat["section"], [])
            if not online_art and not offered and not beat["section"]:
                offered = video_art.shortlist(spoken(beat["say"]))
            if not requested:
                offered = [asset for asset in offered if asset["id"] not in used_art.values()]
            art = video_art.choose(requested, offered, spoken(beat["say"]), fallback=not custom_motion)
            if art and (uri := video_art.data_uri(art, theme.primary)):
                key = "library:" + art["id"]
                figures[key] = uri
                checked["library_asset"] = {"key": key, "kind": art["kind"]}
                used_art[n] = art["id"]
            if online_art and not custom_motion and len(checked_topics) < web_video_art.MAX_CHAPTER_LOOKUPS:
                public = web_video_art.topic_for(spoken(beat["say"]))
                if public and public not in checked_topics:
                    checked_topics.add(public)
                    if fetched := web_video_art.lookup(public):
                        key = f"web:{n}"
                        figures[key] = fetched["uri"]
                        checked["library_asset"] = {"key": key, "kind": "diagram"}
                        web_credits[n] = {k: fetched[k] for k in ("title", "source", "license")}
            fallbacks[n] = illustrated_video.draw_with_assets(checked, section, title, assets[n - 1])
            scenes[n] = illustrated_video.scene_of(checked, section, assets[n - 1])
            scenes[n]["visual"] = video_visuals.visual_of(checked, assets[n - 1])
            drawn[n] = (checked, section)
            ids = [a["figure"] for a in assets[n - 1] if "figure" in a]
        else:
            ids = [fid for fid in (original or {}).get("figures") or [] if fid in figures]
            fallbacks[n] = video_render.fallback_code(beat, section, title, ids)
            scenes[n] = {"scene": "figure" if ids else "lines", "extras": []}
        safe[n] = video_render.safe_code(section, title, ids)
    semantic = {}
    network_problems = {}
    if mechanism:
        network = mechanism["system"] == semantic_scenes.NETWORK
        for n, (beat, clip) in enumerate(zip(beats, media), start=1):
            if drawn[n][0].get("math") and not network:     # a network scene shows its beat's equation itself
                continue
            if scene := semantic_scenes.plan(mechanism, beat, clip, content, semantic.get(n - 1)):
                semantic[n] = scene
        if network:
            # Phase 5: structure, direction, order, labels and values are checked before anything is drawn.
            for n, problems in zip(sorted(semantic), network_scene.validate(mechanism, [semantic[k] for k in sorted(semantic)])):
                if problems:
                    network_problems[n] = problems
                    del semantic[n]
        for n, scene in semantic.items():
            fallbacks[n] = semantic_scenes.render(media[n - 1]["title"], scene)
            scenes[n] = {"scene": "semantic " + scene["system"], "visual": "drawn diagram",
                         "extras": ["equation"] if scene.get("equation") else []}

    illustration_notes = []
    revisual = None
    visual_of: dict = {}                    # the engine's visual per beat, for a bare redraw after the stage check
    if illustrated and knobs.get("video_illustrations", True):     # on: 3.35 of 5 against 2.3 for the book figures (Atoms)
        # An illustration on every beat (Razan, 1 December 2026): beats with no mechanism drawing and no worked maths
        # board get a drawing planned by one text call and checked by code; a failing plan becomes a hub code builds.
        wanted = [n for n in range(1, len(beats) + 1) if n not in semantic and not drawn[n][0].get("math")]
        page_texts = {s.number: " ".join([s.title or "", *(str(getattr(e, "text", "") or "") for e in s.elements)])
                      for s in slides}
        # The general visual engine (visual_scene): ten reusable parts composed per beat by one text call.
        page_figures = {s.number: [f.id for f in getattr(s, "figures", []) or [] if f.id in figures] for s in slides}
        # Picture first where pictures exist (Razan, 2 December 2026): for biology, medicine, physiology and
        # chemistry, code looks up a free, credited diagram for every beat before planning (OpenStax and Commons
        # files: "Sodium Potassium Pump labeled", "Resting Membrane Potential"), and the planner builds the beat
        # around it. Each found image is offered to one beat only.
        ready, web_credit = {}, {}
        subject = visual_scene.subject_of(" ".join([(content or {}).get("subject", "")] + [b.get("say", "") for b in beats]))
        if subject in visual_scene.PICTURE_SUBJECTS and knobs.get("video_online_art", True):
            from . import commons_images
            used_titles = set()
            phrases, phrase_attempts = visual_scene.image_phrases(beats, wanted, subject, ask)
            attempts = attempts + phrase_attempts
            for n in wanted:
                phrase = phrases.get(n, "")
                found = commons_images.lookup(phrase) if len(phrase.split()) >= 2 else None
                if not found or found["title"] in used_titles:
                    continue
                used_titles.add(found["title"])
                key = f"web:{n}"
                figures[key] = found["uri"]
                web_credit[key] = found
                ready[n] = [{"id": key, "title": found["title"]}]
        visuals_planned, drawing_attempts = visual_scene.plan(beats, wanted, content, page_texts, ask, page_figures, ready)
        attempts = attempts + drawing_attempts
        known = illustration.allowed(content, source_texts)
        chapter_source = " ".join(source_texts + [c.get("statement", "") for c in ((content or {}).get("approved") or {}).values()]
                                  + [beat.get("say", "") for beat in beats])
        failing = {}
        for n in wanted:                       # a bad part is dropped, not the drawing; what still fails is replanned once
            pruned = []
            if visuals_planned.get(n):
                visuals_planned[n], pruned = visual_scene.prune(visuals_planned[n], chapter_source, known)
            problems = visual_scene.validate(visuals_planned[n], chapter_source, known) if visuals_planned.get(n) else ["no plan"]
            if problems:
                # The replan hears why the parts were dropped: told only "no parts", it drew the same numbers again
                # (BMEN 610 run 3400af8e6033, the concentration tables).
                failing[n] = pruned[:4] + problems
                if any("number" in p for p in failing[n]):
                    failing[n].append("the numbers you may write are only: " + ", ".join(sorted(known)[:60]))
        if failing:
            again, repair_attempts = visual_scene.repair(beats, failing, content, page_texts, ask, page_figures,
                                                         ready=ready)
            attempts = attempts + repair_attempts
            for n, visual in again.items():
                visual, _ = visual_scene.prune(visual, chapter_source, known)
                if not visual_scene.validate(visual, chapter_source, known):
                    visuals_planned[n] = visual
        for n in wanted:
            heading = media[n - 1]["title"]
            visual = visuals_planned.get(n)
            problems = visual_scene.validate(visual, chapter_source, known) if visual else ["no plan"]
            if problems and ready.get(n):
                visual = visual_scene.Visual(beat=n, title=heading[:80], parts=[visual_scene.Part(
                    id="img", kind="image", figure=ready[n][0]["id"], x=50, y=52, size=72)])
                problems = visual_scene.validate(visual, chapter_source, known)
            if not problems:
                # A real image (a book figure or a free Commons image) is explained: a vision call checks that it shows
                # what the narration teaches and places its labels; an image that does not fit is left out.
                visual, image_attempts, image_notes = _explain_images(visual, n, beats[n - 1], figures, chapter_source, ask,
                                                                       record, web_credit)
                attempts = attempts + image_attempts
                illustration_notes += image_notes
                problems = [] if visual.parts else ["no part left once its image was left out"]
            if not problems:
                visual_of[n] = visual
                semantic[n] = visual_scene.scene(visual, media[n - 1])
                fallbacks[n] = semantic_scenes.render(heading, semantic[n])
                scenes[n] = {"scene": "visual " + ",".join(sorted({p.kind for p in visual.parts})), "visual": "drawn diagram",
                             "extras": []}
                continue
            # A plan that fails its checks leaves the beat to the book's figures and the storyboard: a hub of words
            # drawn by code scored 1 of 5 where a figure scored 2 to 3 (Atoms, run f22e0bfe21d8).
            illustration_notes.append({"kind": "visual_not_used", "beat": n,
                                       "detail": f"Beat {n}: its visual was not used ({'; '.join(problems[:2])}); "
                                                 "the book's figure or the storyboard shows it."})
        def revisual(only: set[int], notes: str) -> tuple[list[int], list[dict]]:
            """Weak drawings of the visual engine planned again with the critic's words: the storyboard director
            kept them as they were, so 13 weak BMEN 610 beats got no second try (run 4175261bc10c)."""
            mine = sorted(n for n in only if (semantic.get(n) or {}).get("system") == visual_scene.SYSTEM)
            words = {n: [line.split(":", 1)[1].strip() for line in notes.splitlines() if line.startswith(f"Beat {n}:")]
                     for n in mine}
            got, tried = visual_scene.repair(beats, {n: w or ["unclear"] for n, w in words.items()}, content, page_texts,
                                             ask, page_figures, why=visual_scene.REVIEWED, ready=ready)
            done = []
            for n, visual in got.items():
                visual, _ = visual_scene.prune(visual, chapter_source, known)
                if visual_scene.validate(visual, chapter_source, known):
                    continue
                visual, more, _ = _explain_images(visual, n, beats[n - 1], figures, chapter_source, ask, record,
                                                  web_credit)
                tried += more
                if not visual.parts or visual_scene.validate(visual, chapter_source, known):
                    continue
                visual_of[n] = visual
                again = visual_scene.scene(visual, media[n - 1])
                fallbacks[n] = semantic_scenes.render(media[n - 1]["title"], again)
                scenes[n] = {"scene": "visual " + ",".join(sorted({p.kind for p in visual.parts})),
                             "visual": "drawn diagram", "extras": []}
                done.append(n)
            return done, tried
        drawn_count = sum(1 for s in semantic.values() if s.get("system") in (illustration.SYSTEM, visual_scene.SYSTEM))
        record["checks"].append({
            "name": "illustrations", "label": "An illustration on every beat",
            "status": "warn" if illustration_notes else "pass",
            "summary": f"{drawn_count} beat(s) illustrated ({len(illustration_notes)} left to the book figures), "
                       f"{len(semantic) - drawn_count} by a mechanism drawing",
            "findings": illustration_notes[:25]})

    visuals = None
    anchors = None
    protected = set(semantic)
    reviewed = set()
    figure_anchors = _locate_figure_anchors(slides, figures, deck_dir) if illustrated else {}
    if illustrated:
        # Row R43: a chapter of text cards is dull. Beats with no visual get an AI image until the
        # chapter reaches the share the Visuals setting asks for, within its AI image limit.
        have = {n: scenes[n].get("visual", "") for n in drawn}
        headings = {n: (section or {}).get("heading") or title for n, (_, section) in drawn.items()}
        anchor_info = {"images": 0, "cost": 0.0, "failed": [], "ai_images": [], "attempts": []}
        if knobs.get("video_storyboard", True) and knobs.get("video_director", True):
            geometries = {n for n in drawn if n in semantic or drawn[n][0].get("math", {}).get("scene") in vector_scenes.TITLES}
            geometry_sections = {beats[n - 1]["section"] for n in geometries} - {
                beat["section"] for n, beat in enumerate(beats, 1) if n not in geometries}
            anchors, anchor_info = section_anchors(spec, beats, slides, figures, knobs, theme, ask, geometry_sections)
            reviewed = anchor_info["reviewed"]
            for n, beat in enumerate(beats, 1):
                section_number = beat["section"]
                if n in semantic or section_number not in reviewed:
                    continue
                key = (anchors.get(section_number) or {}).get("figure")
                prior = assets[n - 1]
                relevant = [asset for asset in prior if "figure" not in asset or asset["figure"] == key]
                if relevant == prior:
                    continue
                assets[n - 1] = relevant
                checked, section = drawn[n]
                fallbacks[n] = illustrated_video.draw_with_assets(checked, section, title, relevant)
                scenes[n] = {**illustrated_video.scene_of(checked, section, relevant),
                             "visual": video_visuals.visual_of(checked, relevant)}
                safe[n] = video_render.safe_code(section, title, [asset["figure"] for asset in relevant if "figure" in asset])
            draw_section_anchors(beats, anchors, drawn, assets, title, fallbacks, scenes, safe,
                                 skip=set(semantic),
                                 figure_anchors=figure_anchors)
            # Keep intact equations and extra source figures when a storyboard would replace them.
            protected |= {n for n, beat in enumerate(beats, 1)
                         if drawn[n][0].get("power") or any("equation" in asset or ("figure" in asset and asset["figure"] !=
                                (anchors.get(beat["section"]) or {}).get("figure")) for asset in assets[n - 1])}
            protected.update(n for n, (checked, _) in drawn.items() if checked.get("math"))
            directed = direct_storyboard(spec, beats, slides, figures, drawn, knobs, theme, title, ask, fallbacks,
                                         scenes, media, anchors=anchors, keep=protected, reviewed=reviewed,
                                         figure_anchors=figure_anchors)
            curtailed = limit_icon_runs(beats, drawn, title, fallbacks, scenes)
            draw_math_scenes(beats, drawn, assets, title, fallbacks, scenes, protected, media)
            if curtailed and directed["check"]:
                directed["check"]["findings"] += curtailed
                directed["check"]["status"] = "warn"
            have = {n: scenes[n].get("visual", "") for n in drawn}
        else:
            directed = direct_pictures(spec, beats, slides, figures, drawn, knobs, theme, title, ask, fallbacks, scenes,
                                       keep=set(semantic))
        for n in directed["beats"]:
            have[n] = scenes[n]["visual"]
        # What the director left without a picture is filled as before, within what is left of the limit.
        rest = {**knobs, "video_ai_image_limit": max(0, int(knobs.get("video_ai_image_limit", 10)) - directed["images"])}
        pictures, failed, image_cost = (({}, [], 0.0) if anchors is not None else
                                        video_visuals.add_images(beats, headings, have, rest, theme.colors()))
        failed = anchor_info["failed"] + directed["failed"] + failed
        image_cost = round(image_cost + anchor_info["cost"] + directed["cost"], 4)
        for n, uri in pictures.items():
            key = f"ai:{n}"
            figures[key] = uri
            checked, section = drawn[n]
            with_image = assets[n - 1] + [{"figure": key, "ai": True}]
            fallbacks[n] = illustrated_video.draw_with_assets(checked, section, title, with_image)
            scenes[n] = {**illustrated_video.scene_of(checked, section, with_image), "visual": "AI image"}
            have[n] = "AI image"
        visuals = (knobs.get("video_visuals", "balanced"), failed)
        record["ai_images"] = anchor_info["ai_images"] + directed["ai_images"] + [
            {"id": f"img{n}", "beat": n, "approved": False,
             "text": f"{video_visuals.AI_CAPTION}: " + (beats[n - 1].get("picture") or headings.get(n, ""))[:160]}
            for n in sorted(pictures)]
        record["image_cost"] = image_cost
        if directed["check"]:
            record["director"] = directed["check"]
        attempts = attempts + anchor_info["attempts"] + directed["attempts"]
    if illustrated:
        toured = tour_scenes(beats, spec, sources, figures, title, fallbacks, scenes, safe)
        if toured:
            record["checks"].append(toured)
    if used_art:
        record["visual_assets"] = used_art
    if online_art:
        record["web_illustrations"] = web_credits
    drawing = browser is not None and getattr(browser, "available", False)
    if values["animation"] == "model":
        made = video_code.animate(title, spec, beats, media, fallbacks, figures, theme, font, source_texts,
                                  values["strictness"], browser, ask, knobs.get("repair_loops", 1))
    else:
        made = {"codes": {}, "fallback": {}, "attempts": [], "findings": {}}
    codes = made["codes"]
    used = {n: ("model" if n in codes else "code") for n in range(1, len(beats) + 1)}
    questions = video_render.questions_of(spec, beats) if values["questions"] and (
        not content or content["status"] == "pass") else []
    def render_page(questions: list[dict], *, capture: bool = False) -> str:
        return video_render.page(title, theme, media, codes, fallbacks, figures, questions, font,
                                 capture=capture, number=number, illustrated=illustrated,
                                 outline=outline_of(spec), next_title=next_title)

    def measure_stage() -> dict | None:
        if not drawing:
            return None
        probe = browser.probe_page(render_page(questions, capture=True), PROBE_JS, [len(media)])
        for m, end in zip(media, probe.get("ends") or []):
            if isinstance(end, (int, float)) and end > 0:
                m["length"] = round(float(end), 3)   # the beat as the engine plays it: voice, motion and hold
        return probe

    reason = "" if drawing else (getattr(browser, "reason", "") if browser is not None else "") or "No browser"
    if illustrated:
        draw_math_scenes(beats, drawn, assets, title, fallbacks, scenes, protected, media)
        for n, (checked, _) in drawn.items():
            plan = checked.get("math") or {}
            if plan.get("scene") in {"components", "differential length", "differential area",
                                     "differential volume", "intervals", "urn"}:
                clip = media[n - 1]
                clip["comprehension"] = values["comprehension"]
                clip["length"] = round(clip["voice"] + max(video_render.HOLD, clip["comprehension"]), 3)
    named = set().union(*[math_scenes.colors(d[0]["math"]) for d in drawn.values() if d[0].get("math")]) if illustrated else set()
    if any(scene.get("system") == semantic_scenes.NETWORK for scene in semantic.values()):
        # The network's own named colours (goal, backward pass, factor pairs) are allowed; every other colour still
        # has to be a theme colour. Without this the colour check blanked 7 backprop beats (run 86f40f558427).
        named |= set(network_scene.COLORS.values()) | set(network_scene.PAIRS)
    critic = None
    if illustrated and drawing and knobs.get("video_director", True) and knobs.get("video_critic", True):
        def replan_weak(only, notes, left):
            done, tried = revisual(set(only), notes) if revisual else ([], [])
            rest = direct_storyboard(
                spec, beats, slides, figures, drawn, knobs, theme, title, ask, fallbacks, scenes,
                media, only=set(only) - set(done), critique=notes, image_limit=left, anchors=anchors,
                keep=set(semantic) | {n for n in drawn if drawn[n][0].get("math")},
                reviewed=reviewed, figure_anchors=figure_anchors)
            return {**rest, "beats": sorted(set(rest["beats"]) | set(done)), "attempts": tried + rest["attempts"]}
        critic = critic_pass(beats, media, scenes, render_page, browser, ask, knobs, record, replan_weak,
                             fallbacks, safe)
        attempts = attempts + critic.pop("attempts")
    svg_check = None
    if illustrated and knobs.get("video_svg_scenes") and drawing:
        # Each weak section drawn once by the model as SVG, kept only when code and a second model accept it
        # (svg_scene). After the critic: a beat it scored 2 or less is weak, whatever drew it (backprop run
        # 1b8f2f13af16: equation cards scored 1 and 2 and were not drawn, as they were not icons).
        drawn_svg = video_svg.draw_sections(spec, beats, slides, media, figures, fallbacks, scenes, theme, knobs, ask,
                                            browser)
        svg_check = drawn_svg["check"]
        record["svg_scenes"] = drawn_svg["sections"]
        attempts = attempts + [_attempt(result, mode, []) for mode, result in drawn_svg["results"]]
    probe = measure_stage()
    stage_result = stage_check(probe, len(beats), source_texts, values["strictness"], theme, reason, set(codes),
                               density=illustrated, extra_colors=named)
    redrawn: list[dict] = []
    if stage_result["status"] == "fail":
        # One bad beat no longer fails the chapter (row R39): each failing beat is drawn again as its safe
        # scene, and the whole stage is measured again. The chapter fails only if a safe scene fails too.
        failing = [n for n in stage_result["beats"] if n in safe]
        # A drawing of the visual engine first loses its free labels and is measured again: the overlap is
        # usually a label, and a page of text is what the video must not show (BMEN 610 run ff7128b86108).
        bared = [n for n in failing if n in visual_of and n not in codes]
        if bared:
            kept = {n: (fallbacks[n], scenes.get(n)) for n in bared}
            for n in bared:
                fallbacks[n] = semantic_scenes.render(media[n - 1]["title"],
                                                      visual_scene.scene(visual_scene.bare(visual_of[n]), media[n - 1]))
            probe = measure_stage()
            stage_result = stage_check(probe, len(beats), source_texts, values["strictness"], theme, reason, set(codes),
                                       density=illustrated, extra_colors=named)
            still = set(stage_result["beats"]) if stage_result["status"] == "fail" else set()
            # Overlap alone is a readability warning: the drawing stays rather than a safe scene that showed a blank
            # page with a title (BMEN 610 run 41dfa4e60172, chapter 2 beat 10). Text not from the book, clipped
            # text or a false equation still sends the beat to its safe scene.
            serious = {f.get("beat") for f in stage_result.get("findings") or []
                       if f.get("kind") not in ("overlap", "empty_stage")}
            for n in bared:
                if n in still and n not in serious:
                    still.discard(n)
                    fallbacks[n] = kept[n][0]
                    scenes[n] = {**(kept[n][1] or {}), "overlap_kept": True}
                    continue
                if n in still:
                    fallbacks[n] = kept[n][0]
                else:
                    scenes[n] = {**(kept[n][1] or {}), "labels_removed": True}
            failing = [n for n in failing if n not in bared or n in still] + \
                      [n for n in stage_result["beats"] if n in safe and n not in failing and stage_result["status"] == "fail"]
        redrawn = [{**f, "detail": f"{f['detail']} The beat is drawn again as a safe scene."}
                   for f in stage_result["findings"] if f.get("beat") in failing]
        for n in failing:
            # The measurement keeps the scene that failed, so the report shows which scenes need work.
            failed = {"scene": "model code", "extras": []} if n in codes else scenes.get(n, {})
            scenes[n] = {**failed, "safe": True}
            fallbacks[n] = safe[n]
            media[n - 1].pop("comprehension", None)
            codes.pop(n, None)
            used[n] = "code"
        probe = measure_stage()
        stage_result = stage_check(probe, len(beats), source_texts, values["strictness"], theme, reason, set(codes),
                                   density=illustrated, extra_colors=named)
    record["checks"] = best["checks"] + [animation_check(used, made["fallback"], values["animation"])] + (
        [svg_check] if svg_check else [])
    if illustrated:
        drawn_math = sorted(n for n in drawn if drawn[n][0].get("math") and not scenes[n].get("safe"))
        record["checks"].append({
            "name": "math_scenes", "label": "Maths scenes", "status": "warn" if math_notes else "pass",
            "summary": (f"{len(drawn_math)} beat(s) drawn as a maths scene"
                        + (f"; {len(math_notes)} number(s) or colour(s) not in the book left out" if math_notes else "")),
            "findings": [{"kind": "math", "detail": note} for note in math_notes[:20]]})
    if illustrated and any(scene.get("scene", "").startswith("geometry ") for scene in scenes.values()):
        built = sum(scene.get("scene", "").startswith("geometry ") and not scene.get("safe")
                    for scene in scenes.values())
        record["checks"].append({"name": "geometry", "label": "Cartesian constructions",
                                 "status": "pass" if built else "warn",
                                 "summary": f"{built} scene(s) use source-grounded geometry",
                                 "findings": []})
    if illustrated:
        component_rows = [{"beat": n, **scene["component_cues"]} for n, scene in scenes.items()
                          if scene.get("component_cues") and not scene.get("safe")]
        if component_rows:
            count = sum(row["source"] == "word timings" for row in component_rows)
            record["checks"].append({
                "name": "component_timing", "label": "Vector components follow the narration",
                "status": "pass" if count == len(component_rows) else "warn",
                "summary": f"{count} of {len(component_rows)} vector construction(s) use word timings",
                "findings": [{"kind": "timing", "beat": row["beat"],
                              "detail": f"Component reveals use {row['source']}."} for row in component_rows
                             if row["source"] != "word timings"],
                "scenes": component_rows,
            })
    if mechanism:
        findings = []
        rendered = {n: scene for n, scene in semantic.items() if not scenes[n].get("safe")}
        for n, scene in semantic.items():
            if n not in rendered or scene["timing"] == "estimated staging":
                detail = ("The semantic drawing failed the stage check. The source preview is shown."
                          if n not in rendered else "The animation uses estimated staging because speech cues were missing.")
                findings.append({"kind": "semantic_scene", "beat": n, "detail": f"Beat {n}: {detail}"})
        for n, problems in network_problems.items():
            findings.append({"kind": "network_check", "beat": n,
                             "detail": f"Beat {n}: the network drawing was not used ({'; '.join(problems[:3])})."})
        for item in mechanism.get("findings") or []:
            findings.append({"kind": "network_" + item["kind"], "detail": item["detail"]})
        if not rendered:
            findings.append({"kind": "semantic_scene", "detail": "No supported state-driven scene was rendered."})
        elif mechanism["system"] == semantic_scenes.SERIES and not mechanism["equation"]:
            findings.append({"kind": "semantic_scene",
                             "detail": "The circuit is shown without a numerical plot because its equation was not approved."})
        record["checks"].append({
            "name": "semantic_scene", "label": "Source-grounded mechanisms",
            "status": "warn" if findings else "pass",
            "summary": f"{len(rendered)} of {len(semantic)} mechanism scenes rendered",
            "findings": findings,
        })
        (folder / "semantic-scenes.json").write_text(json.dumps({
            "version": semantic_scenes.VERSION, "source_system": mechanism,
            "scenes": [{"beat": n, "rendered": n in rendered, **scene} for n, scene in semantic.items()],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    if voice_note:
        record["checks"].append(voice_note)
    if values["spoken"] and values["voice"] != "mock":
        kept = sum(1 for ear in ears if ear)
        record["checks"].append({"name": "spoken_words", "label": "Words for the voice",
                                 "status": "warn" if ear_notes else "pass",
                                 "summary": f"{kept} of {len(beats)} beats said in words for the ear" + (
                                     f"; {len(beats) - kept} said by code" if kept < len(beats) else ""),
                                 "findings": [{"kind": "spoken", "detail": note} for note in ear_notes]})
    if record.get("director"):
        record["checks"].append(record.pop("director"))
    if critic:
        record["checks"].append(critic["check"])
    if visuals:
        level, failed = visuals
        final_visuals = {n: scene.get("visual", "") for n, scene in scenes.items() if not scene.get("safe")}
        record["checks"].append(video_visuals.visuals_check(final_visuals, len(beats), level, failed))
    if redrawn:
        count = len({f["beat"] for f in redrawn})
        record["checks"].append({"name": "safe_scene", "label": "Beats drawn again simply", "status": "warn",
                                 "summary": f"{count} beat(s) failed on the stage and are drawn as a safe scene: "
                                            "the book's lines and figures, one page at a time",
                                 "findings": redrawn[:25], "beats": sorted({f["beat"] for f in redrawn})})
    kept_overlaps = {n for n, scene in scenes.items() if scene.get("overlap_kept")}
    if stage_result["status"] == "fail" and kept_overlaps and all(
            f.get("beat") in kept_overlaps and f.get("kind") in ("overlap", "empty_stage")
            for f in stage_result["findings"] if f.get("kind") != "empty_stage" or f.get("beat") in stage_result["beats"]):
        stage_result = {**stage_result, "status": "warn",
                        "summary": stage_result["summary"] + f"; overlaps kept on {len(kept_overlaps)} drawing(s) "
                                                             "rather than a page of text"}
    record["checks"].append(stage_result)
    record["animation"] = {"model": sum(1 for how in used.values() if how == "model"),
                           "code": sum(1 for how in used.values() if how == "code")}
    record["questions"] = len(questions)
    record["seconds"] = round(sum(m["length"] for m in media), 1)
    record["beats"] = [{**beat, "duration": m["length"], "animation": used[n]}
                       for n, (beat, m) in enumerate(zip(beats, media), start=1)]
    record["ai_texts"] = [{"id": f"b{index}", "beat": index, "text": beat["explain"], "approved": False}
                          for index, beat in enumerate(beats, start=1) if beat["explain"]]
    # Teacher narration in the AI's own words (its numbers and names checked against the book): one approval
    # each, in the same list, so nothing new reaches students unread.
    taught = next((set(c.get("taught") or []) for c in best["checks"] if c["name"] == "ai_text"), set())
    record["ai_texts"] += [{"id": f"t{index}", "beat": index, "text": spoken(beat["say"]), "approved": False,
                            "teacher": True} for index, beat in enumerate(beats, start=1) if index in taught]
    # An AI image waits for the lecturer's approval like an AI explanation, in the same list.
    record["ai_texts"] += record.get("ai_images") or []
    record["attempts"] = attempts + [{**a, "kind": "animation_" + a["kind"]} for a in made["attempts"]]
    stage_reasons = {}
    for finding in redrawn:
        stage_reasons.setdefault(finding["beat"], []).append(finding["detail"])
    for n, how in used.items():
        scene = scenes[n]
        if n in stage_reasons:
            scene.update(render_mode="fallback", render_reason=" ".join(stage_reasons[n]))
        elif how == "model":
            scenes[n] = {"scene": "model code", "extras": [], "render_mode": "custom",
                         "render_reason": "Model code passed the animation checks."}
        elif n in made["fallback"]:
            scene.update(render_mode="fallback", render_reason=made["fallback"][n])
        else:
            reason = ("Validated source and narration selected a state-driven scene." if n in semantic
                      else f"Selected by {values['animation']} mode.")
            scene.update(render_mode="procedural", render_reason=reason)
    record["measure"] = measure.beat_rows(record["beats"], spec, slides, record["checks"], scenes)
    (folder / "measure.json").write_text(json.dumps(record["measure"], ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "script.json").write_text(json.dumps(record["beats"], ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "animation.json").write_text(json.dumps({"codes": codes, "fallbacks": fallbacks, "fallback": made["fallback"]},
                                                      ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "video.html").write_text(render_page(questions),
                                       encoding="utf-8")
    (folder / "video.srt").write_text(srt(media), encoding="utf-8")
    # Exact scene timing for the scene model (phase 2): the player keeps only rounded voice lengths.
    timing = {"voice": [m["voice"] for m in media], "length": [m["length"] for m in media], "offsets": None}
    (folder / "timing.json").write_text(json.dumps(timing), encoding="utf-8")
    record["has_player"] = True
    # Phase 6 gate: nothing drawn after it is spoken, and subtitles inside their beat's voice.
    sync = sync_check.chapter(folder)
    record["checks"].append({
        "name": "sync", "label": "Narration and screen in step",
        "status": "pass" if sync["ok"] else "warn",
        "summary": (f"{sync['events']} drawn value(s) on time, subtitles within the voice" if sync["ok"] else
                    f"{len(sync['late'])} drawn value(s) shown after they are spoken, {len(sync['subtitles'])} subtitle(s) off"),
        "findings": ([{"kind": "late", "beat": item["beat"], "detail": f"Beat {item['beat']}: {item['value']} is shown "
                       f"at {item['shown']} s but spoken at {item['spoken']} s."} for item in sync["late"]] +
                     [{"kind": "subtitle", "detail": f"{item['beat']}: '{item['cue']}' runs from {item['at']} to "
                       f"{item['end']} s, the voice is {item['voice']} s."} for item in sync["subtitles"]])[:25]})
    if _fails(record["checks"]):
        record["note"] = "The animation failed its checks, so the chapter needs a look before it is shared."
        return _tokens(record)
    ffmpeg = ffmpeg_path()
    if not drawing:
        record["note"] = f"No MP4: {reason}."
    elif not values["mp4"]:
        record["note"] = "MP4 switched off."
    elif not ffmpeg:
        record["note"] = "No MP4: ffmpeg was not found on the worker. The interactive player works without it."
    else:
        stage("video")
        try:
            capture = render_page([], capture=True)
            build_mp4(capture, media, folder / "video.mp4", ffmpeg, browser, values["fps"])
            offsets = [frame / values["fps"] for frame in frame_boundaries(media, values["fps"])]
            (folder / "video.srt").write_text(srt(media, offsets), encoding="utf-8")
            (folder / "timing.json").write_text(json.dumps({**timing, "offsets": offsets}), encoding="utf-8")
            record["has_mp4"] = True
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            record["note"] = f"No MP4: {error}"
    record["status"] = "review" if (record["ai_texts"] or (content and content["status"] == "warn")
                                    or record.get("voice_missing") or record.get("dropped_beats")) else "pass"
    if record.get("voice_missing"):
        record["note"] = (record.get("note", "") + " The voice could not be reached, so this chapter is silent.").strip()
    return _tokens(record)


def _tokens(record: dict) -> dict:
    record["input_tokens"] = sum(a.get("input_tokens", 0) for a in record["attempts"])
    record["output_tokens"] = sum(a.get("output_tokens", 0) for a in record["attempts"])
    return record


# --------------------------------------------------------------- mock model
INVENTED = "This idea was first described in 1987 and is the most important result of the whole book."


def mock_reply(context: dict, sloppy: float, rng) -> str:
    """The offline model: a beat for the title and each section, made of the section's own words, with
    a reveal mark on each list item and a highlight on the first words. With explanations allowed it
    adds one. A higher temperature sometimes adds a sentence that is not in the book."""
    spec = context["spec"]
    limit = int(context.get("scene_words") or 45)
    beats = [{"section": 0, "say": f"Let us look at {spec.get('title') or 'this chapter'}.", "marks": {}, "explain": ""}]
    for position, section in enumerate(spec.get("sections") or [], start=1):
        if section.get("component") == "quiz":
            continue                                       # the player asks the questions; the voice does not
        items = [item for item in section.get("items") or [] if isinstance(item, dict)]
        body = [str(t) for t in [section.get("text") or ""] + [i.get("title") or i.get("text") or "" for i in items]
                if str(t).strip()]
        if not body and not section.get("heading"):
            continue
        say, marks = (f"Next, {section['heading']}. " if section.get("heading") else ""), {}
        if items:
            for index, item in enumerate(items[:6], start=1):
                words = (item.get("title") or item.get("text") or "").split()[:8]
                if words:
                    say += f"[[r{index}]]{' '.join(words)}. "
                    marks[f"r{index}"] = {"reveal": index}
        else:
            words = " ".join(body).split()[:limit - 4]
            if words:
                say += "[[h]]" + " ".join(words)
                marks["h"] = {"highlight": " ".join(words[:3])}
        beats.append({"section": position, "say": say.strip(), "marks": marks,
                      "explain": "Think of it like an everyday example." if context.get("explanations") and position == 1 else ""})
    if len(beats) > 1 and rng.random() < sloppy * 0.6:
        beats[1]["say"] += " " + INVENTED
    return json.dumps({"beats": beats}, ensure_ascii=False)
