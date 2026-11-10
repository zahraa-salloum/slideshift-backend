import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, Request, UploadFile, status

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.core.errors import AppError
from app.core.rate_limit import limiter, upload_limit
from app.schemas.deck import DeckOut
from app.services.deck_service import DeckService

router = APIRouter(prefix="/decks", tags=["decks"])


@router.post("", response_model=DeckOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(upload_limit)
async def upload_deck(
    request: Request,
    user: CurrentUser,
    db: DbDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File(description="A PDF or PowerPoint (.pptx) deck")],
    consent: Annotated[bool, Form(description="The lecturer may send this deck to the model")],
) -> DeckOut:
    """Read a deck: slides, warnings and suggested colours. Never calls the model."""
    if not consent:
        raise AppError(
            "Confirm that you are allowed to send this deck to the AI model.",
            code="consent_required",
        )
    return await DeckService(db, user.id).upload(
        file.filename, file.file, settings.max_upload_bytes
    )


@router.get("/{deck_id}", response_model=DeckOut)
async def get_deck(deck_id: uuid.UUID, user: CurrentUser, db: DbDep) -> DeckOut:
    return await DeckService(db, user.id).get(deck_id)
