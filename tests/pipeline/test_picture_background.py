"""Remove the background of AI pictures (17 November 2026): each new picture is asked for on white and
its background is removed the way the editor's Remove background does it, so the picture as made is
kept and Restore background brings it back."""
import pymupdf

from pipeline import edits, images, pipeline
from tests.pipeline.test_ai_pictures import PICTURES, make, page
from tests.pipeline.test_edits import finished_run


def _on_white(prompt: str, png: bytes | None) -> bytes:
    picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 640, 480), False)
    picture.clear_with(255)
    picture.set_rect(pymupdf.IRect(160, 120, 480, 360), (90, 140, 160))
    return picture.tobytes("png")


def _photo(prompt: str, png: bytes | None) -> bytes:
    picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 64, 48), False)
    for x in range(64):
        for y in range(48):
            picture.set_pixel(x, y, ((x * 4) % 256, (y * 5) % 256, ((x + y) * 3) % 256))
    return picture.tobytes("png")


def test_the_prompt_asks_for_white_only_when_the_setting_is_on():
    prompt = images.picture_prompt("Network core", "flat", {}, "drawing")
    assert images.plain_background(prompt, False) == prompt
    once = images.plain_background(images.plain_background(prompt, True), True)
    assert once.count("plain, flat, pure white background") == 1


def test_a_new_picture_on_white_has_its_background_removed_and_can_be_restored(tmp_path, monkeypatch):
    monkeypatch.setattr(images, "_mock", _on_white)
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture", picture_approval=False,
                          picture_remove_background=True, **PICTURES)
    run = make(run_id)
    image = next(a for a in run["edits"] if a["action"] == "figure_image")
    assert "pure white background" in image["prompt"]
    assert edits.backgrounds(run["edits"]) == {"s2f1": {f"image:{image['image']}"}}
    assert (pipeline._run_dir(run_id) / edits.IMAGES_DIR / image["image"]).exists()     # kept as made
    shown = page(run_id, 2)
    run = edits.add(run_id, {"action": "figure_background", "figure": "s2f1", "version": f"image:{image['image']}",
                             "remove": False, "repeat": 1})
    assert edits.backgrounds(run["edits"]) == {"s2f1": set()} and page(run_id, 2) != shown


def test_a_picture_with_no_plain_background_keeps_it_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(images, "_mock", _photo)
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture",
                          picture_remove_background=True, **PICTURES)
    run = make(run_id)
    assert not [a for a in run["edits"] if a["action"] == "figure_background"]
    assert run["pictures"]["reasons"] == ["s2f1: the background was not plain, so it was kept"]


def test_with_the_setting_off_nothing_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(images, "_mock", _on_white)
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture", **PICTURES)
    run = make(run_id)
    assert not [a for a in run["edits"] if a["action"] == "figure_background"]
    assert "white background" not in next(a for a in run["edits"] if a["action"] == "figure_image")["prompt"]
