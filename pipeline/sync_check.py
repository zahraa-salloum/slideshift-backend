"""Narration and screen in step (VIDEO_QUALITY_PLAN phase 6 gate).

Two questions about a finished chapter, answered from its saved player data (video.html TIMINGS) and its drawn
mechanism scenes (semantic-scenes.json), without a model:

* is anything spoken before it appears? A drawn event that shows a value (z = 0.48) must be on screen no later
  than the moment the narration says that value;
* are the subtitles within tolerance of the audio? Each beat's cues are ordered, do not overlap, and end within
  the beat's voice.

    report = sync_check.chapter(folder)        # {"events": n, "late": [...], "subtitles": [...], "ok": bool}
"""
from __future__ import annotations

import json
import re
from pathlib import Path

LATE = 0.3            # seconds an event may trail the word that names it
SUBTITLE = 0.3        # seconds a cue may run past the voice


def _page_json(page: str, marker: str):
    if marker not in page:
        return None
    start = page.index(marker) + len(marker)
    return json.JSONDecoder().raw_decode(page[start:])[0]


def _value_text(value: float) -> str:
    return f"{value:.6f}".rstrip("0").rstrip(".")


def spoken_at(cues: list, value: float) -> float | None:
    """When the narration says the value: the cue that contains it, placed by the value's word position."""
    text = _value_text(value)
    for at, words, end in cues:
        plain = words.replace("AI added · ", "")
        m = re.search(rf"(?<![\d.]){re.escape(text)}(?![\d])", plain)
        if m:
            share = len(plain[:m.start()].split()) / max(len(plain.split()), 1)
            return round(at + (end - at) * share, 3)
    return None


def scheduled(events: list[dict], duration: float) -> list[float]:
    """The times the renderer shows each event: its cue, or the even staging of semantic.js, never earlier than
    the one before."""
    times, last = [], 0.0
    for i, event in enumerate(events):
        at = event.get("at")
        if at is None:
            at = duration * (.15 + .7 * i / max(1, len(events) - 1))
        at = max(min(duration - .1, at), last)
        times.append(round(at, 3))
        last = at
    return times


def chapter(folder: Path) -> dict:
    folder = Path(folder)
    page = (folder / "video.html").read_text(encoding="utf-8") if (folder / "video.html").exists() else ""
    timings = _page_json(page, "window.TIMINGS = ") or {}
    late, subtitles, events = [], [], 0
    for key, beat in timings.items():
        dur = float(beat.get("dur") or 0)
        previous_end = 0.0
        for at, text, end in beat.get("cues") or []:
            if end < at or at < previous_end - 0.05 or end > dur + SUBTITLE:
                subtitles.append({"beat": key, "cue": text[:60], "at": at, "end": end, "voice": dur})
            previous_end = max(previous_end, end)
    semantic = folder / "semantic-scenes.json"
    scenes = json.loads(semantic.read_text(encoding="utf-8"))["scenes"] if semantic.exists() else []
    for scene in scenes:
        if not scene.get("rendered", True) or not scene.get("events"):
            continue
        beat = timings.get(f"b{scene['beat']}") or {}
        dur = float(beat.get("dur") or 0)
        for event, shown in zip(scene["events"], scheduled(scene["events"], dur)):
            if event.get("value") is None:
                continue
            events += 1
            said = spoken_at(beat.get("cues") or [], event["value"])
            if said is not None and shown > said + LATE:
                late.append({"beat": scene["beat"], "value": event["value"], "shown": shown, "spoken": said})
    return {"events": events, "late": late, "subtitles": subtitles, "ok": not late and not subtitles}
