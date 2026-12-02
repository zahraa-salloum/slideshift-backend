"""Audit a generated chapter in a browser without making new provider requests."""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

from . import config, video
from .checks import LayoutChecker
from .checks.animation import PROBE_JS
from .schemas import Deck, Theme


PLAYER_PROBE = r"""
async () => {
  const ids = BEATS.map(beat => beat.id);
  const cover = document.getElementById('cover');
  if (cover) cover.hidden = true;
  const media = [];
  for (const [index, id] of ids.entries()) {
    if (!/^b\d+$/.test(id)) continue;
    const { dur, cues, src } = TIMINGS[id];
    seek(index, false);
    media.push({
      id, index, voice_seconds: dur, scene_seconds: P.end, audio_present: Boolean(src),
      captions_valid: cues.every(([start, , end], i) =>
        start >= 0 && end >= start && end <= dur + .05 && (!i || start >= cues[i-1][0])),
    });
  }
  const missing_assets = [];
  await Promise.all(Object.entries(SS_FIGURES).map(async ([key, uri]) => {
    if (typeof uri !== 'string' || !uri.startsWith('data:image/')) {
      missing_assets.push(key);
      return;
    }
    const image = new Image();
    image.src = uri;
    try { await image.decode(); } catch { missing_assets.push(key); }
  }));
  // Exercise the same buttons the learner uses, with audio paused after each action.
  const first = media[0], last = media.at(-1);
  const buttons = document.querySelectorAll('#segs button');
  const atLast = last && buttons[last.index];
  if (first) seek(first.index, false);
  if (atLast) atLast.click();
  const last_reached = !!last && P.i === last.index;
  document.getElementById('bRestart').click();
  const restart_works = !!first && P.i === first.index && P.t < 1;
  const restart_plays = P.playing;
  document.getElementById('bPlay').click();
  const pause_works = !P.playing;
  document.getElementById('bPlay').click();
  const play_works = restart_plays && P.playing;
  document.getElementById('bPlay').click();
  return {media, missing_assets: missing_assets.sort(), controls: {
    last_reached, restart_works, play_works, pause_works: pause_works && !P.playing,
  }, errors: SS_ERRORS.slice()};
}
"""


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def frame_times(scene: dict, measures: dict) -> list[float]:
    end = scene["scene_seconds"]
    final = max(0, end - .05)
    cues = measures.get("component_cues") or {}
    events = [*cues.get("components", []), *cues.get("basis", {}).values()]
    # Include the last valid frame. Opening and middle samples also cover scenes with no cues.
    candidates = [min(.25, final), scene["voice_seconds"] * .55, final]
    candidates += [at + .13 for at in events]
    if "resultant" in cues:
        candidates.append(cues["resultant"] + .18)
    return sorted({round(max(0, min(at, final)), 3) for at in candidates})


def frame_sheet(browser: LayoutChecker, html: str, rows: list[dict], target: Path) -> None:
    css = "<style>#cover,#bar,#caption{display:none!important}#frame{left:0;top:0;transform:none;border-radius:0}</style>"
    html = html.replace("</head>", css + "</head>", 1)
    frames = [(row["index"], at) for row in rows for at in row["sample_seconds"]]
    cell_width, cell_height = 352, 218
    columns = max((len(row["sample_seconds"]) for row in rows), default=1)
    result = Image.new("RGB", (columns * cell_width, len(rows) * cell_height), "white")
    labels = ImageDraw.Draw(result)
    addresses = iter((col, line, row["id"], at) for line, row in enumerate(rows)
                     for col, at in enumerate(row["sample_seconds"]))

    def store_frame(jpeg: bytes) -> None:
        col, line, name, at = next(addresses)
        left, top = col * cell_width, line * cell_height
        with Image.open(io.BytesIO(jpeg)) as frame:
            result.paste(frame.resize((cell_width, 198)), (left, top))
        labels.text((left + 5, top + 199), f"{name} at {at:.3f} s", fill="black")

    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "capture.html"
        path.write_text(html, encoding="utf-8")
        browser.film(path, frames, store_frame)
    result.save(target)


def inspect(run_dir: Path, number: int, html: str, measurements: list[dict], sheet: Path | None = None) -> dict:
    run = read_json(run_dir / "run.json")
    chapter = next(c for c in run["video"]["chapters"] if c["number"] == number)
    deck = Deck.model_validate_json((config.DECKS_DIR / run["deck_id"] / "deck.json").read_text(encoding="utf-8"))
    slides = [slide for slide in deck.slides if chapter["first"] <= slide.number <= chapter["last"]]
    knobs = run.get("knobs", {})
    source = [str(chapter.get("title") or ""), str(run.get("deck_name") or "")]
    source.extend(text for slide in slides for text in slide.source_texts(bool(knobs.get("include_notes"))))
    source.extend(label for slide in slides for figure in slide.figures for label in figure.labels)
    mode = knobs.get("video_animation")
    rows = []
    issues = []
    with LayoutChecker() as browser, TemporaryDirectory() as tmp:
        player_path = Path(tmp) / "chapter.html"
        player_path.write_text(html, encoding="utf-8")
        player = browser.probe_page(player_path, PLAYER_PROBE, None)
        count = len(player["media"])
        probe = browser.probe_page(player_path, PROBE_JS, [count])
        defined = set(probe["defined"])
        measured = {row["beat"]: row for row in measurements}
        for n, media in enumerate(player["media"], start=1):
            row = measured.get(n, {})
            primary, alternate = f"m{n}" in defined, f"f{n}" in defined
            renderer = row.get("render_mode")
            reason = row.get("render_reason")
            if not renderer and primary:
                renderer, reason = "custom", "Custom registration in the archived player."
            elif not renderer and row.get("safe_scene"):
                renderer, reason = "fallback", "Safe scene recorded in the archive."
            elif not renderer and mode in ("code", "illustrated") and alternate:
                renderer, reason = "procedural", f"Saved player used {mode} mode."
            if not renderer or not (primary or alternate):
                issues.append(f"Beat {n}: missing rendering decision or registered scene.")
            if not media["audio_present"] or not media["captions_valid"] or media["voice_seconds"] > media["scene_seconds"]:
                issues.append(f"Beat {n}: missing audio or invalid caption or scene clock.")
            rows.append({
                **media, "scene": row.get("scene"), "render_mode": renderer, "render_reason": reason,
                "component_cues": row.get("component_cues"), "sample_seconds": frame_times(media, row),
            })
        for frame in probe["frames"]:
            if not 0 <= frame["t"] < probe["ends"][frame["beat"]]:
                issues.append(f"Beat {frame['beat'] + 1}: sampled beyond the playback boundary.")
        if sheet and rows:
            frame_sheet(browser, html, rows, sheet)
    stage = video.stage_check(probe, len(rows), source, float(knobs.get("narration_strictness", .8)),
                              Theme(**run["theme"]), "", {i for i in range(1, len(rows)+1) if f"m{i}" in defined},
                              density=mode == "illustrated")
    if not all(player["controls"].values()):
        issues.append("One or more player controls did not reach the expected state.")
    if player["missing_assets"]:
        issues.append("Embedded illustrations could not be decoded.")
    runtime_errors = sorted(set(player["errors"]) | set(probe["errors"]))
    if runtime_errors:
        issues.append("The player logged a JavaScript error.")
    return {
        "status": "fail" if issues or stage["status"] == "fail" else stage["status"],
        "run": run.get("id"), "chapter": number, "renderers": {key: sum(r["render_mode"] == key for r in rows)
                       for key in ("procedural", "custom", "fallback")},
        "scenes": rows, "issues": issues, "stage": stage, "controls": player["controls"],
        "missing_assets": player["missing_assets"], "runtime_errors": runtime_errors,
        "scope": "Browser checks verify rendering, timing metadata, controls and sampled frames. "
                 "They do not measure a student's understanding or independently transcribe the audio.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="directory containing run.json")
    parser.add_argument("--chapter", type=int, default=1)
    parser.add_argument("--player", type=Path, help="override for a local regenerated version")
    parser.add_argument("--measure", type=Path, help="measurement JSON for the regenerated version")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sheet", action="store_true")
    opts = parser.parse_args()
    opts.out.mkdir(parents=True, exist_ok=True)
    folder = opts.run / "chapters" / f"ch{opts.chapter:02}"
    try:
        report = inspect(opts.run, opts.chapter, (opts.player or folder / "video.html").read_text(encoding="utf-8"),
                         read_json(opts.measure or folder / "measure.json"),
                         opts.out / "scene-frames.png" if opts.sheet else None)
    except Exception as error:
        report = {"status": "fail", "scenes": [], "error_type": type(error).__name__,
                  "issues": [str(error).splitlines()[0][:300] or type(error).__name__]}
    (opts.out / "qa.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{report['status']}: {len(report['scenes'])} scenes. Report at {opts.out / 'qa.json'}")
    raise SystemExit(1 if report["status"] == "fail" else 0)


if __name__ == "__main__":
    main()
