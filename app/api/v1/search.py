from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.core.security import create_previews_token
from app.schemas.project import with_previews
from app.schemas.search import SearchResults
from app.services.search_service import SearchService

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchResults)
async def search(
    q: Annotated[str, Query(min_length=1, max_length=100)],
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
) -> SearchResults:
    results = await SearchService(db, user.id).search(q.strip())
    with_previews(results.projects, create_previews_token(settings, user.id))
    return results
