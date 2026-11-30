"""Persistence for one chapter's immutable studio revisions and review decisions."""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from app.core.errors import AppError, ConflictError, NotFoundError
from pipeline import pipeline, replies, video_plan, video_revision

ORIGINAL = "original"


class Studio:
    def __init__(self, folder: Path, chapter: dict) -> None:
        self.folder = folder
        self.chapter = chapter
        self.store = folder / "studio.sqlite"

    @contextmanager
    def db(self, *, write: bool = False):
        with closing(sqlite3.connect(self.store, timeout=15)) as db, db:
            db.row_factory = sqlite3.Row
            db.executescript("""
                CREATE TABLE IF NOT EXISTS current (id TEXT NOT NULL);
                INSERT INTO current SELECT 'original' WHERE NOT EXISTS (SELECT 1 FROM current);
                CREATE TABLE IF NOT EXISTS version (
                    id TEXT PRIMARY KEY, parent TEXT NOT NULL, beat INTEGER NOT NULL,
                    action TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    status TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS text_review (
                    version TEXT NOT NULL, id TEXT NOT NULL, approved INTEGER NOT NULL,
                    PRIMARY KEY(version, id)
                );
                CREATE TABLE IF NOT EXISTS scene_lock (beat INTEGER PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS decision (claim TEXT PRIMARY KEY, status TEXT NOT NULL);
            """)
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def active(db) -> str:
        return db.execute("SELECT id FROM current").fetchone()["id"]

    def get(self, db, version: str) -> tuple[Path, dict]:
        if version == ORIGINAL:
            return self.folder, self.chapter
        row = db.execute("SELECT payload FROM version WHERE id=?", (version,)).fetchone()
        if row is None:
            raise NotFoundError("Scene revision not found.", code="video_revision_not_found")
        chapter = json.loads(row["payload"])
        approvals = {r["id"]: bool(r["approved"]) for r in db.execute(
            "SELECT id,approved FROM text_review WHERE version=?", (version,))}
        for text in chapter.get("ai_texts", []):
            text["approved"] = approvals.get(text["id"], text.get("approved", False))
        return self.folder / "revisions" / version, chapter

    def current(self) -> tuple[str, Path, dict]:
        if not self.store.is_file():
            return ORIGINAL, self.folder, self.chapter
        with self.db() as db:
            current = self.active(db)
            return current, *self.get(db, current)

    def evidence(self, run: dict, chapter: dict) -> list[dict]:
        path = self.folder / "education_plan.json"
        if not path.is_file():
            return []
        plan = video_revision.read(path)
        try:
            _, _, entries = video_revision.context(run, self.chapter)
        except (video_revision.RevisionError, FileNotFoundError):
            entries = {}
        attempted = {}
        verdicts = {}
        for attempt in self.chapter.get("attempts", []):
            if attempt.get("kind") not in {"video_understanding", "video_verify"}:
                continue
            try:
                raw, _ = replies.read_object(attempt.get("raw", ""))
                if attempt["kind"] == "video_understanding":
                    for topic in video_plan.Understanding.model_validate(raw).topics:
                        for claim in topic.claims:
                            attempted[claim.id] = claim.model_dump()
                elif attempt["kind"] == "video_verify":
                    for claim in video_plan.Verification.model_validate(raw).claims:
                        verdicts[claim.id] = claim.verdict
            except (ValueError, TypeError):
                continue
        blocked = {c["id"] for c in plan["blocked"]}
        approved = plan["approved"]
        used = {}
        for n, beat in enumerate(chapter.get("beats", []), 1):
            for key in (beat.get("scene") or {}).get("claim_ids", []):
                used.setdefault(key, []).append(n)
        findings = {f.get("claim"): f["detail"] for f in plan["findings"] if f.get("claim")}
        return [
            {"id": key, "statement": row.get("statement", ""), "beats": used.get(key, []),
             "evidence": "SOURCE_SUPPORTED" if key in approved else
             "CONTRADICTED" if verdicts.get(key) == "source_conflict" else "UNVERIFIED",
             "reason": findings.get(key, ""),
             "sources": [{"ref": ref, "page": entries[ref]["page"], "text": entries[ref]["text"][:1400]}
                         for ref in row.get("sources", []) if ref in entries]}
            for key, row in [(key, approved[key]) for key in approved]
            + [(key, attempted.get(key, {})) for key in sorted(blocked)]
        ]

    def view(self, run: dict) -> dict:
        with self.db() as db:
            current = self.active(db)
            _, chapter = self.get(db, current)
            history = [dict(row) for row in db.execute(
                "SELECT id, parent, beat, action, created, status FROM version ORDER BY rowid DESC")]
            decisions = {r["claim"]: r["status"] for r in db.execute("SELECT claim, status FROM decision")}
            locked = [r["beat"] for r in db.execute("SELECT beat FROM scene_lock ORDER BY beat")]
        claims = self.evidence(run, chapter)
        for claim in claims:
            claim["review"] = decisions.get(claim["id"], "PENDING")
        return {"active": current, "history": history, "claims": claims,
                "can_revise": bool(chapter.get("has_player") and claims),
                "can_prompt": run.get("provider") == "gemini", "locked": locked,
                "exports": self.policies(chapter, claims)}

    @staticmethod
    def policies(chapter: dict, claims: list[dict]) -> dict:
        active = [c for c in claims if c["beats"]]
        checks = {c["name"]: c["status"] for c in chapter.get("checks", [])}
        essential = {"narration_source", "education_scenes", "stage"}
        checked = all(checks.get(name) in {"pass", "warn"} for name in essential)
        failed = any(status == "fail" for status in checks.values()) or not checked
        rejected = any(c["review"] == "REJECTED" or c["evidence"] == "CONTRADICTED" for c in active)
        scene_claims = [(b.get("scene") or {}).get("claim_ids") for b in chapter.get("beats", [])]
        complete = all(scene_claims) and {key for keys in scene_claims for key in keys} == {c["id"] for c in active}
        ai = chapter.get("ai_texts", [])
        known = bool(chapter.get("has_player") and active and complete and not failed and not rejected)
        return {
            "draft": bool(chapter.get("has_player")),
            "verified": known and not ai and all(c["evidence"] == "SOURCE_SUPPORTED" for c in active),
            "reviewed": known and all(t.get("approved") for t in ai)
            and all(c["review"] == "APPROVED" for c in active),
        }

    def propose(self, run: dict, beat: int, action: str, text: str, expected: str):
        current, folder, chapter = self.current()
        if current != expected:
            raise ConflictError("The chapter changed. Open the latest version and try again.")
        if not chapter.get("has_player") or not 1 <= beat <= len(chapter.get("beats", [])):
            raise NotFoundError("This scene does not have a playable chapter.")
        with self.db() as db:
            if db.execute("SELECT beat FROM scene_lock WHERE beat=?", (beat,)).fetchone():
                raise ConflictError("Unlock this scene before proposing an edit.")
            rejected = {row["claim"] for row in db.execute("SELECT claim FROM decision WHERE status='REJECTED'")}
        version = uuid.uuid4().hex
        parent = self.folder / "revisions"
        parent.mkdir(exist_ok=True)
        try:
            draft, cost = video_revision.build(run, chapter, folder, parent / version, beat, action, text, rejected)
        except (video_revision.RevisionError, OSError, ValueError) as error:
            message = str(error) if isinstance(error, video_revision.RevisionError) else "This saved chapter cannot be revised."
            raise AppError(message, code="video_revision_failed") from error
        with self.db(write=True) as db:
            db.execute("INSERT INTO version(id,parent,beat,action,status,payload) VALUES(?,?,?,?,?,?)",
                       (version, current, beat, action, "draft", json.dumps(draft, ensure_ascii=False)))
        return version, cost

    def apply(self, version: str, expected: str, *, restore: bool = False) -> None:
        with self.db(write=True) as db:
            if self.active(db) != expected:
                raise ConflictError("The chapter changed. Refresh before using this revision.")
            _, chapter = self.get(db, version)
            locked = {row["beat"] for row in db.execute("SELECT beat FROM scene_lock")}
            if locked and locked.intersection(self.changed_beats(db, expected, version)):
                raise ConflictError("Unlock the affected scenes before changing this version.")
            if version != ORIGINAL:
                row = db.execute("SELECT status,parent FROM version WHERE id=?", (version,)).fetchone()
                required = "accepted" if restore else "draft"
                if row["status"] != required or (not restore and row["parent"] != expected):
                    raise ConflictError("This revision is no longer applicable to the current version.")
                if not restore:
                    rejected = {r["claim"] for r in db.execute("SELECT claim FROM decision WHERE status='REJECTED'")}
                    beat = db.execute("SELECT beat FROM version WHERE id=?", (version,)).fetchone()["beat"]
                    used = (chapter["beats"][beat - 1].get("scene") or {}).get("claim_ids", [])
                    if rejected.intersection(used):
                        raise ConflictError("The proposed scene still contains a rejected claim.")
                    _, active = self.get(db, expected)
                    texts = {item["id"]: item for item in active.get("ai_texts", [])}
                    for item in chapter.get("ai_texts", []):
                        previous = texts.get(item["id"])
                        if previous and previous["text"] == item["text"] and previous.get("beat") != beat:
                            db.execute("INSERT INTO text_review(version,id,approved) VALUES (?,?,?)",
                                       (version, item["id"], int(bool(previous.get("approved")))))
                    db.execute("UPDATE version SET status='accepted' WHERE id=?", (version,))
            elif not restore:
                raise ConflictError("Use restore to return to the original.")
            db.execute("UPDATE current SET id=?", (version,))

    @staticmethod
    def changed_beats(db, first: str, second: str) -> set[int]:
        def path(version):
            lineage = {}
            while version != ORIGINAL:
                row = db.execute("SELECT parent,beat FROM version WHERE id=?", (version,)).fetchone()
                lineage[version] = row["beat"]
                version = row["parent"]
            return lineage

        a, b = path(first), path(second)
        return {(a | b)[key] for key in a.keys() ^ b.keys()}

    def lock(self, beat: int, locked: bool) -> None:
        with self.db(write=True) as db:
            _, chapter = self.get(db, self.active(db))
            if not 1 <= beat <= len(chapter.get("beats", [])):
                raise NotFoundError("Scene not found.")
            if locked:
                db.execute("INSERT OR IGNORE INTO scene_lock VALUES (?)", (beat,))
            else:
                db.execute("DELETE FROM scene_lock WHERE beat=?", (beat,))

    def decide_text(self, text_id: str, approved: bool) -> bool:
        if not self.store.is_file():
            return False
        with self.db(write=True) as db:
            version = self.active(db)
            if version == ORIGINAL:
                return False
            _, chapter = self.get(db, version)
            if not any(text["id"] == text_id for text in chapter.get("ai_texts", [])):
                raise NotFoundError("No such explanation.", code="ai_text_not_found")
            db.execute("INSERT INTO text_review(version,id,approved) VALUES(?,?,?) "
                       "ON CONFLICT(version,id) DO UPDATE SET approved=excluded.approved",
                       (version, text_id, int(approved)))
        return True

    def decide(self, run: dict, claim_id: str, status: str) -> None:
        with self.db(write=True) as db:
            _, chapter = self.get(db, self.active(db))
            claim = next((c for c in self.evidence(run, chapter) if c["id"] == claim_id), None)
            if claim is None:
                raise NotFoundError("This claim was not found.")
            if status == "APPROVED" and claim["evidence"] == "CONTRADICTED":
                raise AppError("Resolve the contradiction before reviewing this claim.", code="contradicted_claim")
            db.execute("INSERT INTO decision(claim,status) VALUES(?,?) ON CONFLICT(claim) DO UPDATE SET status=excluded.status",
                       (claim_id, status))


def load(pipeline_run_id: str, number: int) -> tuple[dict, Studio]:
    from app.services.video_service import chapter_folder
    run = pipeline.get_run(pipeline_run_id) or {}
    chapter = next((c for c in (run.get("video") or {}).get("chapters", []) if c["number"] == number), None)
    if chapter is None or not chapter_folder(pipeline_run_id, number).is_dir():
        raise NotFoundError("This chapter is not available for review.")
    return run, Studio(chapter_folder(pipeline_run_id, number), chapter)
