"""Run f80fdf29bc26 (EECE 503P C1 GenAI, interactive lecture, 185 screens).

Row 355: removing one picture took 3.5 minutes. Every edit builds the lecture again and fits it in up to
four rounds, and each round measured the whole page at three widths (8 seconds each). The rounds need
only the desktop width; phone and tablet are measured once, on the final page.
"""
from pipeline import edits
from pipeline.checks import layout

from pipeline import config

from .test_edits import finished_run, page


def test_a_lecture_edit_measures_phone_and_tablet_once(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="lesson")
    widths: list[int] = []
    measure = layout.LayoutChecker.measure

    def counted(self, html, min_font_px, width=None, *args, **kwargs):
        widths.append(width)
        return measure(self, html, min_font_px, width, *args, **kwargs)

    monkeypatch.setattr(layout.LayoutChecker, "measure", counted)
    monkeypatch.setattr(edits, "LayoutChecker", layout.LayoutChecker)
    run = edits.add(run_id, {"action": "text", "section": "s2", "repeat": 1, "fields": {"heading": "Topic two"}})
    if not widths:
        import pytest
        pytest.skip("no browser")
    assert widths.count(390) == 1 and widths.count(768) == 1 and widths.count(1280) >= 1
    # The fitting rounds measure the desktop alone; phone and tablet come once, at the end.
    assert widths[0] == 1280 and widths[-2:] == [390, 768]
    found = {c["name"]: c for c in run["results"][0]["checks"]}
    assert found["layout"]["status"] in ("pass", "warn"), found["layout"]


# Row 356: of the 8.8 seconds a measure of that lecture took, 8.5 went on loading its 128 pictures
# (55 MB). The layout only needs their size, so the page is measured with blank pictures of that size.
def _png(width: int, height: int) -> str:
    import base64
    import io

    from PIL import Image

    data = io.BytesIO()
    Image.new("RGB", (width, height), (200, 40, 40)).save(data, format="PNG")
    return "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()


def test_pictures_are_measured_as_blanks_of_their_size():
    page = f'<img src="{_png(300, 120)}"><div style="background:url({_png(40, 20)})"></div>'
    light = layout.light_pictures(page)
    assert "data:image/png" not in light and light.count("data:image/svg+xml") == 2
    import base64
    import re

    blanks = [base64.b64decode(found).decode() for found in re.findall(r"svg\+xml;base64,([A-Za-z0-9+/=]+)", light)]
    assert 'width="300" height="120"' in blanks[0] and 'width="40" height="20"' in blanks[1]
    # A picture that can not be read stays as it is.
    assert layout.light_pictures('<img src="data:image/png;base64,AAAA">') == '<img src="data:image/png;base64,AAAA">'


def test_blank_pictures_measure_the_same():
    page = ("<html><body style='margin:0'><div style='width:500px'>"
            f"<img src='{_png(900, 400)}' style='max-width:100%'><p>Under the picture</p>"
            f"<img src='{_png(200, 600)}' style='height:auto;width:50%'></div></body></html>")
    with layout.LayoutChecker() as browser:
        if not browser.available:
            import pytest
            pytest.skip("no browser")
        real, _, _ = browser.measure(page, 14, width=390, free_height=True, probe="() => document.body.scrollHeight")
        light, _, _ = browser.measure(layout.light_pictures(page), 14, width=390, free_height=True,
                                      probe="() => document.body.scrollHeight")
    assert real == light and real["probe"] > 400


def test_a_lecture_edit_loads_no_picture_data(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="lesson", figure="picture")
    pages: list[str] = []
    measure = layout.LayoutChecker.measure

    def seen(self, html, *args, **kwargs):
        pages.append(html)
        return measure(self, html, *args, **kwargs)

    monkeypatch.setattr(layout.LayoutChecker, "measure", seen)
    monkeypatch.setattr(edits, "LayoutChecker", layout.LayoutChecker)
    run = edits.add(run_id, {"action": "text", "section": "s2", "repeat": 1, "fields": {"heading": "Topic two"}})
    if not pages:
        import pytest
        pytest.skip("no browser")
    from pathlib import Path

    from pipeline import pipeline

    saved = (Path(pipeline._run_dir(run_id)) / "s0_r1.html").read_text(encoding="utf-8")
    assert "data:image/png" in saved              # the page the reader gets keeps its pictures
    assert not any("data:image/png" in page for page in pages)
    found = {c["name"]: c for c in run["results"][0]["checks"]}
    assert found["layout"]["status"] in ("pass", "warn"), found["layout"]


# Row 358: after an edit the screen list read the whole page again (55 MB, a second just after it
# was written) only to tell which sections are on which screen. The edit now saves that with it.
def test_the_screen_list_uses_the_screens_saved_by_the_edit(tmp_path, monkeypatch):
    from app.services import editor_service
    from pipeline import pipeline

    run_id = finished_run(tmp_path, monkeypatch, mode="lesson", lesson_layout="slides")
    run = edits.add(run_id, {"action": "text", "section": "s2", "repeat": 1, "fields": {"heading": "Topic two"}})
    saved = run["results"][0]["screens"]
    expected = editor_service.lesson_screens(page(run_id))
    assert editor_service._by_section(saved["sections"]) == expected

    monkeypatch.setattr(editor_service, "_lesson_page", lambda state: (_ for _ in ()).throw(AssertionError("read")))
    assert editor_service._page_screens(pipeline.get_run(run_id)) == expected
    # A page written another way (the original put back) is read again.
    path = config.RUNS_DIR / run_id / "s0_r1.html"
    later = path.stat().st_mtime_ns + 10**9
    import os

    os.utime(path, ns=(later, later))
    monkeypatch.setattr(editor_service, "_lesson_page", lambda state: page(run_id))
    assert editor_service._page_screens(pipeline.get_run(run_id)) == expected


def test_a_lecture_is_measured_without_screenshots(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="lesson")
    shots: list[bool] = []
    measure = layout.LayoutChecker.measure

    def seen(self, html, *args, shoot=True, **kwargs):
        shots.append(shoot)
        return measure(self, html, *args, shoot=shoot, **kwargs)

    monkeypatch.setattr(layout.LayoutChecker, "measure", seen)
    monkeypatch.setattr(edits, "LayoutChecker", layout.LayoutChecker)
    edits.add(run_id, {"action": "text", "section": "s2", "repeat": 1, "fields": {"heading": "Topic two"}})
    if not shots:
        import pytest
        pytest.skip("no browser")
    assert not any(shots)
