"""Run 7403ef9683e2 (EECE 503P C0 V3, slides mode).

Row 344: slide 2's steps had the template's numbered badges, slide 8's did not: the model kept the
slide's own "1.", "2." in the text, and steps with their own numbers drew no badges. Points written as
bullets with their own numbers showed a bullet before "1.".
"""
from pipeline.render import counted_steps
from pipeline.schemas import Paragraph, SlideElement, SlideIR, SlideSpec

from .test_run_e968b3975bea import _run

OBJECTIVES = ["Explain the shift from traditional code to natural language prompting",
              "Describe what makes LLMs powerful", "Identify the key characteristics that make a system agentic"]


def _slide() -> SlideIR:
    return SlideIR(number=8, title="Chapter Objectives", elements=[
        SlideElement(id="s8e1", kind="title", text="Chapter Objectives"),
        SlideElement(id="s8e2", kind="text", text="\n".join(f"{n}. {t}" for n, t in enumerate(OBJECTIVES, 1)),
                     paragraphs=[Paragraph(text=f"{n}. {t}") for n, t in enumerate(OBJECTIVES, 1)])])


def test_numbered_points_become_steps_with_the_badges(tmp_path, monkeypatch):
    import json
    for layout in ("bullets", "steps"):
        reply = json.dumps({"layout": layout, "title": "Chapter Objectives",
                            "items": [f"{n}. {t}" for n, t in enumerate(OBJECTIVES, 1)]})
        entry = _run(tmp_path / layout, monkeypatch, _slide(), reply)
        assert entry["spec"]["layout"] == "steps"
        assert [item["text"] for item in entry["spec"]["items"]] == OBJECTIVES
        page = (tmp_path / layout / "runs" / "a1b2c3d4e5f7" / "s8_r1.html").read_text(encoding="utf-8")
        assert '<ol class="own">' not in page and "<ol>" in page
        checks = {check["name"]: check["status"] for check in entry["checks"]}
        assert checks["lost_text"] == "pass" and checks["added_text"] == "pass", [c["findings"] for c in entry["checks"] if c["status"] != "pass"]


def test_numbers_that_do_not_count_up_stay():
    spec = SlideSpec(layout="bullets", title="T", items=["3. Design", "4. Build"])
    assert counted_steps(spec) is None
    spec = SlideSpec(layout="steps", title="T", items=["1. Design", "Build"])
    assert counted_steps(spec) is None
    assert counted_steps(SlideSpec(layout="bullets", title="T", items=["1) Design", "2) Build"])).items[1].text == "Build"


# Row 345: a deck whose slide background is one picture repeated on every page counted it as a logo;
# blanking the logo's box blanked the whole page, and the Go-back-N picture of CENG415 ch3 slide 39
# was cut out black.
def test_a_repeated_page_background_does_not_blank_the_pictures(tmp_path):
    """On the real deck (data/ is not in git, so it is skipped where the deck is not): a picture made of
    PyMuPDF pages does not reproduce how LibreOffice's PDF keeps the background on its pages."""
    import json
    import shutil
    from pathlib import Path

    import cv2
    import pytest

    from pipeline import config, figures
    from pipeline.schemas import SlideIR

    deck = Path(config.DECKS_DIR) / "f1a63fe091d4"
    if not (deck / "converted.pdf").exists():
        pytest.skip("CENG415 ch3 is not uploaded here")
    shutil.copy(deck / "converted.pdf", tmp_path / "deck.pdf")
    slides = [SlideIR.model_validate(s) for s in json.loads((deck / "deck.json").read_text(encoding="utf-8"))["slides"]]
    for slide in slides:
        slide.figures = []
    figures.extract(tmp_path / "deck.pdf", slides, tmp_path)
    crop = cv2.imread(str(tmp_path / slides[38].figures[0].file))
    assert 60 < crop.mean() < 250, crop.mean()                      # neither blank black nor blank white
