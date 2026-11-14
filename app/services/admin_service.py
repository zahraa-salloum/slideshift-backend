"""The admin pages: costs, errors, runs, users and models.

Everything is read from the database (runs keep the summary the worker stored when they
ended, see app/worker.py). Only the run details page and the run.json download open the
pipeline's own run folder, one run at a time.

A month's rows are loaded and counted in Python. That keeps the queries the same on
PostgreSQL and SQLite (the tests) and is fast for the few thousand runs a department makes in
a month. Move the counting into SQL if that ever grows by orders of magnitude.
"""

import logging
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import anyio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.models import (
    Course,
    Project,
    ProjectMode,
    Role,
    Run,
    RunStatus,
    UsageEvent,
    UsageKind,
    User,
)
from app.schemas.admin import (
    AdminSettingsIn,
    AdminSettingsOut,
    AdminUserPage,
    AdminUserRow,
    AdminUserUpdate,
    Attempt,
    AutoFix,
    CostsOut,
    DayCost,
    ErrorKind,
    ErrorsOut,
    KindCost,
    LimitRow,
    ModelOption,
    Months,
    Option,
    Result,
    ResultFilter,
    RunDetail,
    RunPage,
    RunRow,
    TimeSegment,
)
from app.services import gemini_catalog
from app.services.model_service import ModelService, image_models, model_label, text_models

logger = logging.getLogger("slideshift.admin")

PAGE_SIZE = 20
MAX_MONTHS = 24
MAX_ATTEMPT_ROWS = 300

# ---------------------------------------------------------------- error kinds
# (short label, group, what happens). Kinds come from the pipeline (pipeline/errors.py).
CALL, REPLY, OURS = "Failed call", "Unusable reply", "Our side"
ERROR_KINDS: dict[str, tuple[str, str, str]] = {
    "rate_limit": ("Rate limit", CALL, "Waits and tries again"),
    "timeout": ("Timeout", CALL, "Waits and tries again"),
    "connection": ("Provider could not be reached", CALL, "Waits and tries again"),
    "provider_error": ("Provider error", CALL, "Waits and tries again"),
    "auth": ("Missing or wrong key", CALL, "The run fails until the key is fixed"),
    "refused": ("Model refused", CALL, "Repair asks again"),
    "empty_reply": ("Empty reply", REPLY, "Repair asks again"),
    "truncated": ("Reply cut off", REPLY, "Repair asks again, or a smaller part"),
    "bad_json": ("Not valid JSON", REPLY, "Repair asks again"),
    "bad_schema": ("Does not fit the plan", REPLY, "Repair with the findings"),
    "bad_html": ("Not a complete page", REPLY, "Repair asks again"),
    "missing_fields": ("Section without its slides", REPLY, "Repair with the findings"),
    "bad_patch": ("Repair could not be applied", REPLY, "The earlier version is kept"),
    "no_marker": ("Slide part not marked", REPLY, "Repair asks again"),
    "browser": ("Browser did not measure", OURS, "Layout check is skipped and flagged"),
}
# Problems code fixed by itself, so the run went on. (short label, why)
AUTO_FIXES: dict[str, tuple[str, str]] = {
    "diagram_fallback": ("Diagram put back as the picture", "A rebuilt figure failed a check"),
    "component_named": ("Component name filled in", "The plan left out a component name"),
    "figure_dropped": ("Figure id dropped", "The model listed a figure that is not on the slides"),
    "figure_placed": ("Figure placed with its slide", "The plan left out a figure"),
    "lead_dropped": ("Lead in line left out", "The line was not on the slides"),
    "points_moved": ("Points turned into a list", "The points were written as text"),
    "column_restored": ("Table column put back", "The plan left out a rank column"),
    "extra_text": ("Extra text ignored", "The reply had text after the JSON"),
    "full_plan": ("Whole plan used as the repair", "The repair sent everything, not its changes"),
    "wrong_marker": ("Slide marker corrected", "The reply was marked with another slide"),
}
KIND_LABELS = {
    UsageKind.RUN: "Runs (planning, repairs and reading figures)",
    UsageKind.REPAIR: "Repairs",
    UsageKind.PATCH: "Changes asked for in words",
    UsageKind.IMAGE: "New AI pictures",
}
TIME_LABELS = (
    ("model", "Model writing"),
    ("browser", "Browser layout check"),
    ("render", "Building the page"),
    ("checks", "Text and colour checks"),
    ("other", "Everything else"),
)


def month_range(month: str) -> tuple[datetime, datetime]:
    year, number = int(month[:4]), int(month[5:7])
    start = datetime(year, number, 1, tzinfo=UTC)
    end = datetime(year + (number == 12), number % 12 + 1, 1, tzinfo=UTC)
    return start, end


def month_of(moment: datetime) -> str:
    return f"{moment.year:04d}-{moment.month:02d}"


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _states(run: Run) -> list[str]:
    return list(((run.progress or {}).get("slides") or {}).values())


def short_id(run: Run) -> str:
    return run.pipeline_run_id or run.id.hex[:12]


def result_of(run: Run) -> Result:
    """The one line result the Runs table shows."""
    progress = run.progress or {}
    summary = run.summary or {}
    states = _states(run)
    if run.status is RunStatus.QUEUED:
        return Result(label="Waiting to start", tone="info")
    if run.status is RunStatus.RUNNING:
        done, total = progress.get("done", 0), progress.get("total", 0)
        return Result(label=f"Running · {done} of {total}", tone="info")
    if run.status is RunStatus.CANCELLED:
        label = "Stopped by lecturer" if run.cancel_requested else "Stopped"
        return Result(label=label, tone="warn")
    failed = states.count("fail")
    if run.status is RunStatus.FAILED:
        if "limit" in run.error.lower():
            return Result(label="Failed · limit reached", tone="error")
        if (summary.get("error_types") or {}).get("truncated"):
            return Result(label="Failed · reply cut off", tone="error")
        if failed:
            return Result(label=f"Failed · {_count(failed, 'slide')}", tone="error")
        return Result(label="Failed", tone="error")
    if failed:
        return Result(label=f"Failed · {_count(failed, 'slide')}", tone="error")
    review = states.count("review")
    if review:
        return Result(label=f"Needs review · {review}", tone="warn")
    repairs = int(summary.get("repairs") or 0)
    if repairs:
        return Result(label=f"Passed after {_count(repairs, 'repair')}", tone="ok")
    return Result(label="Passed", tone="ok")


def result_matches(run: Run, wanted: ResultFilter) -> bool:
    tone = result_of(run).tone
    if wanted == "running":
        return run.status in (RunStatus.QUEUED, RunStatus.RUNNING)
    if wanted == "stopped":
        return run.status is RunStatus.CANCELLED
    if wanted == "failed":
        return tone == "error"
    if wanted == "review":
        return run.status is RunStatus.DONE and tone == "warn"
    return run.status is RunStatus.DONE and tone == "ok"


def _escape_like(term: str) -> str:
    """A search for "100%" or "a_b" matches those characters, not every row."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _seconds(run: Run) -> float | None:
    if run.started_at and run.finished_at:
        return round((_utc(run.finished_at) - _utc(run.started_at)).total_seconds(), 1)
    return None


@dataclass
class _RunInfo:
    run: Run
    title: str
    mode: ProjectMode
    owner_name: str
    owner_email: str

    def row(self) -> dict[str, Any]:
        run = self.run
        return {
            "id": run.id,
            "short_id": short_id(run),
            "project_id": run.project_id,
            "project_title": self.title,
            "owner_id": run.owner_id,
            "owner_name": self.owner_name,
            "mode": self.mode,
            "model": run.model,
            "model_label": model_label(run.model) if run.model else "Unknown",
            "status": run.status,
            "result": result_of(run),
            "cost_usd": run.cost_usd,
            "seconds": _seconds(run),
            "created_at": run.created_at,
        }


class AdminService:
    def __init__(self, db: AsyncSession, settings: Settings, admin: User) -> None:
        self.db = db
        self.settings = settings
        self.admin = admin
        self.models = ModelService(db, settings)

    # ---------------------------------------------------------- months

    async def months(self, today: date | None = None) -> Months:
        today = today or datetime.now(UTC).date()
        current = f"{today.year:04d}-{today.month:02d}"
        first_event = (await self.db.execute(select(func.min(UsageEvent.created_at)))).scalar()
        first_run = (await self.db.execute(select(func.min(Run.created_at)))).scalar()
        starts = [_utc(m) for m in (first_event, first_run) if m is not None]
        year, number = today.year, today.month
        earliest = month_of(min(starts)) if starts else current
        months: list[str] = []
        while len(months) < MAX_MONTHS:
            label = f"{year:04d}-{number:02d}"
            months.append(label)
            if label <= earliest:
                break
            year, number = (year - 1, 12) if number == 1 else (year, number - 1)
        return Months(current=current, months=months)

    # ---------------------------------------------------------- costs

    async def costs(self, month: str) -> CostsOut:
        start, end = month_range(month)
        events = (
            await self.db.execute(
                select(
                    UsageEvent.created_at,
                    UsageEvent.cost_usd,
                    UsageEvent.kind,
                    UsageEvent.user_id,
                    Project.mode,
                )
                .outerjoin(Project, Project.id == UsageEvent.project_id)
                .where(UsageEvent.created_at >= start, UsageEvent.created_at < end)
            )
        ).all()
        runs = (
            await self.db.execute(
                select(Run, Project.mode)
                .join(Project, Project.id == Run.project_id)
                .where(Run.created_at >= start, Run.created_at < end)
            )
        ).all()

        total = sum((Decimal(e.cost_usd) for e in events), Decimal("0"))
        per_day: dict[date, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
        per_kind: dict[UsageKind, Decimal] = defaultdict(Decimal)
        per_user: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
        for event in events:
            cost = Decimal(event.cost_usd)
            bucket = event.mode.value if event.mode else "other"
            per_day[_utc(event.created_at).date()][bucket] += cost
            per_kind[event.kind] += cost
            per_user[event.user_id] += cost

        states = [s for run, _mode in runs if run.status is RunStatus.DONE for s in _states(run)]
        passed = states.count("pass")
        closest = await self._closest(per_user)
        return CostsOut(
            month=month,
            spend_usd=total,
            lecturers=len(per_user),
            runs=len(runs),
            slide_runs=sum(1 for _run, mode in runs if mode is ProjectMode.SLIDES),
            lesson_runs=sum(1 for _run, mode in runs if mode is ProjectMode.LESSON),
            slides_total=len(states),
            slides_passed=passed,
            cost_per_passed_slide_usd=(total / passed) if passed else None,
            per_day=[
                DayCost(
                    day=day,
                    lesson_usd=b["lesson"],
                    slides_usd=b["slides"],
                    other_usd=b["other"],
                )
                for day, b in sorted(per_day.items())
            ],
            by_kind=[
                KindCost(
                    kind=kind.value,
                    label=KIND_LABELS.get(kind, kind.value),
                    cost_usd=cost,
                    share=float(cost / total) if total else 0.0,
                )
                for kind, cost in sorted(per_kind.items(), key=lambda kv: kv[1], reverse=True)
            ],
            closest=closest,
        )

    async def _closest(self, per_user: dict[uuid.UUID, Decimal]) -> list[LimitRow]:
        if not per_user:
            return []
        default = await self.models.default_limit()
        users = (await self.db.execute(select(User).where(User.id.in_(per_user)))).scalars()
        rows = [
            LimitRow(
                user_id=u.id,
                full_name=u.full_name,
                spent_usd=per_user[u.id],
                limit_usd=u.monthly_limit_usd or default,
            )
            for u in users
        ]
        rows.sort(key=lambda r: r.spent_usd / r.limit_usd, reverse=True)
        return rows[:5]

    # ---------------------------------------------------------- errors

    async def errors(self, month: str) -> ErrorsOut:
        start, end = month_range(month)
        runs = (
            (
                await self.db.execute(
                    select(Run).where(Run.created_at >= start, Run.created_at < end)
                )
            )
            .scalars()
            .all()
        )
        counts: dict[str, int] = defaultdict(int)
        last_seen: dict[str, datetime] = {}
        for run in runs:
            seen = _utc(run.finished_at or run.created_at)
            for kind, bucket in ((run.summary or {}).get("error_types") or {}).items():
                counts[kind] += int((bucket or {}).get("count") or 0)
                if kind not in last_seen or seen > last_seen[kind]:
                    last_seen[kind] = seen

        kinds = [
            ErrorKind(
                kind=kind,
                label=ERROR_KINDS[kind][0],
                group=ERROR_KINDS[kind][1],
                count=count,
                last_seen=last_seen.get(kind),
                action=ERROR_KINDS[kind][2],
            )
            for kind, count in counts.items()
            if kind in ERROR_KINDS and count
        ]
        # Kinds a newer pipeline adds land here until they get a label above.
        kinds += [
            ErrorKind(
                kind=kind,
                label=kind.replace("_", " ").capitalize(),
                group=REPLY,
                count=count,
                last_seen=last_seen.get(kind),
                action="See the run details",
            )
            for kind, count in counts.items()
            if kind not in ERROR_KINDS and kind not in AUTO_FIXES and count
        ]
        kinds.sort(key=lambda k: k.count, reverse=True)
        fixes = [
            AutoFix(kind=kind, label=label, count=counts[kind], why=why)
            for kind, (label, why) in AUTO_FIXES.items()
            if counts.get(kind)
        ]
        fixes.sort(key=lambda f: f.count, reverse=True)
        summaries = [run.summary or {} for run in runs]
        return ErrorsOut(
            month=month,
            failed_calls=sum(k.count for k in kinds if k.group == CALL),
            unusable_replies=sum(k.count for k in kinds if k.group == REPLY),
            repair_needed=sum(int(s.get("repair_needed") or 0) for s in summaries),
            repair_fixed=sum(int(s.get("repair_fixed") or 0) for s in summaries),
            runs_failed=sum(1 for run in runs if run.status is RunStatus.FAILED),
            runs_total=len(runs),
            kinds=kinds,
            auto_fixes=fixes,
        )

    # ---------------------------------------------------------- runs

    async def runs(
        self,
        month: str,
        page: int,
        q: str | None = None,
        result: ResultFilter | None = None,
        mode: ProjectMode | None = None,
        owner_id: uuid.UUID | None = None,
        model: str | None = None,
    ) -> RunPage:
        start, end = month_range(month)
        query = (
            select(Run, Project.title, Project.mode, User.full_name, User.email)
            .join(Project, Project.id == Run.project_id)
            .join(User, User.id == Run.owner_id)
            .where(Run.created_at >= start, Run.created_at < end)
        )
        options = (await self.db.execute(query)).all()
        if mode is not None:
            query = query.where(Project.mode == mode)
        if owner_id is not None:
            query = query.where(Run.owner_id == owner_id)
        if model:
            query = query.where(Run.model == model)
        if q:
            term = _escape_like(q.lower())
            query = query.where(
                func.lower(Project.title).like(f"%{term}%", escape="\\")
                | func.lower(Run.pipeline_run_id).like(f"{term}%", escape="\\")
            )
        rows = [
            _RunInfo(run, title, row_mode, name, email)
            for run, title, row_mode, name, email in (
                await self.db.execute(query.order_by(Run.created_at.desc()))
            ).all()
        ]
        if result is not None:
            rows = [info for info in rows if result_matches(info.run, result)]
        first = (page - 1) * PAGE_SIZE
        lecturers = sorted({(r.Run.owner_id, r.full_name) for r in options}, key=lambda o: o[1])
        models = sorted({r.Run.model for r in options if r.Run.model})
        return RunPage(
            items=[RunRow(**info.row()) for info in rows[first : first + PAGE_SIZE]],
            total=len(rows),
            page=page,
            page_size=PAGE_SIZE,
            lecturers=[Option(id=str(uid), label=name) for uid, name in lecturers],
            models=[Option(id=m, label=model_label(m)) for m in models],
        )

    async def _run_info(self, run_id: uuid.UUID) -> _RunInfo:
        row = (
            await self.db.execute(
                select(Run, Project.title, Project.mode, User.full_name, User.email)
                .join(Project, Project.id == Run.project_id)
                .join(User, User.id == Run.owner_id)
                .where(Run.id == run_id)
            )
        ).first()
        if row is None:
            raise NotFoundError("Run not found.", code="run_not_found")
        return _RunInfo(*row)

    async def run_detail(self, run_id: uuid.UUID) -> RunDetail:
        info = await self._run_info(run_id)
        run = info.run
        summary = run.summary or {}
        state = None
        if run.pipeline_run_id:
            state = await anyio.to_thread.run_sync(_pipeline_state, run.pipeline_run_id)
        attempts, kinds = _attempts(state, info.mode) if state else ([], defaultdict(int))
        figures = summary.get("diagrams") or None
        if figures and figures.get("figures"):
            attempts.append(_figure_row(figures))
        calls = int(summary.get("calls") or sum(kinds.values()))
        note = [f"{kinds['generate']} planning" if kinds["generate"] else ""]
        note.append(_count(kinds["repair"], "repair") if kinds["repair"] else "")
        if figures and figures.get("figures"):
            note.append(_count(int(figures["figures"]), "figure"))
        return RunDetail(
            **info.row(),
            owner_email=info.owner_email,
            error=run.error,
            input_tokens=int(summary.get("input_tokens") or 0),
            output_tokens=int(summary.get("output_tokens") or 0),
            calls=calls,
            calls_note=" · ".join(part for part in note if part),
            time_total=summary.get("wall_seconds") or _seconds(run),
            time=_time(summary),
            attempts=attempts[:MAX_ATTEMPT_ROWS],
            has_file=bool(run.pipeline_run_id and _run_file(run.pipeline_run_id)),
        )

    async def run_file(self, run_id: uuid.UUID) -> tuple[Path, str]:
        info = await self._run_info(run_id)
        path = _run_file(info.run.pipeline_run_id or "")
        if path is None:
            raise NotFoundError("This run has no saved file.", code="run_file_missing")
        logger.info("admin_run_download", extra={"admin": str(self.admin.id), "run": str(run_id)})
        return path, f"run-{short_id(info.run)}.json"

    # ---------------------------------------------------------- users

    async def users(self, month: str, page: int, q: str | None = None) -> AdminUserPage:
        start, end = month_range(month)
        query = select(User)
        if q:
            pattern = f"%{_escape_like(q.lower())}%"
            query = query.where(
                func.lower(User.full_name).like(pattern, escape="\\")
                | func.lower(User.email).like(pattern, escape="\\")
            )
        total = (
            await self.db.execute(select(func.count()).select_from(query.subquery()))
        ).scalar_one()
        users = (
            (
                await self.db.execute(
                    query.order_by(User.full_name, User.email)
                    .offset((page - 1) * PAGE_SIZE)
                    .limit(PAGE_SIZE)
                )
            )
            .scalars()
            .all()
        )
        ids = [u.id for u in users]
        spent = dict(
            (
                await self.db.execute(
                    select(UsageEvent.user_id, func.sum(UsageEvent.cost_usd))
                    .where(
                        UsageEvent.user_id.in_(ids),
                        UsageEvent.created_at >= start,
                        UsageEvent.created_at < end,
                    )
                    .group_by(UsageEvent.user_id)
                )
            ).all()
        )
        courses: dict[uuid.UUID, list[str]] = defaultdict(list)
        for owner, code in (
            await self.db.execute(
                select(Course.owner_id, Course.code)
                .where(Course.owner_id.in_(ids))
                .order_by(Course.code)
            )
        ).all():
            courses[owner].append(code)
        default = await self.models.default_limit()
        items = []
        for u in users:
            used = Decimal(str(spent.get(u.id) or 0))
            limit = u.monthly_limit_usd or default
            items.append(
                AdminUserRow(
                    id=u.id,
                    full_name=u.full_name,
                    email=u.email,
                    role=u.role,
                    courses=courses.get(u.id, []),
                    spent_usd=used,
                    limit_usd=limit,
                    own_limit=u.monthly_limit_usd is not None,
                    limit_reached=used >= limit,
                    pipeline_model=u.pipeline_model,
                )
            )
        return AdminUserPage(items=items, total=total, page=page, page_size=PAGE_SIZE)

    async def update_user(self, user_id: uuid.UUID, body: AdminUserUpdate) -> AdminUserRow:
        user = await self.db.get(User, user_id)
        if user is None:
            raise NotFoundError("User not found.", code="user_not_found")
        changed = body.model_fields_set
        if "pipeline_model" in changed:
            if body.pipeline_model is not None:
                self._check_text_model(body.pipeline_model)
            user.pipeline_model = body.pipeline_model
        if "monthly_limit_usd" in changed:
            user.monthly_limit_usd = body.monthly_limit_usd
        if body.role is not None and body.role is not user.role:
            self._change_role(user, body.role)
        await self.db.flush()
        logger.info(
            "admin_user_updated",
            extra={"admin": str(self.admin.id), "user": str(user.id), "fields": sorted(changed)},
        )
        month = month_of(datetime.now(UTC))
        page = await self.users(month, 1, user.email)
        row = next((r for r in page.items if r.id == user.id), None)
        if row is None:  # pragma: no cover - the user was just found by email
            raise NotFoundError("User not found.", code="user_not_found")
        return row

    def _change_role(self, user: User, role: Role) -> None:
        """A lecturer can become an admin. An admin stays an admin: there is no way back here,
        so the admin pages can never be left without an admin."""
        if user.role is Role.ADMIN:
            raise ConflictError("An admin stays an admin.", code="admin_stays")
        user.role = role
        logger.info(
            "admin_role_changed",
            extra={"admin": str(self.admin.id), "user": str(user.id), "role": role.value},
        )

    # ---------------------------------------------------------- models

    async def model_settings(self, *, refresh: bool = False) -> AdminSettingsOut:
        """`refresh` asks Gemini for its model list now instead of using the kept one."""
        uses_gemini = "gemini" in (self.settings.pipeline_provider, self.settings.image_provider)
        if uses_gemini:
            from pipeline import config

            await gemini_catalog.refresh(config.get_provider("gemini")["api_key"], force=refresh)
        catalog = gemini_catalog.current() if uses_gemini else None
        recommended = self.settings.pipeline_model
        own_model = (
            await self.db.execute(
                select(func.count()).select_from(User).where(User.pipeline_model.is_not(None))
            )
        ).scalar_one()
        own_limit = (
            await self.db.execute(
                select(func.count()).select_from(User).where(User.monthly_limit_usd.is_not(None))
            )
        ).scalar_one()
        return AdminSettingsOut(
            provider=self.settings.pipeline_provider,
            image_provider=self.settings.image_provider,
            listed_at=catalog.listed_at if catalog else None,
            list_error=gemini_catalog.last_error() if uses_gemini else None,
            models=[
                ModelOption(
                    id=m.id,
                    label=m.label,
                    input_price=m.input_price,
                    output_price=m.output_price,
                    price_per_image=None,
                    note=m.note,
                    recommended=m.id == recommended,
                    available=m.available,
                )
                for m in text_models(self.settings)
            ],
            image_models=[
                ModelOption(
                    id=m.id,
                    label=m.label,
                    input_price=None,
                    output_price=None,
                    price_per_image=m.price_per_image,
                    note=m.note,
                    recommended=m.id == self.settings.image_model,
                    available=m.available,
                )
                for m in image_models(self.settings)
            ],
            pipeline_model=await self.models.default_model(),
            image_model=await self.models.image_model(),
            monthly_limit_usd=await self.models.default_limit(),
            users_with_own_model=own_model,
            users_with_own_limit=own_limit,
        )

    async def save_model_settings(self, body: AdminSettingsIn) -> AdminSettingsOut:
        self._check_text_model(body.pipeline_model)
        if body.image_model not in {m.id for m in image_models(self.settings) if m.available}:
            raise AppError("Choose one of the listed image models.", code="unknown_model")
        await self.models.save(
            self.admin.id, body.pipeline_model, body.image_model, body.monthly_limit_usd
        )
        logger.info(
            "admin_settings_saved",
            extra={
                "admin": str(self.admin.id),
                "model": body.pipeline_model,
                "image_model": body.image_model,
                "limit": str(body.monthly_limit_usd),
            },
        )
        return await self.model_settings()

    def _check_text_model(self, model_id: str) -> None:
        if model_id not in {m.id for m in text_models(self.settings) if m.available}:
            raise AppError("Choose one of the listed models.", code="unknown_model")


# -------------------------------------------------------------- pipeline files


def _pipeline_state(pipeline_run_id: str) -> dict[str, Any] | None:
    from pipeline import pipeline

    state: dict[str, Any] | None = pipeline.get_run(pipeline_run_id)
    return state


def _run_file(pipeline_run_id: str) -> Path | None:
    from pipeline import config

    if not config.ID_PATTERN.match(pipeline_run_id):
        return None
    root: Path = config.RUNS_DIR.resolve()
    path = (root / pipeline_run_id / "run.json").resolve()
    if root not in path.parents or not path.is_file():
        return None
    return path


def _span(numbers: list[int]) -> str:
    if not numbers:
        return ""
    low, high = min(numbers), max(numbers)
    return f"Slide {low}" if low == high else f"Slides {low} to {high}"


def _attempts(state: dict[str, Any], mode: ProjectMode) -> tuple[list[Attempt], dict[str, int]]:
    """Every model call of the run, in order, as rows of the Attempts table."""
    rows: list[Attempt] = []
    kinds: dict[str, int] = defaultdict(int)
    all_slides = [int(n) for n in state.get("slides") or []]
    for entry in state.get("results") or []:
        labels = {c.get("name"): c.get("label") or c.get("name") for c in entry.get("checks") or []}
        parts = {p.get("part"): p.get("slides") or [] for p in entry.get("parts") or []}
        for attempt in entry.get("attempts") or []:
            kind = str(attempt.get("kind") or "")
            kinds[kind] += 1 if attempt.get("input_tokens") else 0
            if entry.get("slide") == 0:
                part = _span(parts.get(attempt.get("part")) or all_slides)
            else:
                part = f"Slide {entry.get('slide')}"
            step = {
                "generate": "Plan" if mode is ProjectMode.LESSON else "Write",
                "repair": "Repair",
                "join": "Join parts",
            }.get(kind, kind.replace("_", " ").capitalize())
            seconds = float(attempt.get("latency") or 0) + sum(
                float(v or 0) for v in (attempt.get("timings") or {}).values()
            )
            rows.append(
                Attempt(
                    step=step,
                    part=part,
                    input_tokens=int(attempt.get("input_tokens") or 0),
                    output_tokens=int(attempt.get("output_tokens") or 0),
                    seconds=round(seconds, 1),
                    result=_attempt_result(attempt, labels),
                )
            )
    return rows, kinds


def _attempt_result(attempt: dict[str, Any], labels: dict[str, str]) -> Result:
    """Red only when the call failed or a check failed. A reply problem the checks let
    through (a warning) is amber, so a page that passed never shows a red attempt."""
    errors = [e for e in attempt.get("errors") or [] if e in ERROR_KINDS]
    failed_call = [e for e in errors if ERROR_KINDS[e][1] == CALL]
    if failed_call:
        return Result(label=ERROR_KINDS[failed_call[0]][0], tone="error")
    if "Worse than" in str(attempt.get("note") or ""):
        return Result(label="Worse, earlier version kept", tone="warn")
    checks = attempt.get("checks") or {}
    failed = [name for name, status in checks.items() if status == "fail"]
    if failed:
        more = f" and {len(failed) - 1} more" if len(failed) > 1 else ""
        return Result(label=f"Failed: {labels.get(failed[0], failed[0])}{more}", tone="error")
    if errors:
        return Result(label=ERROR_KINDS[errors[0]][0], tone="warn")
    if any(status == "warn" for status in checks.values()):
        return Result(label="Passed with warnings", tone="warn")
    return Result(label="All checks pass", tone="ok")


def _figure_row(figures: dict[str, Any]) -> Attempt:
    rebuilt, kept = int(figures.get("rebuilt") or 0), int(figures.get("kept") or 0)
    fallback = int(figures.get("fallback") or 0)
    label = f"{rebuilt} rebuilt · {kept} kept"
    if fallback:
        label += f" · {fallback} put back"
    tone = "warn" if fallback or figures.get("unverified") else "ok"
    return Attempt(
        step="Read figures",
        part=_count(int(figures.get("figures") or 0), "figure"),
        input_tokens=int(figures.get("input_tokens") or 0),
        output_tokens=int(figures.get("output_tokens") or 0),
        seconds=float(figures.get("seconds") or 0),
        result=Result(label=label, tone=tone),
    )


def _time(summary: dict[str, Any]) -> list[TimeSegment]:
    values = {
        "model": summary.get("model_seconds"),
        "browser": (summary.get("browser_seconds") or 0)
        + (summary.get("browser_start_seconds") or 0),
        "render": summary.get("render_seconds"),
        "checks": summary.get("check_seconds"),
        "other": summary.get("other_seconds"),
    }
    if not any(values.values()):
        return []
    return [
        TimeSegment(key=key, label=label, seconds=round(float(values[key] or 0), 2))
        for key, label in TIME_LABELS
    ]
