import uuid
from typing import Annotated, Any

import anyio
from fastapi import APIRouter, Body, File, Form, Path, Query, Request, Response, UploadFile, status

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.core.config import Settings
from app.core.errors import AppError, NotFoundError
from app.core.rate_limit import limiter, upload_limit
from app.core.security import create_page_token, decode_page_token
from app.models import Deck
from app.models.enums import ProjectMode
from app.schemas.deck import DeckOut
from app.services.deck_service import DeckService, slide_picture
from pipeline import config as pipe_config
from pipeline import generation_config
from pipeline.schemas import Deck as PipelineDeck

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
    mode: Annotated[ProjectMode | None, Form(description="The project's mode, when known")] = None,
) -> DeckOut:
    """Read a deck: slides, warnings and suggested colours. Never calls the model."""
    if not consent:
        raise AppError(
            "Confirm that you are allowed to send this deck to the AI model.",
            code="consent_required",
        )
    deck = await DeckService(db, user.id).upload(
        file.filename,
        file.file,
        settings.max_upload_bytes,
        slides_only=mode in (ProjectMode.SLIDES, ProjectMode.LESSON),
        pdf_only=mode is ProjectMode.PDF_SLIDES,
    )
    return _with_token(deck, user.id, settings)


@router.get("/{deck_id}", response_model=DeckOut)
async def get_deck(
    deck_id: uuid.UUID, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> DeckOut:
    return _with_token(await DeckService(db, user.id).get(deck_id), user.id, settings)


@router.post("/{deck_id}/recommend-plan", response_model=generation_config.ProposedPlan)
async def recommend_deck_plan(
    deck_id: uuid.UUID,
    user: CurrentUser,
    db: DbDep,
    body: dict[str, Any] | None = Body(default=None),
) -> generation_config.ProposedPlan:
    """Analyze selected pages (0 extra LLM calls) and return an AI-proposed presentation & visual
    plan."""
    deck_row = await db.get(Deck, deck_id)
    if deck_row is None or deck_row.owner_id != user.id:
        raise NotFoundError("Deck not found.")
    deck_json = pipe_config.DECKS_DIR / deck_row.storage_id / "deck.json"
    if not deck_json.is_file():
        raise NotFoundError("Deck content not found.")
    slides = (
        body.get("slides")
        if isinstance(body, dict) and isinstance(body.get("slides"), list)
        else None
    )
    slide_nums = [int(n) for n in slides if isinstance(n, int) and n >= 1] if slides else None

    def _compute() -> generation_config.ProposedPlan:
        deck_ir = PipelineDeck.model_validate_json(deck_json.read_text(encoding="utf-8"))
        return generation_config.recommend_plan(deck_ir, slide_nums)

    return await anyio.to_thread.run_sync(_compute)


@router.get("/{deck_id}/slides/{number}/picture", include_in_schema=False)
async def slide_picture_file(
    deck_id: uuid.UUID,
    number: Annotated[int, Path(ge=1, le=1000)],
    db: DbDep,
    settings: SettingsDep,
    token: Annotated[str, Query(min_length=20, max_length=2000)],
) -> Response:
    """A small picture of one slide, for "Choose the slides". Only for the deck's owner."""
    owner = decode_page_token(settings, token, deck_id, kind="deck")
    deck = await db.get(Deck, deck_id)
    if deck is None or deck.owner_id != owner:
        raise NotFoundError("Not found.")
    path = await anyio.to_thread.run_sync(slide_picture, deck.storage_id, number)
    return Response(
        path.read_bytes(),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


def _with_token(deck: DeckOut, user_id: uuid.UUID, settings: Settings) -> DeckOut:
    token = create_page_token(settings, user_id, deck.id, kind="deck")
    return deck.model_copy(update={"picture_token": token})
