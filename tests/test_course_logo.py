"""The course logo: upload, background, removal, and the logo a new run keeps."""

import uuid
from pathlib import Path

import cv2
import httpx
import numpy as np
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError
from app.models import Run
from app.services.course_logo import redraw_logo
from pipeline import logo as logo_tools
from tests.conftest import create_course
from tests.test_wizard import make_pdf, upload, wizard_body


@pytest.fixture(autouse=True)
def storage(pipeline_storage: Path) -> Path:
    return pipeline_storage


def emblem(side: int = 400, alpha: bool = False) -> bytes:
    """A logo on white: a blue ring with a word in it."""
    image = np.full((side, side, 3), 255, dtype=np.uint8)
    centre = (side // 2, side // 2)
    cv2.circle(image, centre, int(side * 0.42), (140, 60, 20), int(side * 0.05))
    cv2.putText(
        image,
        "LIU",
        (int(side * 0.22), int(side * 0.6)),
        cv2.FONT_HERSHEY_DUPLEX,
        side / 130,
        (40, 120, 30),
        max(2, side // 60),
    )
    if alpha:
        image = cv2.cvtColor(image, cv2.COLOR_BGR2BGRA)
        image[:20, :20, 3] = 0
    return bytes(cv2.imencode(".png", image)[1].tobytes())


async def put_logo(
    client: httpx.AsyncClient, auth: dict[str, str], course_id: str, data: bytes
) -> httpx.Response:
    return await client.put(
        f"/courses/{course_id}/logo", files={"logo": ("logo.png", data, "image/png")}, headers=auth
    )


async def test_upload_background_and_remove(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    course = await create_course(client, auth)
    assert course["logo"] is None

    response = await put_logo(client, auth, course["id"], emblem(1200))
    assert response.status_code == 200, response.text
    logo = response.json()["logo"]
    # Drawn again, at most 600 pixels on the longer side.
    assert (logo["width"], logo["height"], logo["background_removed"]) == (600, 600, False)

    picture = await client.get(f"/courses/{course['id']}/logo", headers=auth)
    assert picture.headers["content-type"] == "image/png"
    assert "no-store" in picture.headers["cache-control"]

    cleared = await client.post(
        f"/courses/{course['id']}/logo/background", json={"remove": True}, headers=auth
    )
    assert cleared.json()["logo"]["background_removed"] is True
    assert cleared.json()["logo"]["version"] > logo["version"]
    shown = await client.get(f"/courses/{course['id']}/logo", headers=auth)
    pixels = cv2.imdecode(np.frombuffer(shown.content, np.uint8), cv2.IMREAD_UNCHANGED)
    assert pixels[2, 2, 3] == 0  # the white around it is gone

    back = await client.post(
        f"/courses/{course['id']}/logo/background", json={"remove": False}, headers=auth
    )
    assert back.json()["logo"]["background_removed"] is False

    gone = await client.delete(f"/courses/{course['id']}/logo", headers=auth)
    assert gone.json()["logo"] is None
    assert (await client.get(f"/courses/{course['id']}/logo", headers=auth)).status_code == 404


async def test_another_lecturers_course_logo_is_not_found(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    from tests.conftest import bearer, signup

    course = await create_course(client, auth)
    await put_logo(client, auth, course["id"], emblem())
    other = bearer(await signup(client, email="other@mail.aub.edu"))
    assert (await client.get(f"/courses/{course['id']}/logo", headers=other)).status_code == 404
    assert (await put_logo(client, other, course["id"], emblem())).status_code == 404


async def test_a_photo_logo_can_not_lose_its_background(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    course = await create_course(client, auth)
    noise = np.random.default_rng(3).integers(0, 255, (200, 200, 3), dtype=np.uint8)
    await put_logo(client, auth, course["id"], bytes(cv2.imencode(".png", noise)[1].tobytes()))
    refused = await client.post(
        f"/courses/{course['id']}/logo/background", json={"remove": True}, headers=auth
    )
    assert refused.status_code == 400
    assert refused.json()["code"] == "logo_not_flat"


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"GIF89a" + b"\x00" * 100, "logo_type"),
        (b"<svg onload=alert(1)>", "logo_type"),
        (b"\x89PNG\r\n\x1a\n" + b"not really", "logo_unreadable"),
    ],
)
def test_only_real_pictures_are_kept(data: bytes, code: str) -> None:
    with pytest.raises(AppError) as error:
        redraw_logo(data)
    assert error.value.code == code


def test_transparency_survives_the_redraw() -> None:
    png = redraw_logo(emblem(200, alpha=True))
    pixels = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
    assert pixels.shape[2] == 4
    assert pixels[5, 5, 3] == 0
    assert pixels[100, 100, 3] == 255


async def test_a_new_run_keeps_the_logo_and_its_place(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    course = await create_course(client, auth)
    await put_logo(client, auth, course["id"], emblem())
    await client.post(
        f"/courses/{course['id']}/logo/background", json={"remove": True}, headers=auth
    )
    defaults = {**course["defaults"], "slides_logo": "cover"}
    assert (
        await client.patch(f"/courses/{course['id']}", json={"defaults": defaults}, headers=auth)
    ).status_code == 200
    deck = (await upload(client, auth, make_pdf(["A", "B"]))).json()
    # Row 438: a Slides or lecture project keeps the course logo. The branding switch is shown, and
    # decides, only in PDF to Slides; off by default, it dropped the logo from every run.
    created = await client.post(
        "/projects", json=wizard_body(course["id"], deck["id"]), headers=auth
    )
    assert created.status_code == 201, created.text
    async with session_factory() as db:
        run = await db.get(Run, uuid.UUID(created.json()["run_id"]))
        assert run is not None
        knobs = run.request["knobs"]
    assert knobs["logo_place"] == "cover"
    png = logo_tools.png_of(knobs["logo"])
    assert png is not None
    # The logo as shown when the run started: without its background.
    assert cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)[2, 2, 3] == 0

    # A course with no logo adds nothing.
    plain = await create_course(client, auth, code="CMPS 201")
    other = await client.post("/projects", json=wizard_body(plain["id"], deck["id"]), headers=auth)
    assert other.status_code == 201, other.text
    async with session_factory() as db:
        run = await db.get(Run, uuid.UUID(other.json()["run_id"]))
        assert run is not None
        assert "logo" not in run.request["knobs"]


async def test_the_cover_logo_can_be_seen_and_removed(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    """ "Match a previous deck" may keep a second logo for dark covers. The course page shows it and
    can
    remove it, so the cover goes back to the main logo."""
    from app.services import course_logo

    course = await create_course(client, auth)
    first = (await put_logo(client, auth, course["id"], emblem())).json()["logo"]
    assert first["has_cover"] is False
    assert (
        await client.get(f"/courses/{course['id']}/logo/cover", headers=auth)
    ).status_code == 404

    course_logo.save_cover(uuid.UUID(course["id"]), emblem(300))
    shown = await client.get(f"/courses/{course['id']}", headers=auth)
    assert shown.json()["logo"]["has_cover"] is True
    picture = await client.get(f"/courses/{course['id']}/logo/cover", headers=auth)
    assert picture.headers["content-type"] == "image/png"

    gone = await client.delete(f"/courses/{course['id']}/logo/cover", headers=auth)
    assert gone.json()["logo"]["has_cover"] is False
    assert gone.json()["logo"]["version"] > first["version"]
    assert (await client.get(f"/courses/{course['id']}/logo", headers=auth)).status_code == 200


def test_words_for_the_voice_reach_the_video_run() -> None:
    from app.schemas.wizard import ProjectCreate
    from app.services.run_settings import build_knobs
    from tests.test_wizard import wizard_body

    ids = (str(uuid.uuid4()), str(uuid.uuid4()))
    on = build_knobs(ProjectCreate.model_validate(wizard_body(*ids, mode="video")))
    off = build_knobs(
        ProjectCreate.model_validate(
            wizard_body(*ids, mode="video", video_ai={"spoken_words": False})
        )
    )
    assert on["video_spoken_words"] is True
    assert off["video_spoken_words"] is False


async def test_pdf_to_slides_adds_the_logo_only_when_branding_is_on(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    course = await create_course(client, auth)
    await put_logo(client, auth, course["id"], emblem())
    deck = (await upload(client, auth, make_pdf(["A", "B"]))).json()
    knobs = {}
    for branding in (False, True):
        created = await client.post(
            "/projects",
            json=wizard_body(
                course["id"],
                deck["id"],
                mode="pdf_slides",
                generation_config={"output": {"institutional_branding": branding}},
            ),
            headers=auth,
        )
        assert created.status_code == 201, created.text
        async with session_factory() as db:
            run = await db.get(Run, uuid.UUID(created.json()["run_id"]))
            assert run is not None
            knobs[branding] = run.request["knobs"]
    assert not knobs[False].get("logo")
    assert knobs[True].get("logo")
