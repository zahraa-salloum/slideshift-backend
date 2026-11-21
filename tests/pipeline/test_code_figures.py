"""Row 264 (EECE 490 C3 - Exploratory Data Analysis): about 40 of 157 slides show code as editor or
notebook screenshots. The model can now rebuild such a picture as code: a panel with numbered lines
and syntax colours, its printed output under it, Copy code, exported as text. OCR reads the same
picture, and the code counts as checked when nearly every line is found in that reading."""
import json

import pytest

from pipeline import diagram_render, diagrams
from pipeline.checks import LayoutChecker

CELL = {"kind": "code", "language": "python",
        "code": "# Data size\nnum_features = titanic_df.shape[1]\n"
                "print(f\"Number of features: {num_features}\")",
        "output": "Number of features: 12"}
OCR = ["# Data size", "num_features = titanic_df.shape[1]", "print(f\"Number of features: {num_features}\")",
       "Number of features: 12"]


def spec():
    found, problems = diagrams.parse_reply(json.dumps(CELL), diagrams.KINDS)
    assert not problems
    return found


def test_a_code_screenshot_is_drawn_as_a_code_panel_with_its_output():
    html = diagram_render.render(spec(), "s23f1", None, False)
    assert 'data-kind="code"' in html
    assert html.count('class="cb-l"') == 3
    assert '<span class="cb-c"># Data size</span>' in html          # a comment, coloured as one
    assert '<pre class="cb-out">Number of features: 12</pre>' in html
    assert "Copy code" in html and diagram_render.fits_fixed_slide(spec())


def test_code_counts_as_checked_when_ocr_reads_the_same_lines():
    assert diagrams.check_code(spec(), OCR) == ("verified", [])
    # Small OCR differences (curly quotes, spaces) still match.
    assert diagrams.check_code(spec(), [line.replace('"', "”").replace(" = ", "=") for line in OCR])[0] == "verified"
    status, missing = diagrams.check_code(spec(), OCR[:1])
    assert status == "unverified" and "num_features = titanic_df.shape[1]" in missing
    assert diagrams.check_code(spec(), []) == ("unverified", [])


def test_the_prompt_asks_for_code_only_when_code_is_allowed():
    assert '"code"' in diagrams.system_prompt(diagrams.KINDS) and "program code" in diagrams.system_prompt(["code"])
    assert "program code" not in diagrams.system_prompt(["bar_chart"])
    long = diagrams.parse_reply(json.dumps({**CELL, "code": "x = 1\n" * 40}), diagrams.KINDS)[0]
    assert not diagram_render.fits_fixed_slide(long)


@pytest.fixture(scope="module")
def browser():
    with LayoutChecker() as checker:
        if not checker.available:
            pytest.skip(checker.reason)
        yield checker


def test_a_code_panel_exports_to_powerpoint_as_text(browser):
    """In PowerPoint the code is text that can be copied, not a picture of the panel."""
    from pipeline.render import render_slide
    from pipeline.schemas import SlideSpec, Theme

    from .test_pptx_export import _deck, _texts
    figure = {"src": "data:image/png;base64,", "alt": "", "width": 10, "height": 10,
              "diagram": diagram_render.render(spec(), "s23f1", None, True)}
    page = render_slide(SlideSpec(layout="figure", title="Data size", figures=["s23f1"]), Theme(), 23, 157,
                        figures={"s23f1": figure})
    slide = _deck(browser, [page]).slides[0]
    words = " ".join(_texts(slide))
    assert "num_features = titanic_df.shape[1]" in words and "Number of features: 12" in words
    assert "Copy code" not in words
    assert not any(shape.shape_type == 13 for shape in slide.shapes)        # no picture of the panel
