"""Figures (versions, chart numbers, new pictures) and AI text approval in the editor.

Real copied pipeline, offline mock model and mock image model.
"""

from pathlib import Path
from typing import Any

import httpx
import pymupdf
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.schemas.editor import FigureOut
from app.services import editor_figures
from app.services.pipeline_runner import LabPipeline
from app.worker import Worker
from tests.conftest import bearer, create_course, signup
from tests.test_wizard import upload, wizard_body


@pytest.fixture(autouse=True)
def storage(pipeline_storage: Path) -> Path:
    return pipeline_storage


def picture(color: tuple[float, float, float]) -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 320, 200), False)
    pixmap.set_rect(pixmap.irect, tuple(int(c * 255) for c in color))
    data: bytes = pixmap.tobytes("png")
    return data


def deck_with_figures() -> bytes:
    """Slide 1: a chart picture with its labels and numbers printed inside.
    Slide 2: a plain picture with no text inside (can not be verified)."""
    doc = pymupdf.open()
    page = doc.new_page(width=960, height=540)
    page.insert_text((60, 70), "Running time", fontsize=30)
    page.insert_text((60, 120), "Comparisons grow with the input size", fontsize=18)
    box = pymupdf.Rect(300, 180, 780, 480)
    page.insert_image(box, stream=picture((0.9, 0.9, 0.95)))
    for x, label in ((340, "Insertion 6"), (480, "Merge 28"), (620, "Heap 120")):
        page.insert_text((x, 460), label, fontsize=14)
    page = doc.new_page(width=960, height=540)
    page.insert_text((60, 70), "Sorting cards", fontsize=30)
    page.insert_text((60, 120), "Take the next card and insert it", fontsize=18)
    page.insert_image(pymupdf.Rect(300, 180, 780, 480), stream=picture((0.2, 0.5, 0.6)))
    data: bytes = doc.tobytes()
    doc.close()
    return data


async def finished(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    **extra: Any,
) -> dict[str, Any]:
    course = await create_course(client, headers)
    deck = (await upload(client, headers, deck_with_figures(), name="figures.pdf")).json()
    body = wizard_body(course["id"], deck["id"], slides=[1, 2], **extra)
    created = (await client.post("/projects", json=body, headers=headers)).json()
    await Worker(
        factory, settings.model_copy(update={"worker_poll_seconds": 0.2}), LabPipeline()
    ).run_once()
    pid = created["project"]["id"]
    editor = (await client.get(f"/projects/{pid}/editor", headers=headers)).json()
    return {"pid": pid, "editor": editor}


LESSON = {
    "mode": "lesson",
    "lesson_ai": {
        "figure_mode": "rebuild",
        "components": ["text", "key_points", "steps", "figure", "callout", "quiz"],
        "diagram_kinds": ["bar_chart", "line_chart", "flow"],
        "unverified": "show_with_warning",
    },
}


async def test_figures_list_their_versions(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    result = await finished(client, auth, session_factory, settings, **LESSON)
    figures = {f["slide"]: f for f in result["editor"]["figures"]}
    assert set(figures) == {1, 2}
    chart = figures[1]
    assert chart["kind"] == "bar_chart"
    assert [v["key"] for v in chart["versions"]] == ["original", "diagram", "none"]
    assert next(v for v in chart["versions"] if v["on_page"])["key"] == "diagram"
    assert chart["status"] in ("verified", "unverified")
    assert chart["chart"]["series"][0]["values"]
    assert chart["can_new_picture"] is False  # charts are drawn by code, never by an image model
    # The screens know which figures they show.
    shown = {fid for item in result["editor"]["items"] for fid in item["figure_ids"]}
    assert chart["id"] in shown


async def test_a_diagram_that_could_not_be_checked_needs_review(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = await finished(client, auth, session_factory, settings, **LESSON)
    pid = result["pid"]
    chart = next(f for f in result["editor"]["figures"] if f["slide"] == 1)
    real = editor_figures.figure_state

    def as_unverified(state: dict[str, Any]) -> tuple[list[FigureOut], dict[str, Any]]:
        # The offline model's charts carry their own text, so they always pass the label check.
        figures, sources = real(state)
        for figure in figures:
            if figure.id == chart["id"]:
                figure.status = "unverified"
        return figures, sources

    monkeypatch.setattr(editor_figures, "figure_state", as_unverified)
    editor = (await client.get(f"/projects/{pid}/editor", headers=auth)).json()
    screen = next(i for i in editor["items"] if chart["id"] in i["figure_ids"])
    assert screen["state"] == "review"
    assert any(c["name"] == "unverified_diagrams" for c in screen["checks"])
    others = [i for i in editor["items"] if chart["id"] not in i["figure_ids"]]
    assert not any(c["name"] == "unverified_diagrams" for i in others for c in i["checks"])


async def test_a_diagram_too_tall_for_a_screen_shows_as_the_picture(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Run 1643edfd195f, figure s68f1: as slides, a diagram too tall for a screen is shown as the
    # original picture, but the Figures tab said the diagram was on the page.
    from pipeline import diagram_render

    monkeypatch.setattr(diagram_render, "fits_fixed_slide", lambda spec: False)
    as_slides = {**LESSON, "lesson_ai": {**LESSON["lesson_ai"], "page_style": "slides"}}
    result = await finished(client, auth, session_factory, settings, **as_slides)
    chart = next(f for f in result["editor"]["figures"] if f["slide"] == 1)
    assert chart["too_tall"] is True
    assert chart["status"] == "picture"
    assert next(v for v in chart["versions"] if v["on_page"])["key"] == "original"
    screen = next(i for i in result["editor"]["items"] if chart["id"] in i["figure_ids"])
    assert not any(c["name"] == "unverified_diagrams" for c in screen["checks"])
    # The diagram can not be put on the page.
    url = f"/projects/{result['pid']}/editor/figures/{chart['id']}/choice"
    refused = await client.post(url, json={"version": "diagram"}, headers=auth)
    assert refused.status_code == 400, refused.text
    assert "too tall" in refused.text


async def test_choose_the_original_and_back(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    result = await finished(client, auth, session_factory, settings, **LESSON)
    pid = result["pid"]
    chart = next(f for f in result["editor"]["figures"] if f["slide"] == 1)
    url = f"/projects/{pid}/editor/figures/{chart['id']}/choice"
    original = await client.post(url, json={"version": "original"}, headers=auth)
    assert original.status_code == 200, original.text
    now = next(f for f in original.json()["figures"] if f["id"] == chart["id"])
    assert now["status"] == "picture"
    assert next(v for v in now["versions"] if v["on_page"])["key"] == "original"
    assert original.json()["can_undo"] is True
    back = await client.post(url, json={"version": "diagram"}, headers=auth)
    assert next(f for f in back.json()["figures"] if f["id"] == chart["id"])["status"] != "picture"


async def test_crop_a_picture_and_take_it_back(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    """The lecturer keeps a part of the original picture or of a new one."""
    result = await finished(client, auth, session_factory, settings, **LESSON)
    pid = result["pid"]
    plain = next(f for f in result["editor"]["figures"] if f["slide"] == 2)
    url = f"/projects/{pid}/editor/figures/{plain['id']}/crop"
    box = [0.1, 0.2, 0.6, 0.9]
    cropped = await client.post(url, json={"version": "original", "box": box}, headers=auth)
    assert cropped.status_code == 200, cropped.text
    now = next(f for f in cropped.json()["figures"] if f["id"] == plain["id"])
    assert now["crops"] == {"original": box}
    assert cropped.json()["can_undo"] is True
    # The whole picture takes the crop back.
    back = await client.post(url, json={"version": "original", "box": [0, 0, 1, 1]}, headers=auth)
    assert next(f for f in back.json()["figures"] if f["id"] == plain["id"])["crops"] == {}
    # A new picture is cropped on its own, and the crop shows once it is chosen.
    made = await client.post(
        f"/projects/{pid}/editor/figures/{plain['id']}/picture",
        json={"prompt": "Cards"},
        headers=auth,
    )
    image = next(
        v["key"]
        for f in made.json()["figures"]
        if f["id"] == plain["id"]
        for v in f["versions"]
        if v["key"].startswith("image:")
    )
    on_image = await client.post(url, json={"version": image, "box": box}, headers=auth)
    assert next(f for f in on_image.json()["figures"] if f["id"] == plain["id"])["crops"] == {
        image: box
    }
    # Too small, the wrong shape, or a diagram: refused with a reason.
    for bad in (
        {"version": "original", "box": [0.5, 0.5, 0.52, 0.9]},
        {"version": "original", "box": [0, 0, 1]},
        {"version": "diagram", "box": box},
        {"version": "original", "box": [0.6, 0.1, 0.2, 0.9]},
    ):
        response = await client.post(url, json=bad, headers=auth)
        assert response.status_code in (400, 422), bad


async def test_remove_a_flat_background_and_put_it_back(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    result = await finished(client, auth, session_factory, settings, **LESSON)
    pid = result["pid"]
    chart, plain = (next(f for f in result["editor"]["figures"] if f["slide"] == n) for n in (1, 2))
    url = f"/projects/{pid}/editor/figures/{chart['id']}/background"
    removed = await client.post(url, json={"version": "original", "remove": True}, headers=auth)
    assert removed.status_code == 200, removed.text
    figure = next(f for f in removed.json()["figures"] if f["id"] == chart["id"])
    assert figure["backgrounds"] == ["original"]
    assert removed.json()["can_undo"] is True
    back = await client.post(url, json={"version": "original", "remove": False}, headers=auth)
    assert next(f for f in back.json()["figures"] if f["id"] == chart["id"])["backgrounds"] == []
    # A picture that is one plain colour has no background to take away: refused with the reason.
    refused = await client.post(
        f"/projects/{pid}/editor/figures/{plain['id']}/background",
        json={"version": "original", "remove": True},
        headers=auth,
    )
    assert refused.json()["code"] == "edit_rejected"
    assert "one colour" in refused.json()["detail"]


async def test_edit_chart_numbers(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    result = await finished(client, auth, session_factory, settings, **LESSON)
    pid = result["pid"]
    chart = next(f for f in result["editor"]["figures"] if f["slide"] == 1)
    values = [[(v or 0) + 1 for v in s["values"]] for s in chart["chart"]["series"]]
    url = f"/projects/{pid}/editor/figures/{chart['id']}/numbers"
    edited = await client.post(url, json={"values": values}, headers=auth)
    assert edited.status_code == 200, edited.text
    now = next(f for f in edited.json()["figures"] if f["id"] == chart["id"])
    assert now["status"] == "edited"
    assert now["chart"]["series"][0]["values"] == values[0]
    # Wrong shape, not numbers, and absurd numbers are refused with a reason.
    for bad in ([[1]], [["many"] * len(values[0])], [[1e20] * len(values[0])]):
        response = await client.post(url, json={"values": bad}, headers=auth)
        assert response.status_code in (400, 422), bad


async def test_new_picture_is_a_version_until_chosen(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    result = await finished(client, auth, session_factory, settings, **LESSON)
    pid = result["pid"]
    plain = next(f for f in result["editor"]["figures"] if f["slide"] == 2)
    assert plain["can_new_picture"] is True
    made = await client.post(
        f"/projects/{pid}/editor/figures/{plain['id']}/picture",
        json={"prompt": "A clean drawing of a hand of cards"},
        headers=auth,
    )
    assert made.status_code == 200, made.text
    figure = next(f for f in made.json()["figures"] if f["id"] == plain["id"])
    image = next(v for v in figure["versions"] if v["key"].startswith("image:"))
    assert image["on_page"] is False  # nothing changes until the lecturer chooses it
    chosen = await client.post(
        f"/projects/{pid}/editor/figures/{plain['id']}/choice",
        json={"version": "image", "image": image["key"][6:]},
        headers=auth,
    )
    assert chosen.status_code == 200, chosen.text
    assert (
        next(f for f in chosen.json()["figures"] if f["id"] == plain["id"])["status"] == "ai_image"
    )

    chart = next(f for f in result["editor"]["figures"] if f["slide"] == 1)
    refused = await client.post(
        f"/projects/{pid}/editor/figures/{chart['id']}/picture",
        json={"prompt": "Draw it nicer"},
        headers=auth,
    )
    assert refused.json()["code"] == "edit_rejected"


async def test_write_it_for_me_drafts_a_prompt_and_changes_nothing(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    result = await finished(client, auth, session_factory, settings, **LESSON)
    pid = result["pid"]
    plain = next(f for f in result["editor"]["figures"] if f["slide"] == 2)
    assert plain["colors"]  # the course colours in words, for the "Slide colours" style
    assert "#" not in plain["colors"]
    drafted = await client.post(
        f"/projects/{pid}/editor/figures/{plain['id']}/picture-prompt", headers=auth
    )
    assert drafted.status_code == 200, drafted.text
    body = drafted.json()
    assert body["prompt"].startswith("A figure from the lecture slide")
    assert body["from_slide"] is False  # no text printed in this picture to check labels against
    assert len(body["prompt"]) <= 1000
    after = (await client.get(f"/projects/{pid}/editor", headers=auth)).json()
    same = next(f for f in after["figures"] if f["id"] == plain["id"])
    assert same["versions"] == plain["versions"]  # nothing was made

    chart = next(f for f in result["editor"]["figures"] if f["slide"] == 1)
    refused = await client.post(
        f"/projects/{pid}/editor/figures/{chart['id']}/picture-prompt", headers=auth
    )
    assert refused.json()["code"] == "edit_rejected"  # charts never get an AI picture


async def test_figure_files_need_the_page_token(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    result = await finished(client, auth, session_factory, settings, **LESSON)
    pid, token = result["pid"], result["editor"]["page_token"]
    chart = next(f for f in result["editor"]["figures"] if f["slide"] == 1)
    base = f"/projects/{pid}/figures/{chart['id']}"
    original = await client.get(f"{base}/original", params={"token": token})
    assert original.headers["content-type"] == "image/png"
    diagram = await client.get(f"{base}/diagram", params={"token": token})
    assert diagram.status_code == 200
    assert "sandbox allow-scripts" in diagram.headers["content-security-policy"]
    assert "<svg" in diagram.text or "<figure" in diagram.text
    for bad in ("../../run.json", "image:../x.png", "diagram.html"):
        assert (await client.get(f"{base}/{bad}", params={"token": token})).status_code == 404
    assert (await client.get(f"{base}/original", params={"token": "x" * 40})).status_code == 401
    assert (
        await client.get(f"/projects/{pid}/figures/../original", params={"token": token})
    ).status_code == 404


async def test_ai_text_waits_for_approval(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    result = await finished(client, auth, session_factory, settings, **LESSON)
    pid, editor = result["pid"], result["editor"]
    texts = editor["ai_texts"]
    assert texts, "the mock quiz adds AI written questions"
    assert all(not t["approved"] for t in texts)
    owner = next(t for t in texts if t["item_key"])
    item = next(i for i in editor["items"] if i["key"] == owner["item_key"])
    assert item["state"] != "pass"
    assert item["unapproved_ai_text"] >= 1

    approved = await client.post(
        f"/projects/{pid}/editor/ai-text/{owner['id']}/approve", headers=auth
    )
    assert approved.status_code == 200, approved.text
    assert (
        next(t for t in approved.json()["ai_texts"] if t["id"] == owner["id"])["approved"] is True
    )
    again = await client.post(f"/projects/{pid}/editor/ai-text/{owner['id']}/approve", headers=auth)
    assert again.status_code == 200  # approving twice changes nothing

    for text in approved.json()["ai_texts"]:
        await client.post(f"/projects/{pid}/editor/ai-text/{text['id']}/approve", headers=auth)
    final = (await client.get(f"/projects/{pid}/editor", headers=auth)).json()
    assert all(t["approved"] for t in final["ai_texts"])
    assert all(i["unapproved_ai_text"] == 0 for i in final["items"])

    revoked = await client.post(
        f"/projects/{pid}/editor/ai-text/{owner['id']}/revoke", headers=auth
    )
    assert (
        next(t for t in revoked.json()["ai_texts"] if t["id"] == owner["id"])["approved"] is False
    )

    missing = await client.post(f"/projects/{pid}/editor/ai-text/{'0' * 16}/approve", headers=auth)
    assert missing.json()["code"] == "ai_text_not_found"
    bad = await client.post(f"/projects/{pid}/editor/ai-text/not-an-id/approve", headers=auth)
    assert bad.status_code == 422


async def test_others_can_not_approve_or_change_figures(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    result = await finished(client, auth, session_factory, settings, **LESSON)
    pid = result["pid"]
    text = result["editor"]["ai_texts"][0]
    chart = result["editor"]["figures"][0]
    client.cookies.clear()
    other = bearer(await signup(client, email="razan@mail.aub.edu", name="Razan"))
    assert (
        await client.post(f"/projects/{pid}/editor/ai-text/{text['id']}/approve", headers=other)
    ).status_code == 404
    assert (
        await client.post(
            f"/projects/{pid}/editor/figures/{chart['id']}/choice",
            json={"version": "original"},
            headers=other,
        )
    ).status_code == 404


async def test_no_picture_leaves_a_figure_off_and_the_page_passes(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    """Row 228: the version "No picture" takes the figure off the page; Original puts it back."""
    result = await finished(client, auth, session_factory, settings, **LESSON)
    pid = result["pid"]
    plain = next(f for f in result["editor"]["figures"] if f["slide"] == 2)
    assert [v["key"] for v in plain["versions"]][-1] == "none"
    url = f"/projects/{pid}/editor/figures/{plain['id']}/choice"
    off = await client.post(url, json={"version": "none"}, headers=auth)
    assert off.status_code == 200, off.text
    figure = next(f for f in off.json()["figures"] if f["id"] == plain["id"])
    assert next(v for v in figure["versions"] if v["key"] == "none")["on_page"] is True
    figures_check = next(c for c in off.json()["page_checks"] if c["name"] == "figures")
    assert figures_check["status"] != "fail", figures_check
    back = await client.post(url, json={"version": "original"}, headers=auth)
    figure = next(f for f in back.json()["figures"] if f["id"] == plain["id"])
    assert next(v for v in figure["versions"] if v["key"] == "original")["on_page"] is True
