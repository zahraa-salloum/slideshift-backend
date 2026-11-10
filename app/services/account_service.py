"""The lecturer's own account: profile photo and the Usage and plan page."""

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal

import anyio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.models import Course, Project, Run, RunStatus, UsageEvent, User, UserPhoto
from app.schemas.usage import DaySpend, ProjectSpend, UsageDetails
from app.services.usage_service import UsageService, month_bounds

MAX_PHOTO_BYTES = 2 * 1024 * 1024
PHOTO_SIZE = 256  # pixels on the longer side
# A small file can describe a huge picture. Refuse anything bigger than this before drawing it.
MAX_PHOTO_PIXELS = 40_000_000
_SIGNATURES = ((b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpeg"))


def redraw_photo(data: bytes) -> bytes:
    """The uploaded picture drawn again as a small PNG.

    Only the pixels survive: no metadata (location, camera), no second file hidden after the
    picture, nothing a browser could read as another type. Raises AppError for anything that
    is not a readable PNG or JPEG of a sensible size.
    """
    import pymupdf

    if len(data) > MAX_PHOTO_BYTES:
        raise AppError("The photo is larger than 2 MB.", code="photo_too_large")
    kind = next((name for sig, name in _SIGNATURES if data.startswith(sig)), None)
    if kind is None:
        raise AppError("Choose a PNG or JPEG photo.", code="photo_type")
    try:
        with pymupdf.open(stream=data, filetype=kind) as doc:  # type: ignore[no-untyped-call]
            if doc.page_count != 1:
                raise AppError("Choose a single picture.", code="photo_type")
            page = doc[0]
            # Image pages are measured in points at 96 dpi.
            width, height = page.rect.width * 4 / 3, page.rect.height * 4 / 3
            if width < 1 or height < 1 or width * height > MAX_PHOTO_PIXELS:
                raise AppError("The photo is too large to use.", code="photo_too_large")
            zoom = min(1.0, PHOTO_SIZE / max(page.rect.width, page.rect.height))
            matrix = pymupdf.Matrix(zoom, zoom)  # type: ignore[no-untyped-call]
            pixmap = page.get_pixmap(matrix=matrix, alpha=False)
            png: bytes = pixmap.tobytes("png")
            return png
    except AppError:
        raise
    except Exception as exc:
        raise AppError("This photo could not be read.", code="photo_unreadable") from exc


class AccountService:
    def __init__(self, db: AsyncSession, settings: Settings, user: User) -> None:
        self.db = db
        self.settings = settings
        self.user = user

    # ------------------------------------------------------------ photo

    async def set_photo(self, data: bytes) -> None:
        png = await anyio.to_thread.run_sync(redraw_photo, data)
        photo = await self.db.get(UserPhoto, self.user.id)
        if photo is None:
            self.db.add(UserPhoto(user_id=self.user.id, png=png))
        else:
            photo.png = png
            photo.updated_at = datetime.now(UTC)
        self.user.has_photo = True
        await self.db.flush()

    async def photo(self) -> bytes | None:
        photo = await self.db.get(UserPhoto, self.user.id)
        return photo.png if photo else None

    async def remove_photo(self) -> None:
        await self.db.execute(delete(UserPhoto).where(UserPhoto.user_id == self.user.id))
        self.user.has_photo = False
        await self.db.flush()

    # ------------------------------------------------------------ usage

    async def usage(self, today: date | None = None) -> UsageDetails:
        today = today or datetime.now(UTC).date()
        start, _ = month_bounds(today)
        summary = await UsageService(self.db, self.settings).summary(self.user, today)

        events = (
            await self.db.execute(
                select(UsageEvent.created_at, UsageEvent.project_id, UsageEvent.cost_usd).where(
                    UsageEvent.user_id == self.user.id, UsageEvent.created_at >= start
                )
            )
        ).all()
        runs = (
            (
                await self.db.execute(
                    select(Run).where(Run.owner_id == self.user.id, Run.created_at >= start)
                )
            )
            .scalars()
            .all()
        )

        per_day: dict[date, Decimal] = defaultdict(Decimal)
        per_project: dict[uuid.UUID | None, Decimal] = defaultdict(Decimal)
        for created, project_id, cost in events:
            per_day[_as_utc(created).date()] += Decimal(cost)
            per_project[project_id] += Decimal(cost)
        runs_per_project: dict[uuid.UUID | None, int] = defaultdict(int)
        for run in runs:
            runs_per_project[run.project_id] += 1

        done = [run for run in runs if run.status is RunStatus.DONE]
        slides = sum(len((run.progress or {}).get("slides") or {}) for run in done)
        figures = sum(
            int(((run.summary or {}).get("diagrams") or {}).get("figures") or 0) for run in runs
        )
        paid_runs = [run for run in runs if run.cost_usd]
        average = (
            sum((run.cost_usd for run in paid_runs), Decimal("0")) / len(paid_runs)
            if paid_runs
            else Decimal("0")
        )

        ids = [pid for pid in set(per_project) | set(runs_per_project) if pid is not None]
        rows = (
            (
                await self.db.execute(
                    select(Project.id, Project.title, Project.mode, Course.code)
                    .join(Course, Course.id == Project.course_id)
                    .where(Project.id.in_(ids), Project.owner_id == self.user.id)
                )
            ).all()
            if ids
            else []
        )
        projects = [
            ProjectSpend(
                project_id=pid,
                title=title,
                course_code=code,
                mode=mode,
                runs=runs_per_project.get(pid, 0),
                cost_usd=per_project.get(pid, Decimal("0")),
            )
            for pid, title, mode, code in rows
        ]
        found = {row[0] for row in rows}
        deleted = sum((cost for pid, cost in per_project.items() if pid not in found), Decimal("0"))
        if deleted:
            projects.append(
                ProjectSpend(
                    project_id=None,
                    title="Deleted projects",
                    course_code="",
                    mode=None,
                    runs=runs_per_project.get(None, 0),
                    cost_usd=deleted,
                )
            )
        projects.sort(key=lambda p: p.cost_usd, reverse=True)

        return UsageDetails(
            summary=summary,
            month_start=start.date(),
            runs=len(runs),
            slides_converted=slides,
            figures_read=figures,
            average_per_run_usd=average,
            per_day=[DaySpend(day=d, cost_usd=c) for d, c in sorted(per_day.items())],
            per_project=projects,
        )


def _as_utc(moment: datetime) -> datetime:
    """SQLite gives naive datetimes back. They were stored as UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)
