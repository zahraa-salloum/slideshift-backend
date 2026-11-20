"""Row 248: pictures on slides vary in place, have a size the lecturer chooses, and any slide with
room can get a new AI picture.

1. Every picture sat on the right of its slide, slide after slide.
2. A picture could be cropped but not made smaller.
3. Only creative slides planned with a picture could get an AI picture; other slides could not.
"""
import pytest

from pipeline import config, edits, pipeline
from pipeline.render import picture_place
from pipeline.schemas import SlideSpec

from .test_edits import finished_run, page

TALL = {"src": "data:image/png;base64,", "alt": "", "width": 300, "height": 400}


def test_code_puts_pictures_right_and_left_in_turn_and_wide_ones_below():
    spec = SlideSpec(layout="bullets", title="Topic", items=["One point"], figures=["s1f1"])
    assert picture_place(spec, {"s1f1": TALL}, 3) == "right"
    assert picture_place(spec, {"s1f1": TALL}, 4) == "left"
    wide = {**TALL, "width": 1200, "height": 300}
    assert picture_place(spec, {"s1f1": wide}, 4) == "below"
    assert picture_place(spec, {"s1f1": {**TALL, "place": "below"}}, 3) == "below"
    figure = spec.model_copy(update={"layout": "figure"})
    assert picture_place(figure, {"s1f1": {**TALL, "place": "left"}}, 3) == "below"


def test_the_lecturer_sizes_and_places_a_picture(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture")
    edits.add(run_id, {"action": "figure_size", "figure": "s2f1", "size": "small", "repeat": 1})
    run = edits.add(run_id, {"action": "figure_place", "figure": "s2f1", "place": "left", "repeat": 1})
    html = page(run_id, 2)
    assert 'data-figure="s2f1" data-size="small"' in html and 'class="withfig left"' in html
    notes = next(r for r in run["results"] if r["slide"] == 2)["edit_notes"]
    assert "Figure s2f1: size small, place left, chosen by the lecturer." in notes
    # Large and auto are the defaults again.
    edits.add(run_id, {"action": "figure_size", "figure": "s2f1", "size": "large", "repeat": 1})
    assert 'data-figure="s2f1">' in page(run_id, 2)
    with pytest.raises(edits.EditError, match="small, medium, large"):
        edits.add(run_id, {"action": "figure_size", "figure": "s2f1", "size": "huge", "repeat": 1})


NEW = {"action": "figure_image", "figure": "s3a1", "repeat": 1, "provider": "mock", "model": "mock-image",
       "prompt": "A server room"}


def test_a_slide_with_room_gets_a_new_ai_picture_place(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    run = edits.add(run_id, NEW)
    assert run["picture_places"] == [{"slide": 3, "figure": "s3a1"}]
    made = run["edits"][-1]
    assert made["slot"] is True and made["figure"] == "s3a1"
    assert 'data-figure="s3a1"' not in page(run_id, 3)          # nothing on the page until chosen
    edits.add(run_id, {"action": "figure", "figure": "s3a1", "choice": "image", "image": made["image"], "repeat": 1})
    assert 'data-figure="s3a1"' in page(run_id, 3)


def test_a_crowded_slide_is_refused_before_the_image_model_is_asked(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    crowded = {"html": "<div></div>", "checks": [{"name": "layout", "status": "fail",
                                                  "summary": "Text overflows the slide", "findings": []}]}
    monkeypatch.setattr(pipeline, "evaluate", lambda *args, **kwargs: crowded)
    monkeypatch.setattr(edits.images, "generate", lambda *a, **k: pytest.fail("the image model was asked"))
    with pytest.raises(edits.EditError, match="too crowded for a picture: text overflows the slide"):
        edits.add(run_id, NEW)
    assert not pipeline.get_run(run_id).get("picture_places")


def test_a_cover_gets_no_new_picture_place(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    run = pipeline.get_run(run_id)
    run["results"][2]["spec"]["layout"] = "title"
    pipeline._save(run)
    with pytest.raises(edits.EditError, match="cover or a quiz"):
        edits.add(run_id, NEW)
    assert (config.RUNS_DIR / run_id).exists()


def test_a_lecture_screen_with_room_gets_a_new_ai_picture(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="lesson")
    section = pipeline.get_run(run_id)["results"][0]["spec"]["sections"][1]["id"]
    with pytest.raises(edits.EditError, match="Name the screen"):
        edits.add(run_id, {**NEW, "figure": "s2a1"})
    run = edits.add(run_id, {**NEW, "figure": "s2a1", "section": section})
    assert run["picture_places"] == [{"slide": 2, "figure": "s2a1", "section": section}]
    made = run["edits"][-1]
    run = edits.add(run_id, {"action": "figure", "figure": "s2a1", "choice": "image", "image": made["image"],
                             "repeat": 1})
    assert 'data-figure="s2a1"' in page(run_id)
    shown = next(s for s in run["results"][0]["spec"]["sections"] if s["id"] == section)
    assert "s2a1" in shown["figures"]


def test_the_editor_is_told_where_auto_put_the_picture(tmp_path, monkeypatch):
    """Row 252: the size and place buttons showed no choice, and Auto did not say where it was."""
    from app.services.editor_figures import shown_place
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture")
    assert shown_place(pipeline.get_run(run_id), "s2f1", 2) in ("right", "left", "below")
    edits.add(run_id, {"action": "figure_place", "figure": "s2f1", "place": "left", "repeat": 1})
    assert shown_place(pipeline.get_run(run_id), "s2f1", 2) == "left"
    assert shown_place(pipeline.get_run(run_id), "s2f1", 3) == ""


def test_a_smaller_picture_takes_less_room_and_gives_it_to_the_text(tmp_path, monkeypatch):
    """Row 254: Small was a picture drawn smaller inside its full size frame, so its column stayed as
    wide and the AI image label stayed at the old corner. Now the picture column itself shrinks."""
    from pipeline.checks import LayoutChecker
    from pipeline.render import render_slide
    from pipeline.schemas import Theme
    spec = SlideSpec(layout="bullets", title="Embedded", items=["One point", "Another point"], figures=["s5f1"])
    import base64
    import io

    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGB", (600, 400), (200, 60, 60)).save(buffer, format="PNG")
    png = base64.b64encode(buffer.getvalue()).decode("ascii")
    picture = {"src": "data:image/png;base64," + png, "alt": "", "width": 600, "height": 400}
    widths = {}
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip("no browser")
        for size in ("large", "medium", "small"):
            html = render_slide(spec, Theme(), 3, 25, figures={"s5f1": {**picture, "size": size}})
            browser._page.set_content(html)
            widths[size] = browser._page.evaluate("document.querySelector('.fig img').getBoundingClientRect().width")
    assert widths["large"] > widths["medium"] > widths["small"] > 100


def test_a_picture_edit_builds_only_its_slide_and_matches_a_full_rebuild(tmp_path, monkeypatch):
    """Row 255: every edit built and checked all slides again, 8 s on a 25 slide deck, for a
    change to one picture. Now only the slides showing it are built, with the same result."""
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture")
    built: list[int] = []
    evaluate = pipeline.evaluate
    monkeypatch.setattr(pipeline, "evaluate", lambda chunk, slide, *a, **k: built.append(slide.number)
                        or evaluate(chunk, slide, *a, **k))
    run = edits.add(run_id, {"action": "figure_size", "figure": "s2f1", "size": "small", "repeat": 1})
    assert built == [2]
    targeted = {r["slide"]: (r["status"], r["checks"], r.get("edit_notes", [])) for r in run["results"]}
    pages = {n: page(run_id, n) for n in (1, 2, 3, 4)}
    edits._rebuild(run, 1)
    assert {r["slide"]: (r["status"], r["checks"], r.get("edit_notes", [])) for r in run["results"]} == targeted
    assert {n: page(run_id, n) for n in (1, 2, 3, 4)} == pages
    built.clear()
    edits.undo(run_id, 1)
    # The only edit undone: slide 2 gets its saved first page back, nothing is built at all.
    assert built == [] and 'data-figure="s2f1" data-size' not in page(run_id, 2)


def test_deleting_a_slide_still_builds_every_slide(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    assert edits.touched(pipeline.get_run(run_id), {"action": "delete_slide", "slide": 2, "repeat": 1}) is None
    assert edits.touched(pipeline.get_run(run_id), {"action": "text", "slide": 3, "repeat": 1}) == {3}
