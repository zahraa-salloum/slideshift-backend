from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import DbDep
from app.core.errors import AppError

router = APIRouter(prefix="/health", tags=["health"])


class NotReadyError(AppError):
    status_code = 503
    code = "not_ready"
    title = "Not ready"


@router.get("")
async def live() -> dict[str, str]:
    """Liveness: the process answers."""
    return {"status": "ok"}


@router.get("/ready")
async def ready(db: DbDep) -> dict[str, str]:
    """Readiness: the database answers too."""
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:
        raise NotReadyError("Database is not reachable.") from exc
    return {"status": "ready"}
