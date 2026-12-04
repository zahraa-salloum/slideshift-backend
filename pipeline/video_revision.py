"""Render a checked revision of one beat using an existing illustrated chapter."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from . import config, lesson, pipeline, readable, replies, semantic_scenes, tts, video, video_plan, video_render, video_scene_edit
from .checks import LayoutChecker
from .checks.animation import PROBE_JS
from .checks.math_narration import check as check_math
from .llm import LLMError, call_llm
from .schemas import Theme


class RevisionError(ValueError):
    """A revision failed a user-facing check."""


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def context(run: dict, chapter: dict) -> tuple[dict, list, dict[str, dict]]:
    plan = next((r.get("spec") for r in run.get("results", [])
                 if r["slide"] == chapter["number"] and r.get("spec")), None)
    if not plan:
        raise RevisionError("The source lesson plan is unavailable for editing.")
    deck = pipeline.load_deck(run["deck_id"])
    slides = [s for s in deck.slides if chapter["first"] <= s.number <= chapter["last"]]
    entries, _ = video_plan.source_entries(slides, bool(run["knobs"].get("include_notes")))
    return plan, slides, entries


def _sentences(text: str) -> set[str]:
    text = " ".join(text.split())
    return {part.strip().rstrip(".!?") for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()}


def match_narration(text: str, approved: dict, candidates: list[str]) -> list[str]:
    """Every narrated sentence must match a checked claim in the scene."""
    wanted = _sentences(text)
    if not wanted:
        raise RevisionError("Enter a complete narrated sentence.")
    used = []
    for claim_id in candidates:
        if claim_id in approved and (wanted & _sentences(approved[claim_id]["statement"])):
            used.append(claim_id)
    if wanted != set().union(*(_sentences(approved[key]["statement"]) for key in used)):
        raise RevisionError("Use sentences from the checked claims listed for this scene.")
    if issue := check_math(text, [], explain=True):
        raise RevisionError(issue[1])
    return used


def _json_span(page: str, marker: str):
    start = page.index(marker) + len(marker)
    value, consumed = json.JSONDecoder().raw_decode(page[start:])
    return value, start, start + consumed


def _put_json(page: str, marker: str, value) -> str:
    _, start, end = _json_span(page, marker)
    return page[:start] + video_render.js_json(value) + page[end:]


def _replace_beat(page: str, beat: int, code: str) -> str:
    opening = f"<script>SS_BEAT['f{beat}'] = (m, D) => {{\n"
    start = page.index(opening) + len(opening)
    end = page.index("\n};</script>", start)
    page = page[:start] + code + page[end:]
    model = f"<script>SS_BEAT['m{beat}'] = (m, D) => {{\n"
    if model in page:
        start = page.index(model)
        end = page.index("\n};</script>", start) + len("\n};</script>")
        page = page[:start] + page[end:]
    return page


def preview_scene(page: str, beat: int) -> str:
    """Open the paper player directly on the selected beat, paused."""
    script = ("<script>(()=>{const i=BEATS.findIndex(b=>b.id==='b"
              + str(int(beat)) + "');if(i<0)return;"
              "document.getElementById('cover').hidden=true;seek(i,false);"
              "P.t=P.end*.75;evalTo(P.t);"
              "if(P.audio)P.audio.currentTime=Math.max(0,P.t-(BEATS[i].pre||0));})();</script>")
    return page.replace("</body>", script + "</body>", 1)


def _suggest(run: dict, approved: dict, prompt: str):
    provider = config.get_provider(run["provider"])
    if provider["id"] not in config.VIDEO_STRUCTURED_PROVIDERS:
        raise RevisionError("Prompt revisions need a chapter generated with a supported live model.")
    result = call_llm(
        provider, run["model"],
        "Select and order the given checked claim sentences to address the request. Copy sentences exactly. "
        "Use no extra statements, markdown, code or JSON.",
        json.dumps({"request": prompt, "checked sentences": [c["statement"] for c in approved.values()]},
                   ensure_ascii=False),
        [], run["knobs"], {"mode": "video_revision"},
    )
    return result.text.strip(), result.input_tokens, result.output_tokens


def edit_options(run: dict, chapter: dict, folder: Path) -> list[dict]:
    if not chapter.get("has_player"):
        return []
    try:
        spec, _, sources = context(run, chapter)
        player = (folder / "video.html").read_text(encoding="utf-8")
        assets, _, _ = _json_span(player, "const SS_FIGURES = ")
        content_path = folder / "education_plan.json"
        approved = read(content_path)["approved"] if content_path.is_file() else {}
    except (OSError, ValueError):
        return []
    return [video_scene_edit.options(spec, beat, sources, assets, approved) for beat in chapter.get("beats", [])]


def _suggest_visual(run: dict, scene: dict, evidence: list[dict], options: dict, instruction: str):
    provider = config.get_provider(run["provider"])
    if provider["id"] not in config.VIDEO_STRUCTURED_PROVIDERS:
        raise RevisionError("Visual suggestions need a chapter generated with a supported live model.")
    result = call_llm(
        provider, run["model"],
        "Propose a visual edit for this existing educational scene. Use only the figure IDs and equations "
        "listed in available assets. Pick a fade, slide or zoom reveal, a supported size and placement. "
        "If available_assets.scattering is true, animation scattering draws an actual particle trajectory simulation; "
        "leave figure and equation empty for scattering. Use the listed figure for any other animation, "
        "and a reveal fraction from 0 to 0.65. Keep claims and narration intact. Reply with a JSON object "
        "matching the supplied schema. Never send JavaScript, HTML, CSS or instructions to the renderer.",
        json.dumps({"scene": scene, "source_evidence": evidence, "available_assets": options,
                    "instruction": instruction}, ensure_ascii=False),
        [], {**run["knobs"], "max_tokens": min(run["knobs"]["max_tokens"], 800), "effort": "low",
             "video_response_schema": video_plan.response_schema(video_scene_edit.VisualEdit),
             "video_schema_name": "video_scene_edit"}, {"mode": "video_scene_edit"},
    )
    try:
        raw, _ = replies.read_object(result.text)
        return video_scene_edit.VisualEdit.model_validate(raw), (result.input_tokens, result.output_tokens)
    except ValueError as error:
        raise RevisionError("The model did not return an edit supported by the renderer.") from error


def build(run: dict, chapter: dict, source_folder: Path, output: Path,
          beat: int, action: str, text: str, rejected: set[str], visual: video_scene_edit.VisualEdit | None = None,
          restored: dict | None = None) -> tuple[dict, tuple[int, int]]:
    """Compile one new beat and recompute the chapter clock without redoing neighboring assets."""
    spec, slides, source_entries = context(run, chapter)
    old = chapter["beats"][beat - 1]
    content = read(source_folder / "education_plan.json")
    claims = list((old.get("scene") or {}).get("claim_ids") or [])
    if restored and restored["id"] not in claims:
        claims.append(restored["id"])
        content["approved"][restored["id"]] = restored
        content["blocked"] = [c for c in content["blocked"] if c["id"] != restored["id"]]
    approved = {key: content["approved"][key] for key in claims
                if key in content["approved"] and key not in rejected}
    if not approved:
        raise RevisionError("This scene needs a checked source claim before it can be revised.")
    page = (source_folder / "video.html").read_text(encoding="utf-8")
    timing, _, _ = _json_span(page, "window.TIMINGS = ")
    player, _, _ = _json_span(page, "const SS_DATA = ")
    pictures, _, _ = _json_span(page, "const SS_FIGURES = ")
    appearance = Theme.model_validate(run["theme"])
    source = lesson.source_texts(slides, bool(run["knobs"].get("include_notes")))
    changed = dict(old)
    tokens_used = (0, 0)
    semantic_file = source_folder / "semantic-scenes.json"
    semantic = read(semantic_file) if semantic_file.is_file() else {}
    semantic_plan = next((row for row in semantic.get("scenes", []) if row["beat"] == beat and row["rendered"]), None)
    visual_only = action in {"source_visual", "visual", "visual_prompt"}
    if visual_only:
        if rejected.intersection(claims):
            raise RevisionError("Revise the narration to remove the rejected claim first.")
        if semantic_plan and any(row["beat"] != beat and row["rendered"] for row in semantic.get("scenes", [])):
            raise RevisionError("This animation shares state with other scenes. Revise its narration to keep the model.")
    else:
        if any(q["after"] == beat - 1 for q in player.get("questions", [])):
            raise RevisionError("This scene has a linked quiz. Edit the source visual or retain this narration.")
        try:
            if action == "restore_claim":
                text = " ".join(c["statement"].rstrip(".") + "." for c in approved.values())
            if action == "prompt":
                text, *used = _suggest(run, approved, text)
                tokens_used = tuple(used)
            if len(text) > 1200:
                raise RevisionError("Keep a scene revision within 1,200 characters.")
            text = " ".join(text.split())
            checked = match_narration(text, approved, list(approved))
            if not rejected.intersection(claims) and set(claims) != set(checked):
                raise RevisionError("Keep each checked claim for this scene, or reject the claim you want to remove.")
            said = readable.for_voice(text)
            speech = tts.speak(said, chapter["voice"])
        except (tts.VoiceError, LLMError) as error:
            raise RevisionError("The narrator or model could not finish this revision. The active scene is still available.") from error
        changed.update(say=text, spoken=said, explain="", marks={}, scene={**old["scene"], "claim_ids": checked})
        old_voice = timing[f"b{beat}"]["dur"]
        timing[f"b{beat}"] = {
            "dur": round(speech.duration, 3),
            "src": video_render._uri(speech.audio, "audio/wav" if speech.extension == "wav" else "audio/mpeg"),
            "marks": {},
            "cues": [[cue["at"], cue["text"], cue["end"]] for cue in video.captions(speech.words, said, speech.duration)],
        }
        previous_timing = timing[f"b{beat}"]
        if not math.isfinite(previous_timing["dur"]) or previous_timing["dur"] <= 0:
            raise RevisionError("The new narration did not produce a usable audio clip.")
        data = player["beats"][beat - 1]
        if "minDur" in data.get("extra", {}):
            hold = max(video_render.HOLD, float(data["extra"]["minDur"]) - old_voice)
            data["extra"]["minDur"] = round(speech.duration + hold, 3)

    data = player["beats"][beat - 1]
    title = data["title"]
    if action in {"visual", "visual_prompt"}:
        options = video_scene_edit.options(spec, old, source_entries, pictures, approved)
        if action == "visual_prompt":
            evidence = [{"claim": claim["statement"], "excerpts": [
                source_entries[ref]["text"][:1000] for ref in claim["sources"] if ref in source_entries
            ]} for claim in approved.values()]
            try:
                visual, tokens_used = _suggest_visual(run, old.get("scene") or {}, evidence, options, text)
            except LLMError as error:
                raise RevisionError("Gemini could not finish this visual suggestion.") from error
        if visual is None:
            raise RevisionError("Choose a visual for this scene.")
        if visual.animation == "scattering":
            if not options["scattering"]:
                raise RevisionError("This scene's checked source does not describe alpha particle scattering.")
            if visual.figure or visual.equation:
                raise RevisionError("Use the particle animation on its own.")
        elif visual.figure not in {f["id"] for f in options["figures"]}:
            raise RevisionError("Choose an embedded illustration from this section's source pages.")
        if visual.equation and visual.equation not in options["equations"]:
            raise RevisionError("Choose an equation from the selected scene's source.")
        if visual.title:
            title = data["title"] = visual.title
            if old.get("scene"):
                changed["scene"] = {**old["scene"], "title": title}
        extra = data.setdefault("extra", {})
        previous_hold = (old.get("visual_edit") or {}).get("hold", 0)
        original_min = float(extra.get("minDur", old.get("duration") or 0)) - previous_hold
        extra["minDur"] = round(max(original_min, timing[f"b{beat}"]["dur"]) + visual.hold, 3)
        changed["visual_edit"] = visual.model_dump()
        code = video_scene_edit.render(visual, title)
        if semantic_plan:
            semantic_plan["rendered"] = False
    elif semantic_plan and not visual_only:
        clip = {"words": speech.words, "voice": speech.duration, "estimated_timing": speech.estimated_timing}
        prior = next((row for row in semantic["scenes"] if row["beat"] == beat - 1), None)
        revised = semantic_scenes.plan(semantic["source_system"], changed, clip, content, prior)
        if not revised or revised["timing"] == "estimated staging":
            raise RevisionError("Keep the spoken cues that drive the checked animation.")
        fields = ("system", "step", "from", "until", "initial", "final")
        if any(semantic_plan.get(key) != revised.get(key) for key in fields):
            raise RevisionError("This edit changes the state used by neighboring scenes.")
        updated = lambda row: [{k: v for k, v in event.items() if k != "at"} for event in row.get("events", [])]
        if updated(semantic_plan) != updated(revised):
            raise RevisionError("Keep the verified order of animation events in this scene.")
        semantic_plan.update(revised)
        code = semantic_scenes.render(title, revised)
    elif not visual_only and old.get("visual_edit") and not rejected.intersection(claims):
        code = video_scene_edit.render(video_scene_edit.VisualEdit.model_validate(old["visual_edit"]), title)
    else:
        changed.pop("visual_edit", None)
        # A static preview can use checked text and figures explicitly cited by its surviving claims.
        chosen = claims if action == "source_visual" else checked
        evidence = [approved[key] for key in chosen if key in approved]
        items = [claim["statement"] for claim in evidence]
        if restored:
            # A previously withheld statement may have been phrased differently from the source.
            # Only the selected, newly checked statement is added to the visual check's trusted text.
            source.append(restored["statement"])
            if restored["kind"] == "relationship":
                if notation := video_plan._relationship(restored["statement"]):
                    items.insert(0, notation)
                    source.append(notation)
        checked_section = {"heading": title, "items": items}
        figure_ids = list(dict.fromkeys(ref for claim in evidence for ref in claim["sources"] if ref in pictures))
        code = video_render.safe_code(checked_section, title, figure_ids[:2] if action == "source_visual" else [])
        if semantic_plan:
            semantic_plan["rendered"] = False

    if (changed.get("visual_edit") or {}).get("animation") == "scattering":
        source.append(video_scene_edit.SCATTERING_NOTE)
    page = _put_json(page, "window.TIMINGS = ", timing)
    page = _put_json(page, "const SS_DATA = ", player)
    page = _replace_beat(page, beat, code)
    with LayoutChecker() as browser:
        if not browser.available:
            raise RevisionError("The browser is unavailable to check the revision.")
        probe = browser.probe_page(page, PROBE_JS, [len(chapter["beats"])])
    if not probe or len(probe.get("ends", [])) != len(chapter["beats"]):
        raise RevisionError("The revised chapter could not be checked in the browser.")
    findings = video.stage_check(probe, len(chapter["beats"]), source, run["knobs"].get("narration_strictness", .8),
                                 appearance, "", density=True)
    if beat in findings.get("beats", []):
        problem = next((f["detail"] for f in findings["findings"]
                        if f.get("beat") == beat and f["kind"] != "empty_stage"),
                       "The revised scene did not pass its browser checks.")
        raise RevisionError(problem)
    lengths = probe["ends"]
    if any(i != beat and old_beat.get("duration") is not None and abs(duration - old_beat["duration"]) > .02
           for i, (duration, old_beat) in enumerate(zip(lengths, chapter["beats"]), 1)):
        raise RevisionError("This revision also changes a neighboring scene's timing.")
    media = [{"length": end, "cues": [{"at": at, "text": line.removeprefix("AI added · "), "end": stop,
                                       "ai": line.startswith("AI added · ")}
                                      for at, line, stop in timing[f"b{i}"]["cues"]]}
             for i, end in enumerate(lengths, 1)]
    changed["duration"] = lengths[beat - 1]
    script = list(chapter["beats"])
    script[beat - 1] = changed
    revised_chapter = {**chapter, "beats": script, "seconds": round(sum(lengths), 1), "has_mp4": False,
                       "checks": [c for c in chapter.get("checks", []) if c["name"] != "stage"] + [findings]}
    if not visual_only:
        revised_chapter["ai_texts"] = [row for row in chapter.get("ai_texts", []) if row.get("beat") != beat]
    output.mkdir()
    (output / "video.html").write_text(page, encoding="utf-8")
    (output / "video.srt").write_text(video.srt(media), encoding="utf-8")
    (output / "education_plan.json").write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    if semantic:
        (output / "semantic-scenes.json").write_text(json.dumps(semantic, ensure_ascii=False), encoding="utf-8")
    return revised_chapter, tokens_used
