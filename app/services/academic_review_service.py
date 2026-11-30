"""Authenticated Academic Review Center & Revision History backend service.

Enforces strict user ownership (`Project.owner_id == user.id`) on every read/write,
persists user decisions & revision history in `<run_dir>/academic_verification.json` +
`<run_dir>/run.json`, and performs targeted single-slide HTML re-rendering without
regenerating the entire presentation.
"""
from __future__ import annotations

import copy
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, NotFoundError
from app.models import Project, Run, RunStatus, User
from pipeline import academic_verify, board_math, config as pipe_config, figures as figure_tools, render
from pipeline.schemas import Deck, SlideSpec, Theme

DecisionAction = Literal["accept", "reject", "keep_original", "edit", "restore", "undo", "redo"]


class AcademicDecisionIn(BaseModel):
    action: DecisionAction
    edited_text: str | None = Field(default=None, max_length=2000)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _replace_in_spec(spec: dict[str, Any], old_text: str, new_text: str) -> tuple[dict[str, Any], bool]:
    """Replace `old_text` with `new_text` inside a SlideSpec dict (items, text, subtitle, columns)."""
    updated = copy.deepcopy(spec)
    old_clean = (old_text or "").strip()
    new_clean = (new_text or "").strip()
    if not old_clean or not new_clean:
        return updated, False
    changed = False

    def _swap(val: str) -> str:
        nonlocal changed
        if old_clean in val:
            changed = True
            return val.replace(old_clean, new_clean, 1)
        return val

    for k in ("text", "subtitle", "title", "bridge"):
        if isinstance(updated.get(k), str) and updated[k]:
            updated[k] = _swap(updated[k])

    for it in (updated.get("items") or []):
        if isinstance(it, dict) and isinstance(it.get("text"), str):
            it["text"] = _swap(it["text"])
            if isinstance(it.get("sub"), list):
                it["sub"] = [_swap(s) if isinstance(s, str) else s for s in it["sub"]]

    for col in ("left", "right"):
        c = updated.get(col)
        if isinstance(c, dict) and isinstance(c.get("items"), list):
            for it in c["items"]:
                if isinstance(it, dict) and isinstance(it.get("text"), str):
                    it["text"] = _swap(it["text"])

    # Fallback: if exact substring wasn't matched (e.g. reworded by LLM), append/update slide text cleanly
    if not changed:
        if isinstance(updated.get("items"), list) and updated["items"]:
            # Update first matching item by keyword overlap or append a verified note item
            old_toks = {t for t in old_clean.casefold().split() if len(t) >= 4}
            best_it = None
            best_hits = 0
            for it in updated["items"]:
                if isinstance(it, dict) and isinstance(it.get("text"), str):
                    hits = sum(1 for t in old_toks if t in it["text"].casefold())
                    if hits > best_hits:
                        best_hits = hits
                        best_it = it
            if best_it is not None and best_hits >= 2:
                best_it["text"] = new_clean
                changed = True
            else:
                updated["items"].append({"text": new_clean, "sub": [], "bullet": True, "icon": ""})
                changed = True
        else:
            updated["text"] = new_clean
            changed = True

    return updated, changed


def _rerender_single_slide(run_dir: Path, run: dict[str, Any], slide_num: int) -> None:
    """Re-render ONLY `slide_num` HTML on disk from its updated SlideSpec (fast, zero LLM calls)."""
    deck_p = pipe_config.DECKS_DIR / run["deck_id"] / "deck.json"
    if not deck_p.is_file():
        return
    deck = Deck.model_validate_json(deck_p.read_text(encoding="utf-8"))
    knobs = run.get("knobs") or {}
    theme = Theme.model_validate(run["theme"]) if isinstance(run.get("theme"), dict) else Theme()
    figs = figure_tools.sources(pipe_config.DECKS_DIR / deck.id, deck.slides)
    entries = sorted(
        [e for e in (run.get("results") or []) if e.get("repeat", 1) == 1 and not e.get("deleted")],
        key=lambda e: e["slide"],
    )
    total = max(len(entries), 1)
    for pos, entry in enumerate(entries, start=1):
        if int(entry["slide"]) == int(slide_num) and entry.get("spec"):
            spec = SlideSpec.model_validate(entry["spec"])
            html = render.render_slide(
                spec,
                theme,
                pos,
                total,
                float(entry.get("scale") or 1.0),
                int(knobs.get("min_font_px") or 14),
                figs,
                footer=knobs.get("footer_text", ""),
                template=knobs.get("slide_template", "classic"),
                template_css=knobs.get("slide_template_css") or None,
                logo=knobs.get("logo", ""),
                logo_place=knobs.get("logo_place", "none"),
                font_name=knobs.get("font", ""),
                cover_logo=knobs.get("cover_logo", ""),
            )
            (run_dir / f"s{slide_num}_r1.html").write_text(html, encoding="utf-8")
            break


class AcademicReviewService:
    def __init__(self, db: AsyncSession, user: User) -> None:
        self.db = db
        self.user = user

    async def _load_owned_run(self, project_id: uuid.UUID) -> tuple[Project, Run, Path, dict[str, Any]]:
        project = await self.db.scalar(
            select(Project).where(Project.id == project_id, Project.owner_id == self.user.id)
        )
        if project is None:
            raise NotFoundError("Project not found.")
        run_row = await self.db.scalar(
            select(Run)
            .where(Run.project_id == project.id, Run.status == RunStatus.DONE)
            .order_by(Run.created_at.desc())
            .limit(1)
        )
        if run_row is None or not run_row.pipeline_run_id:
            raise NotFoundError("No completed run found for this project.")
        run_dir = pipe_config.RUNS_DIR / run_row.pipeline_run_id
        run_json_p = run_dir / "run.json"
        if not run_json_p.is_file():
            raise NotFoundError("Run artifacts not found on disk.")
        run_data = json.loads(run_json_p.read_text(encoding="utf-8"))
        return project, run_row, run_dir, run_data

    def _ensure_record(self, run_dir: Path, run_data: dict[str, Any]) -> dict[str, Any]:
        rec = academic_verify.load_verification(run_dir)
        if rec is not None:
            return rec
        deck_p = pipe_config.DECKS_DIR / run_data["deck_id"] / "deck.json"
        deck = Deck.model_validate_json(deck_p.read_text(encoding="utf-8")) if deck_p.is_file() else Deck(id=run_data["deck_id"], name=run_data.get("deck_name", "deck.pdf"), kind="pdf", slides=[])
        eff_acad = ((run_data.get("generation_config") or {}).get("effective_config") or {}).get("academic") or {}
        rec = academic_verify.run_academic_verification(
            deck, run_data.get("results") or [], eff_acad, audit=run_data.get("scientific_audit")
        )
        academic_verify.save_verification(run_dir, rec)
        return rec

    async def get_review(self, project_id: uuid.UUID) -> dict[str, Any]:
        _, _, run_dir, run_data = await self._load_owned_run(project_id)
        rec = self._ensure_record(run_dir, run_data)
        return {
            "project_id": str(project_id),
            "run_id": run_data.get("id") or run_dir.name,
            "config": rec.get("config") or {},
            "evidence_retrieval_status": rec.get("evidence_retrieval_status", "completed"),
            "external_queries_executed": rec.get("external_queries_executed", 0),
            "summary": academic_verify.compute_summary(rec.get("items") or []),
            "items": rec.get("items") or [],
            "revisions": rec.get("revisions") or [],
            "can_undo": bool(rec.get("undo_stack")),
            "can_redo": bool(rec.get("redo_stack")),
        }

    async def decide(self, project_id: uuid.UUID, item_id: str, body: AcademicDecisionIn) -> dict[str, Any]:
        _, _, run_dir, run_data = await self._load_owned_run(project_id)
        rec = self._ensure_record(run_dir, run_data)
        items = rec.get("items") or []
        results = run_data.get("results") or []

        # Handle Undo / Redo across the review record
        if body.action == "undo":
            stack = rec.get("undo_stack") or []
            if not stack:
                raise AppError("Nothing to undo.", code="nothing_to_undo")
            snap = stack.pop()
            rec.setdefault("redo_stack", []).append({
                "items": copy.deepcopy(items),
                "slide_specs": {str(e["slide"]): copy.deepcopy(e.get("spec")) for e in results if e.get("spec")},
            })
            rec["items"] = snap["items"]
            changed_slides: set[int] = set()
            for e in results:
                skey = str(e["slide"])
                if skey in snap["slide_specs"] and e.get("spec") != snap["slide_specs"][skey]:
                    e["spec"] = snap["slide_specs"][skey]
                    changed_slides.add(int(e["slide"]))
            for snum in changed_slides:
                _rerender_single_slide(run_dir, run_data, snum)
            rec.setdefault("revisions", []).append({
                "id": f"rev_{uuid.uuid4().hex[:8]}",
                "version_kind": "user_approved",
                "label": "Undid previous academic review decision",
                "timestamp": _now(),
                "slide": next(iter(changed_slides), None),
                "item_id": item_id,
                "action": "undo",
                "detail": "Restored previous verification and slide state.",
            })
            (run_dir / "run.json").write_text(json.dumps(run_data, indent=1, ensure_ascii=False), encoding="utf-8")
            academic_verify.save_verification(run_dir, rec)
            return await self.get_review(project_id)

        if body.action == "redo":
            rstack = rec.get("redo_stack") or []
            if not rstack:
                raise AppError("Nothing to redo.", code="nothing_to_redo")
            snap = rstack.pop()
            rec.setdefault("undo_stack", []).append({
                "items": copy.deepcopy(items),
                "slide_specs": {str(e["slide"]): copy.deepcopy(e.get("spec")) for e in results if e.get("spec")},
            })
            rec["items"] = snap["items"]
            changed_slides = set()
            for e in results:
                skey = str(e["slide"])
                if skey in snap["slide_specs"] and e.get("spec") != snap["slide_specs"][skey]:
                    e["spec"] = snap["slide_specs"][skey]
                    changed_slides.add(int(e["slide"]))
            for snum in changed_slides:
                _rerender_single_slide(run_dir, run_data, snum)
            rec.setdefault("revisions", []).append({
                "id": f"rev_{uuid.uuid4().hex[:8]}",
                "version_kind": "user_approved",
                "label": "Redid academic review decision",
                "timestamp": _now(),
                "slide": next(iter(changed_slides), None),
                "item_id": item_id,
                "action": "redo",
                "detail": "Reapplied verification and slide state.",
            })
            (run_dir / "run.json").write_text(json.dumps(run_data, indent=1, ensure_ascii=False), encoding="utf-8")
            academic_verify.save_verification(run_dir, rec)
            return await self.get_review(project_id)

        target = next((i for i in items if i.get("id") == item_id), None)
        if target is None:
            raise NotFoundError(f"Verification item {item_id!r} not found.")

        # Save undo snapshot (cap at 20)
        rec.setdefault("undo_stack", []).append({
            "items": copy.deepcopy(items),
            "slide_specs": {str(e["slide"]): copy.deepcopy(e.get("spec")) for e in results if e.get("spec")},
        })
        rec["undo_stack"] = rec["undo_stack"][-20:]
        rec["redo_stack"] = []

        snum = int(target["slide"])
        slide_entry = next((e for e in results if int(e["slide"]) == snum and e.get("repeat", 1) == 1), None)

        if body.action == "accept":
            new_text = (target.get("proposed_correction") or "").strip()
            if not new_text:
                raise AppError("This item has no proposed correction to accept.", code="no_proposal")
            if slide_entry and slide_entry.get("spec"):
                slide_entry["spec"], _ = _replace_in_spec(slide_entry["spec"], target.get("current_generated") or target.get("original_source") or "", new_text)
                _rerender_single_slide(run_dir, run_data, snum)
            target["current_generated"] = new_text
            target["approval_status"] = "accepted"
            if target.get("item_type") == "equation":
                target["original_html_eq"] = board_math.inline_html(target.get("original_source") or "")
                target["proposed_html_eq"] = board_math.inline_html(new_text)
            rev_label = f"Accepted correction on Slide {snum}"
            rev_kind = "user_approved"
        elif body.action == "edit":
            new_text = (body.edited_text or "").strip()
            if not new_text:
                raise AppError("Edited text cannot be empty.", code="empty_edit")
            if slide_entry and slide_entry.get("spec"):
                slide_entry["spec"], _ = _replace_in_spec(slide_entry["spec"], target.get("current_generated") or target.get("original_source") or "", new_text)
                _rerender_single_slide(run_dir, run_data, snum)
            target["current_generated"] = new_text
            target["proposed_correction"] = new_text
            target["approval_status"] = "edited"
            if target.get("item_type") == "equation":
                target["proposed_html_eq"] = board_math.inline_html(new_text)
            rev_label = f"Edited correction on Slide {snum}"
            rev_kind = "manually_edited"
        elif body.action in ("reject", "keep_original"):
            target["approval_status"] = "rejected" if body.action == "reject" else "kept_original"
            rev_label = f"{'Rejected correction' if body.action == 'reject' else 'Kept original'} on Slide {snum}"
            rev_kind = "original_faithful"
        elif body.action == "restore":
            orig_text = (target.get("original_source") or "").strip()
            if slide_entry and slide_entry.get("spec"):
                init_spec = (rec.get("initial_specs") or {}).get(str(snum))
                if init_spec and target.get("current_generated") != orig_text:
                    slide_entry["spec"], _ = _replace_in_spec(slide_entry["spec"], target.get("current_generated") or "", orig_text)
                _rerender_single_slide(run_dir, run_data, snum)
            target["current_generated"] = orig_text
            target["approval_status"] = "pending"
            rev_label = f"Restored original content on Slide {snum}"
            rev_kind = "original_faithful"
        else:
            raise AppError(f"Unsupported action {body.action!r}.", code="invalid_action")

        rec.setdefault("revisions", []).append({
            "id": f"rev_{uuid.uuid4().hex[:8]}",
            "version_kind": rev_kind,
            "label": rev_label,
            "timestamp": _now(),
            "slide": snum,
            "item_id": item_id,
            "action": body.action,
            "detail": (target.get("current_generated") or "")[:180],
        })
        (run_dir / "run.json").write_text(json.dumps(run_data, indent=1, ensure_ascii=False), encoding="utf-8")
        academic_verify.save_verification(run_dir, rec)
        return await self.get_review(project_id)

    async def reverify_item(self, project_id: uuid.UUID, item_id: str) -> dict[str, Any]:
        """Request further external academic evidence retrieval for one specific item."""
        _, _, run_dir, run_data = await self._load_owned_run(project_id)
        rec = self._ensure_record(run_dir, run_data)
        target = next((i for i in (rec.get("items") or []) if i.get("id") == item_id), None)
        if target is None:
            raise NotFoundError(f"Verification item {item_id!r} not found.")
        query = f"{target.get('original_source', '')[:90]} {target.get('reason', '')[:50]}"
        refs, status = academic_verify.retrieve_external_evidence(query, max_results=3)
        if refs:
            existing_urls = {r.get("url") for r in (target.get("references") or [])}
            target.setdefault("references", []).extend([r for r in refs if r.get("url") not in existing_urls])
            rec["external_queries_executed"] = int(rec.get("external_queries_executed") or 0) + 1
            rec["evidence_retrieval_status"] = "completed"
        else:
            target.setdefault("limitations", []).append("Additional external search returned no new references.")
        academic_verify.save_verification(run_dir, rec)
        return await self.get_review(project_id)

    async def build_verification_report_md(self, project_id: uuid.UUID) -> tuple[bytes, str]:
        data = await self.get_review(project_id)
        s = data["summary"]
        lines = [
            f"# Academic & Scientific Verification Report",
            f"- **Project ID**: `{data['project_id']}`",
            f"- **Verification Level**: `{data['config'].get('verification_level', 'smart_academic')}`",
            f"- **External Evidence Status**: `{data['evidence_retrieval_status']}` ({data['external_queries_executed']} queries)",
            "",
            "## Summary",
            f"- Total claims evaluated: **{s['total_claims_evaluated']}** (Source-supported: {s['source_supported_claims']}, Externally supported: {s['externally_supported_claims']})",
            f"- Mathematical equations evaluated: **{s['equations_evaluated']}** (Verified: {s['scientifically_verified_equations']})",
            f"- Potential scientific errors: **{s['potential_scientific_errors']}** | Outdated: **{s['outdated_information']}** | Unverified: **{s['unverified_claims']}**",
            f"- User decisions — Pending: **{s['pending_user_decisions']}**, Accepted: **{s['accepted_corrections']}**, Rejected: **{s['rejected_corrections']}**",
            f"- Unresolved critical issues: **{s['unresolved_critical_issues']}**",
            "",
            "## Evaluated Items",
        ]
        for it in data["items"]:
            lines.append(f"### Slide {it['slide']} — {it['item_type'].upper()} (`{it['verification_status']}` · `{it['approval_status']}`)")
            lines.append(f"- **Original**: {it['original_source']}")
            if it.get("proposed_correction"):
                lines.append(f"- **Proposed**: {it['proposed_correction']}")
            lines.append(f"- **Reason**: {it['reason']}")
            for ref in (it.get("references") or []):
                lines.append(f"- **Reference**: [{ref.get('title')}]({ref.get('url')}) ({ref.get('authors')}, {ref.get('year')})")
            lines.append("")
        return "\n".join(lines).encode("utf-8"), f"academic_verification_report_{data['run_id']}.md"
