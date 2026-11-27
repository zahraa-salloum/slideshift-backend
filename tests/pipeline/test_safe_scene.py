"""Row R39: the safe scene a failing beat is drawn again with must never fail the stage check itself."""
import pytest

from pipeline import video_render
from pipeline.checks import LayoutChecker
from pipeline.checks.animation import PROBE_JS, check_frames
from pipeline.schemas import Theme

PIXEL = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
         "+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
LONG = ("Healthcare workers must wash their hands before and after every patient contact, after removing "
        "gloves, and after touching any surface near the patient, using soap and water for forty seconds.")
SECTIONS = [
    # the most a section can hold: six items of 200 characters under a long heading
    ({"heading": " ".join(["Infection control in the intensive care unit"] * 4), "items": [LONG] * 6}, []),
    # long lines and two figures: lines first, then each figure alone
    ({"heading": "Wound care", "items": [LONG, "Clean the wound.", "Cover it."]}, ["f1", "f2"]),
    # a figure and nothing else
    ({"heading": "Chest X-ray"}, ["f1"]),
    # no section: the chapter opening
    (None, []),
    # a cut equation is left out, a whole one is drawn
    ({"heading": "Roots", "items": ["√ ab = √", "√ab = √a × √b", "6² = 6 × 6 = 36"]}, []),
    # code lines and a table
    ({"heading": "Loops", "items": ["for i in range(10):", "    total = total + i", "print(total)"],
      "rows": [["Dose", "Age"], ["5 mg", "Child"], ["10 mg", "Adult"]]}, []),
]


def _texts(section):
    if not section:
        return ["Chapter"]
    return ([section["heading"]] + list(section.get("items") or [])
            + [" · ".join(row) for row in section.get("rows") or []])


def test_a_cut_equation_is_never_in_the_safe_scene():
    code = video_render.safe_code(SECTIONS[4][0], "Powers", [])
    drawn = code.encode().decode("unicode_escape")
    assert '"√ ab = √"' not in drawn
    assert '"√ab = √a × √b", "6² = 6 × 6 = 36"' in drawn


def test_the_safe_scene_never_overlaps_clips_or_goes_blank_in_a_real_browser():
    theme = Theme()
    codes = {n: video_render.safe_code(section, "Chapter", figs) for n, (section, figs) in enumerate(SECTIONS, start=1)}
    # A short beat and a long one: pages follow each other within the beat either way.
    media = [{"audio": b"", "extension": "wav", "voice": seconds, "marks": {}, "cues": []}
             for seconds in (3.0, 14.0, 4.0, 2.0, 5.0, 6.0)]
    page = video_render.page("Chapter", theme, media, {}, codes, {"f1": PIXEL, "f2": PIXEL}, [], capture=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        probe = browser.probe_page(page, PROBE_JS, [len(media)])
    assert not probe["errors"], probe["errors"]
    source = [text for section, _ in SECTIONS for text in _texts(section)]
    found = check_frames(probe, set(range(len(media))), source, .8, video_render.allowed_colors(theme), coded=set())
    assert found == {n: [] for n in range(len(media))}
    # Every line of the long section is shown at some point: pages, not cut text.
    shown = {o["text"] for f in probe["frames"] if f["beat"] == 0 for o in f["objects"] if o.get("text")}
    assert any("forty seconds." in text for text in shown)
