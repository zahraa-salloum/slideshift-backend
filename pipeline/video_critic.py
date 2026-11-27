"""The scene critic (row R48): a model looks at a picture of each scene and scores how clear it is.

"Clear and obvious" was judged only by watching. The critic makes it a number: one picture per beat,
taken near its end, all sent in one call to a model that can see, with the rules of a good scene (the
hand made C3 preview): one idea, a picture that argues the point, readable, labels that fit. Each beat
gets a score from 1 to 5, a problem and a fix in words. Beats that score 2 or less are planned again
by the storyboard director once, with the critic's words. The scores go into the measurement, so the
report shows which templates and content kinds look weak.

The critic only judges. It never writes the scene: what it says goes back to the storyboard director,
whose plan is checked by code as before.
"""
from __future__ import annotations

import json

import pymupdf

from . import replies
from .checks.narration import spoken

WEAK = 2
FRAME_SHARE = 0.9          # the picture is taken here in the beat, when everything has come in
MAX_SIDE = 800

SYSTEM_CRITIC = """You review the scenes of an animated explainer video for university students.
Each picture is the end of one scene, given with the words the voice says during it.
Score each scene from 1 to 5 on whether a student understands its idea at a glance:
5 clear and obvious: one idea, the picture argues the point (like a code icon becoming a robot for "from
  static code to intelligent agents"), labels short and readable.
3 fine but plain: correct, but the picture only decorates, or the student must read to understand.
1 confusing: the picture does not match what the voice says, a metaphor misleads (a clock for alpha
  particles), text is cut or crowded, or the scene shows nothing that helps.
For a scene scoring 3 or less, say the problem in one sentence and the fix in one sentence, for example
"use an image of alpha particles bouncing off a gold foil instead of a clock icon".
Reply with JSON only: {"scenes": {"<beat number>": {"score": <1-5>, "problem": "...", "fix": "..."}}}"""


def small_png(jpeg: bytes) -> bytes:
    """A picture of the stage at most 800 pixels wide, as PNG, for the critic."""
    picture = pymupdf.Pixmap(jpeg)
    if picture.width > MAX_SIDE:
        scale = MAX_SIDE / picture.width
        picture = pymupdf.Pixmap(picture, MAX_SIDE, int(picture.height * scale), None)
    return picture.tobytes("png")


def frames(capture_page: str, media: list[dict], numbers: list[int], browser) -> list[bytes]:
    """One picture per beat in `numbers` (1 based), taken near the end of the beat."""
    shots: list[bytes] = []
    wanted = [(n - 1, round(float(media[n - 1]["length"]) * FRAME_SHARE, 2)) for n in numbers]
    browser.film(capture_page, wanted, shots.append)
    return [small_png(shot) for shot in shots]


def prompt_user(beats: list[dict], numbers: list[int]) -> str:
    lines = [f"Picture {i}: beat {n}. The voice says: {spoken(beats[n - 1]['say'])[:400]}"
             for i, n in enumerate(numbers, start=1)]
    return "\n".join(lines) + "\n\nScore each scene."


def parse(reply: str, numbers: list[int]) -> dict[int, dict]:
    from .pipeline import _strip_fences       # pipeline imports this module through video.py
    try:
        data, _ = replies.read_object(_strip_fences(reply or ""))
    except (ValueError, json.JSONDecodeError):
        return {}
    raw = data.get("scenes") if isinstance(data, dict) else None
    found = {}
    for key, value in (raw or {}).items() if isinstance(raw, dict) else []:
        n = int(key) if str(key).isdigit() else 0
        if n in numbers and isinstance(value, dict) and isinstance(value.get("score"), (int, float)):
            score = max(1, min(5, int(value["score"])))
            found[n] = {"score": score, "problem": " ".join(str(value.get("problem") or "").split())[:240],
                        "fix": " ".join(str(value.get("fix") or "").split())[:240]}
    return found


def critique(beats: list[dict], media: list[dict], numbers: list[int], capture_page: str, browser, ask) -> tuple[dict, object]:
    """({beat: {"score", "problem", "fix"}}, the LLMResult). LLMError and RuntimeError are left to the caller."""
    shots = frames(capture_page, media, numbers, browser)
    result = ask(SYSTEM_CRITIC, prompt_user(beats, numbers),
                 {"mode": "video_critic", "numbers": numbers, "images": shots, "repair": False, "attempt": 0})
    return parse(result.text, numbers), result


def notes_for(scores: dict[int, dict], numbers: list[int]) -> str:
    """The critic's words on the beats to plan again, for the storyboard director."""
    return "\n".join(f"Beat {n}: scored {scores[n]['score']} of 5. Problem: {scores[n]['problem']} Fix: {scores[n]['fix']}"
                     for n in numbers if n in scores)


def mock_reply(context: dict) -> str:
    return json.dumps({"scenes": {str(n): {"score": 4, "problem": "", "fix": ""} for n in context.get("numbers") or []}})
