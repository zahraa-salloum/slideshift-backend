"""Row 350: a figure cut badly could only be made smaller. The crop box sat inside the cut picture, so
a cut missing part of a diagram, its labels or the right area could not be fixed. The lecturer now
draws a box on the original slide and that part becomes a new version, shown at once, not AI."""
import pymupdf
import pytest

from app.services import editor_figures
from pipeline import config, edits, pipeline

from .test_edits import DECK, finished_run, page


def _deck_pdf() -> None:
    doc = pymupdf.open()
    for _ in range(3):
        page_ = doc.new_page(width=720, height=405)
        page_.draw_rect(pymupdf.Rect(360, 200, 720, 405), color=(1, 0, 0), fill=(1, 0, 0))
    doc.save(config.DECKS_DIR / DECK.id / "converted.pdf")


def test_the_lecturer_cuts_a_figure_again_from_the_slide(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture")
    _deck_pdf()
    run = edits.add(run_id, {"action": "figure_cut", "figure": "s2f1", "box": [0.5, 0.5, 1, 1], "repeat": 1})
    made = next(a for a in run["edits"] if a["action"] == "figure_image")
    assert made["cut"] is True and made["cost"] == 0 and made["box"] == [0.5, 0.5, 1.0, 1.0]
    cut = pymupdf.Pixmap(str(pipeline._run_dir(run_id) / edits.IMAGES_DIR / made["image"]))
    assert cut.width > 300 and abs(cut.width / cut.height - 360 / 202.5) < 0.05
    assert cut.pixel(cut.width // 2, cut.height // 2) == (255, 0, 0)        # the red part of the slide
    html = page(run_id, 2)
    assert 'data-figure="s2f1"' in html and 'class="ai-image"' not in html          # shown, and not called AI
    notes = next(r for r in run["results"] if r["slide"] == 2)["edit_notes"]
    assert "Figure s2f1 cut from the slide by the lecturer." in notes
    figures, _ = editor_figures.figure_state(run)
    figure = next(f for f in figures if f.id == "s2f1")
    assert figure.status == "picture" and figure.can_cut
    assert [(v.label, v.on_page, v.cut) for v in figure.versions if v.key.startswith("image:")] == [("Cut", True, True)]
    # The cut can be cropped like any picture, and undo puts the old picture back.
    edits.add(run_id, {"action": "figure_crop", "figure": "s2f1", "version": f"image:{made['image']}",
                       "box": [0, 0, 0.5, 1], "repeat": 1})
    edits.undo(run_id, 1)
    run = edits.undo(run_id, 1)
    assert 'data-figure="s2f1"' in page(run_id, 2)


def test_a_cut_too_small_or_from_a_creative_run_is_refused(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture")
    _deck_pdf()
    with pytest.raises(edits.EditError, match="too small"):
        edits.add(run_id, {"action": "figure_cut", "figure": "s2f1", "box": [0.5, 0.5, 0.51, 1], "repeat": 1})
    with pytest.raises(edits.EditError, match="no original slide"):
        edits.add(run_id, {"action": "figure_cut", "figure": "s9f9", "box": [0, 0, 1, 1], "repeat": 1})
    run = pipeline.get_run(run_id)
    run["creative"] = {"lines": []}
    pipeline._save(run)
    with pytest.raises(edits.EditError, match="Creative slides"):
        edits.add(run_id, {"action": "figure_cut", "figure": "s2f1", "box": [0, 0, 1, 1], "repeat": 1})
