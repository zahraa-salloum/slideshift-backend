"""The canonical educational scene model (VIDEO_QUALITY_PLAN phase 2).

One authoritative record per scene. Today a chapter's truth is spread over five files (script.json, measure.json,
animation.json, education_plan.json and the JSON embedded in video.html); this module gathers it into one model,
derives the script and the subtitles back from it, and keeps every version so a change can be undone exactly.

    model = scene_model.from_chapter(run_id, 1)            # build from a saved chapter
    scene_model.subtitles(model) == saved video.srt          # derived, byte for byte (the phase 2 gate)
    store = scene_model.Store(chapter_folder)                 # versions: save, history, restore

Statuses are kept apart, as the brief asks: source fidelity, external evidence, mathematical check and user
approval are separate fields of each claim. Nothing here calls a model.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from . import config

VERSION = 1
Status = Literal["unchecked", "pass", "warn", "fail", "corrected", "printed_only", "withheld", "not_applicable"]


class ClaimRecord(BaseModel):
    id: str
    statement: str
    kind: str = "fact"
    source_pages: list[int] = Field(default_factory=list)
    source_entries: list[str] = Field(default_factory=list)
    source_fidelity: Status = "unchecked"        # does the source say this (or is it a stated correction of it)
    external_evidence: Status = "not_applicable"  # phase 4: retrieved references
    math_check: Status = "not_applicable"         # recomputed by code
    user_approval: Literal["pending", "approved", "rejected", "not_needed"] = "not_needed"
    calculation: dict | None = None
    correction: dict | None = None
    references: list[dict] = Field(default_factory=list)


class Segment(BaseModel):
    """One spoken piece of a scene: the words, their timing within the scene, and the subtitle lines."""
    id: str
    text: str                       # the approved narration (book wording kept)
    spoken: str = ""                # what the voice says (pronunciation rewrite), when different
    explain: str = ""               # the AI's own explanation, labelled as such
    start: float = 0.0
    end: float = 0.0
    marks: dict[str, float] = Field(default_factory=dict)       # mark letter -> seconds into the scene
    mark_actions: dict[str, dict] = Field(default_factory=dict)  # mark letter -> what the screen does
    cues: list[dict] = Field(default_factory=list)               # subtitle lines {at, end, text, ai}


class VisualRecord(BaseModel):
    kind: str = ""                  # storyboard anatomy, section picture, drawn diagram, safe scene ...
    source: str = ""                # book figure, drawn diagram, AI image, icon, book lines and figures, none
    purpose: str = ""
    entities: list[dict] = Field(default_factory=list)       # phase 5 fills these from the composition
    relations: list[dict] = Field(default_factory=list)
    figures: list[str] = Field(default_factory=list)
    schematic: bool = True          # schematic, unless a quantitative simulation was verified
    code: str = ""                  # the animation code played today
    code_kind: Literal["model", "fallback", "none"] = "none"


class SceneVerification(BaseModel):
    critic_first: int | None = None
    critic_final: int | None = None
    flags: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    lifecycle: dict = Field(default_factory=dict)


class Revision(BaseModel):
    version: int
    at: str
    component: str
    scene: str = ""
    author: str = "system"
    reason: str = ""
    sha: str


class Scene(BaseModel):
    scene_id: str
    number: int
    document_id: str
    section: int
    source_pages: list[int] = Field(default_factory=list)
    title: str = ""
    objective: str = ""
    transition: str = "cut"
    concepts: list[str] = Field(default_factory=list)
    claims: list[ClaimRecord] = Field(default_factory=list)
    equations: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    narration: list[Segment] = Field(default_factory=list)
    visual: VisualRecord = Field(default_factory=VisualRecord)
    events: list[dict] = Field(default_factory=list)         # {id, at, action, target, segment}
    labels: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    duration: float = 0.0           # seconds on screen (voice plus hold)
    audio: dict = Field(default_factory=dict)                # {seconds, voice, sha, where}
    verification: SceneVerification = Field(default_factory=SceneVerification)
    approval: Literal["pending", "approved", "locked", "rejected"] = "pending"


class ChapterModel(BaseModel):
    version: int = VERSION
    run_id: str
    document_id: str
    document_name: str = ""
    chapter: int
    title: str = ""
    pages: list[int] = Field(default_factory=list)
    voice: str = ""
    scenes: list[Scene]
    withheld_claims: list[ClaimRecord] = Field(default_factory=list)
    corrections: list[dict] = Field(default_factory=list)
    status: str = ""
    note: str = ""
    offsets: list[float] | None = None      # frame aligned scene starts when an MP4 was made


# ------------------------------------------------------------------------------------------------------- building
def _json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def _page_json(page: str, marker: str):
    if marker not in page:
        return None
    start = page.index(marker) + len(marker)
    return json.JSONDecoder().raw_decode(page[start:])[0]


def _pages(entries: list[str]) -> list[int]:
    return sorted({int(m.group(1)) for e in entries if (m := re.match(r"p(\d+)", e))})


def _claim(cid: str, claim: dict, fidelity: Status) -> ClaimRecord:
    math = ("corrected" if claim.get("correction") else "printed_only" if claim.get("printed_only")
            else "pass" if claim.get("calculation") else "not_applicable")
    return ClaimRecord(id=cid, statement=claim.get("statement", ""), kind=claim.get("kind", "fact"),
                       source_entries=claim.get("sources") or [], source_pages=_pages(claim.get("sources") or []),
                       source_fidelity="corrected" if claim.get("correction") else fidelity, math_check=math,
                       user_approval="pending" if claim.get("correction") else "not_needed",
                       calculation=claim.get("calculation"), correction=claim.get("correction"),
                       external_evidence=(claim.get("evidence") or {}).get("status") or "not_applicable",
                       references=(claim.get("evidence") or {}).get("references") or [])


def from_chapter(run_id: str, number: int, runs_dir: Path | None = None) -> ChapterModel:
    run_dir = (runs_dir or config.RUNS_DIR) / run_id
    run = _json(run_dir / "run.json", {})
    record = next(c for c in (run.get("video") or {}).get("chapters") or [] if int(c["number"]) == number)
    folder = run_dir / "chapters" / f"ch{number:02d}"
    script = _json(folder / "script.json", [])
    measure = _json(folder / "measure.json", [])
    animation = _json(folder / "animation.json", {})
    plan = _json(folder / "education_plan.json", {})
    page = (folder / "video.html").read_text(encoding="utf-8") if (folder / "video.html").exists() else ""
    timings = _page_json(page, "window.TIMINGS = ") or {}
    player = (_page_json(page, "const SS_DATA = ") or {}).get("beats") or []
    exact = _json(folder / "timing.json", {})         # written since 1 December 2026; older chapters are rounded
    approved = plan.get("approved") or {}
    findings = {f.get("claim"): f.get("detail", "") for f in plan.get("findings") or [] if f.get("claim")}
    scenes = []
    for i, beat in enumerate(script):
        n = i + 1
        m = measure[i] if i < len(measure) else {}
        t = timings.get(f"b{n}") or {}
        info = beat.get("scene") or {}
        claims = [_claim(cid, approved[cid], "pass") for cid in info.get("claim_ids") or [] if cid in approved]
        code_kind = "model" if str(n) in (animation.get("codes") or {}) else "fallback" if str(n) in (animation.get("fallbacks") or {}) else "none"
        audio_src = t.get("src") or ""
        ai_mark = "AI added · "
        cues = [{"at": c[0], "text": c[1][len(ai_mark):] if c[1].startswith(ai_mark) else c[1], "end": c[2],
                 **({"ai": True} if c[1].startswith(ai_mark) else {})} for c in t.get("cues") or []]
        # On screen: the voice and a hold, or the reading time a maths scene asked for (video_render.HOLD, minDur).
        extra = (player[i].get("extra") or {}) if i < len(player) else {}
        from .video_render import HOLD
        on_screen = round(float(extra["minDur"]) if extra.get("minDur") else float(t.get("dur") or 0) + HOLD, 3)
        if i < len(exact.get("length") or []):
            on_screen = exact["length"][i]
        segment = Segment(id=f"{n}.1", text=beat.get("say", ""), spoken=beat.get("spoken", "") if beat.get("spoken") != beat.get("say") else "",
                          explain=beat.get("explain", ""), start=0.0, end=float(beat.get("duration") or t.get("dur") or 0),
                          marks=t.get("marks") or {}, mark_actions=beat.get("marks") or {}, cues=cues)
        events = [{"id": f"{n}.e{k}", "at": at, "action": beat.get("marks", {}).get(letter, {}), "target": letter,
                   "segment": segment.id} for k, (letter, at) in enumerate(sorted((t.get("marks") or {}).items(), key=lambda x: x[1]), 1)]
        equations = [c.calculation["expression"] + " = " + c.calculation["result"] for c in claims if c.calculation]
        warnings = [f"{w.get('check')}:{w.get('kind')}" for w in (m.get("warnings") or []) + (m.get("failures") or [])]
        flags = [f for f, on in (("low_score_replaced", m.get("low_score_replaced")), ("safe_scene", m.get("safe_scene")),
                                 ("replanned", m.get("replanned"))) if on]
        scenes.append(Scene(
            scene_id=f"{run_id}.c{number}.s{n}", number=n, document_id=run.get("deck_id", ""), section=int(beat.get("section") or 0),
            source_pages=sorted({p for c in claims for p in c.source_pages}) or list(m.get("slides") or []),
            title=info.get("title", ""), objective=info.get("objective", ""), transition=info.get("transition", "cut"),
            claims=claims, equations=equations, narration=[segment],
            visual=VisualRecord(kind=m.get("scene", ""), source=m.get("visual") or "none", purpose=info.get("visual_purpose", ""),
                                code=(animation.get("codes") or {}).get(str(n)) or (animation.get("fallbacks") or {}).get(str(n), ""),
                                code_kind=code_kind),
            events=events, duration=on_screen,
            audio={"seconds": float(beat.get("duration") or 0), "voice": run.get("knobs", {}).get("video_voice", ""),
                   "sha": hashlib.sha1(audio_src.encode()).hexdigest()[:16] if audio_src else "", "where": f"video.html#TIMINGS.b{n}"},
            verification=SceneVerification(critic_first=m.get("quality_first"), critic_final=m.get("quality"), flags=flags, warnings=warnings),
        ))
    withheld = [ClaimRecord(id=b["id"], statement="", source_fidelity="withheld",
                            references=[{"reason": findings.get(b["id"], "")}]) for b in plan.get("blocked") or []]
    return ChapterModel(run_id=run_id, document_id=run.get("deck_id", ""), document_name=run.get("deck_name", ""),
                        chapter=number, title=record.get("title", ""),
                        pages=list(range(int(record.get("first") or 0), int(record.get("last") or 0) + 1)),
                        voice=run.get("knobs", {}).get("video_voice", ""), scenes=scenes, withheld_claims=withheld,
                        corrections=plan.get("corrections") or [], status=record.get("state", ""), note=record.get("note", ""),
                        offsets=exact.get("offsets"))


# ------------------------------------------------------------------------------------------------------- deriving
def _clock(seconds: float) -> str:
    from .video import _clock as clock
    return clock(seconds)


def subtitles(model: ChapterModel) -> str:
    """The chapter's .srt, derived from the model: each scene's cues offset by the scenes before it."""
    blocks, offset, number = [], 0.0, 1
    for index, scene in enumerate(model.scenes):
        if model.offsets is not None:
            offset = model.offsets[index]
        for segment in scene.narration:
            for line in segment.cues:
                text = ("[AI added] " if line.get("ai") else "") + line["text"]
                blocks.append(f"{number}\n{_clock(offset + line['at'])} --> {_clock(offset + line['end'])}\n{text}\n")
                number += 1
        offset += scene.duration
    return "\n".join(blocks)


def script(model: ChapterModel) -> list[dict]:
    """The beats the renderer reads, derived from the model (the fields the model owns)."""
    out = []
    for scene in model.scenes:
        seg = scene.narration[0]
        out.append({"section": scene.section, "say": seg.text, "explain": seg.explain, "marks": seg.mark_actions,
                    "scene": {"title": scene.title, "objective": scene.objective,
                              "claim_ids": [c.id for c in scene.claims], "visual_purpose": scene.visual.purpose,
                              "transition": scene.transition}})
    return out


def dumps(model: ChapterModel) -> str:
    return json.dumps(model.model_dump(), ensure_ascii=False, indent=1, sort_keys=True)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------------------------------------------- versions
class Store:
    """Versions of one chapter's model in <chapter>/scenes/: model.json (current), history/NNNN.json (every saved
    version, byte for byte) and log.json (what changed, which component, who, why)."""

    def __init__(self, folder: Path):
        self.root = Path(folder) / "scenes"
        self.history = self.root / "history"
        self.log_path = self.root / "log.json"

    def log(self) -> list[Revision]:
        return [Revision(**r) for r in _json(self.log_path, [])]

    def current(self) -> ChapterModel | None:
        path = self.root / "model.json"
        return ChapterModel.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else None

    def save(self, model: ChapterModel, component: str, reason: str = "", scene: str = "", author: str = "system") -> Revision:
        self.history.mkdir(parents=True, exist_ok=True)
        text = dumps(model)
        log = self.log()
        if log and log[-1].sha == sha(text):
            return log[-1]                      # nothing changed: no new version
        version = (log[-1].version + 1) if log else 1
        (self.history / f"{version:04d}.json").write_text(text, encoding="utf-8")
        (self.root / "model.json").write_text(text, encoding="utf-8")
        rev = Revision(version=version, at=datetime.now(timezone.utc).isoformat(timespec="seconds"), component=component,
                       scene=scene, author=author, reason=reason, sha=sha(text))
        self.log_path.write_text(json.dumps([r.model_dump() for r in log + [rev]], ensure_ascii=False, indent=1), encoding="utf-8")
        return rev

    def restore(self, version: int, author: str = "system", reason: str = "") -> Revision:
        """Make an earlier version current again. Its bytes are written unchanged, and the restore is a new version."""
        text = (self.history / f"{version:04d}.json").read_text(encoding="utf-8")
        model = ChapterModel.model_validate_json(text)
        return self.save(model, "restore", reason or f"restored version {version}", author=author)

    def restore_component(self, version: int, scene_number: int, component: str, author: str = "system") -> Revision:
        """Bring back one component of one scene (narration, visual, claims, events, audio) from an earlier version."""
        old = ChapterModel.model_validate_json((self.history / f"{version:04d}.json").read_text(encoding="utf-8"))
        now = self.current()
        if now is None:
            raise ValueError("No current version to restore into.")
        target = next(s for s in now.scenes if s.number == scene_number)
        source = next(s for s in old.scenes if s.number == scene_number)
        setattr(target, component, getattr(source, component))
        return self.save(now, component, f"restored {component} of scene {scene_number} from version {version}",
                         scene=target.scene_id, author=author)


def build_and_store(run_id: str, number: int) -> Revision:
    """Build the model of a finished chapter and save it as its first (or next) version."""
    model = from_chapter(run_id, number)
    folder = config.RUNS_DIR / run_id / "chapters" / f"ch{number:02d}"
    rev = Store(folder).save(model, "built", "built from the chapter's files")
    from . import verification_contract as vc          # phase 3: the same verification record the slides keep
    record = vc.chapter_record(model)
    record["label"] = vc.verified_label(record)
    (folder / "scenes" / "verification.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    return rev
