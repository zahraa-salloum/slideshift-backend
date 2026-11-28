"""Animate a figure (the figure editor): code makes a looping GIF of one picture of a figure, its parts
shown one by one in the theme's accent colour. It is a version to choose, not AI, and a PDF prints the
whole figure. Prototype: slideshift-lab docs/video_reference/prototype_round3 and 4."""
import base64
import io

import pytest
from PIL import Image, ImageDraw

from app.services import editor_figures
from pipeline import animate, config, edits, export

from .test_edits import DECK, finished_run, page

ACCENT = "#E63946"


def _png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _columns(n: int = 3) -> bytes:
    """n coloured cards side by side, joined by a thin line (a timeline): n columns."""
    image = Image.new("RGB", (900, 400), "white")
    draw = ImageDraw.Draw(image)
    colors = [(30, 60, 120), (40, 140, 90), (200, 120, 30), (120, 40, 160)]
    for i in range(n):
        x = 30 + i * (840 // n)
        draw.rectangle((x, 60, x + 840 // n - 40, 360), fill=colors[i % len(colors)])
    draw.line((0, 30, 900, 30), fill=(90, 90, 90), width=2)
    return _png(image)


def _with_figure(tmp_path, monkeypatch) -> str:
    """A finished run whose figure s2f1 is a real picture (three cards), not the test deck's tiny one."""
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture")
    (config.DECKS_DIR / DECK.id / "figures" / "s2f1.png").write_bytes(_columns(3))
    return run_id


def _frames(gif: bytes) -> list[Image.Image]:
    image = Image.open(io.BytesIO(gif))
    frames = []
    for index in range(image.n_frames):
        image.seek(index)
        frames.append(image.convert("RGB"))
    return frames


def test_columns_come_one_by_one_and_the_figure_is_whole_first_and_last():
    made = animate.animate(_columns(3), ACCENT)
    assert made.mode == "columns" and made.parts == 3
    frames = _frames(made.gif)
    # Equal frames in a row are kept once, longer, so a GIF has fewer frames than it plays.
    assert len(frames) >= 12 and made.seconds > 3
    whole = Image.open(io.BytesIO(_columns(3))).convert("RGB").resize(frames[0].size)
    # A PDF, a print or a thumbnail shows one frame: it must be the whole figure, never a dimmed one.
    for frame in (frames[0], frames[-1]):
        assert frame.getpixel((150, 200)) == pytest.approx(whole.getpixel((150, 200)), abs=12)
    # Somewhere in between, a part is outlined in the accent colour, and nothing else is added.
    accent = (0xE6, 0x39, 0x46)

    def accent_pixels(frame: Image.Image) -> int:
        return sum(1 for px in frame.get_flattened_data() if all(abs(a - b) < 20 for a, b in zip(px, accent)))

    assert accent_pixels(frames[0]) == 0 and max(accent_pixels(f) for f in frames[::6]) > 200


def test_a_thin_line_across_the_figure_does_not_join_its_columns():
    mode, parts = animate.find_parts(Image.open(io.BytesIO(_columns(4))).convert("RGB"), (255, 255, 255))
    assert mode == "columns" and len(parts) == 4
    # Each part reaches the middle of the gap to its neighbour, so a card's edge is inside its part.
    assert parts[0][0] == 0 and parts[-1][2] == 900 and all(a[2] == b[0] for a, b in zip(parts, parts[1:]))


def test_one_picture_with_no_parts_is_revealed_and_a_broken_file_is_refused():
    blob = Image.new("RGB", (500, 400), "white")
    ImageDraw.Draw(blob).ellipse((50, 50, 450, 350), fill=(20, 80, 160))
    assert animate.animate(_png(blob), ACCENT).mode == "reveal"
    with pytest.raises(animate.AnimateError, match="could not be read"):
        animate.animate(b"not a picture", ACCENT)
    with pytest.raises(animate.AnimateError, match="too small"):
        animate.animate(_png(Image.new("RGB", (20, 20), "white")), ACCENT)


def test_a_pdf_prints_an_animation_as_its_whole_figure():
    gif = animate.animate(_columns(3), ACCENT).gif
    html = f'<img src="data:image/gif;base64,{base64.b64encode(gif).decode()}">'
    still = export.still_page(html)
    assert "image/gif" not in still and still.startswith('<img src="data:image/png;base64,')


def test_the_lecturer_animates_a_figure_and_chooses_it(tmp_path, monkeypatch):
    run_id = _with_figure(tmp_path, monkeypatch)
    run = edits.add(run_id, {"action": "figure_animate", "figure": "s2f1", "version": "original", "repeat": 1})
    made = next(a for a in run["edits"] if a["action"] == "figure_image")
    assert made["animated"] is True and made["cost"] == 0 and made["image"].endswith(".gif")
    assert made["model"] == edits.ANIMATE_MODEL and made["source"] == "original"
    # Made, not shown: the page keeps its picture until the lecturer chooses the animation.
    assert "image/gif" not in page(run_id, 2)
    figures, _ = editor_figures.figure_state(run)
    figure = next(f for f in figures if f.id == "s2f1")
    assert figure.can_animate
    assert [(v.label, v.on_page, v.animated) for v in figure.versions if v.animated] == [("Animated", False, True)]
    data, media = editor_figures.figure_file(run, "s2f1", f"image:{made['image']}")
    assert media == "image/gif" and animate.is_animation(data)

    run = edits.add(run_id, {"action": "figure", "figure": "s2f1", "choice": "image", "image": made["image"],
                             "repeat": 1})
    html = page(run_id, 2)
    assert "data:image/gif;base64," in html and 'class="ai-image"' not in html     # moving, and not called AI
    figure = next(f for f in editor_figures.figure_state(run)[0] if f.id == "s2f1")
    assert figure.status == "picture" and [v.on_page for v in figure.versions if v.animated] == [True]
    notes = next(r for r in run["results"] if r["slide"] == 2)["edit_notes"]
    assert any("shown animated" in note for note in notes)
    edits.undo(run_id, 1)
    assert "image/gif" not in page(run_id, 2)


def test_an_animation_is_not_animated_again_and_a_missing_picture_is_refused(tmp_path, monkeypatch):
    run_id = _with_figure(tmp_path, monkeypatch)
    run = edits.add(run_id, {"action": "figure_animate", "figure": "s2f1", "version": "original", "repeat": 1})
    made = next(a for a in run["edits"] if a["action"] == "figure_image")
    with pytest.raises(edits.EditError, match="Name the picture"):
        edits.add(run_id, {"action": "figure_animate", "figure": "s2f1", "version": f"image:{made['image']}",
                           "repeat": 1})
    with pytest.raises(edits.EditError, match="no such picture"):
        edits.add(run_id, {"action": "figure_animate", "figure": "s2f1", "version": "image:s2f1_0123abcd.png",
                           "repeat": 1})
    with pytest.raises(edits.EditError, match="no figure"):
        edits.add(run_id, {"action": "figure_animate", "figure": "s9f9", "version": "original", "repeat": 1})
