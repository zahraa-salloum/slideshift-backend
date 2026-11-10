from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbDep
from app.schemas.search import SearchResults
from app.services.search_service import SearchService

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchResults)
async def search(
    q: Annotated[str, Query(min_length=1, max_length=100)], user: CurrentUser, db: DbDep
) -> SearchResults:
    return await SearchService(db, user.id).search(q.strip())
