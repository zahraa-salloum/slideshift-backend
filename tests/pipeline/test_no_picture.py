"""Row 228: a figure can be left off its slide or screen with the version "No picture"."""
from pipeline import edits, figures
from pipeline.schemas import Figure, SlideIR

SOURCES = {"s4f1": {"src": "data:image/png;base64,AAAA", "alt": "Hosts", "width": 10, "height": 10}}


def test_no_picture_leaves_the_figure_off_the_page_and_the_check_passes():
    updated, notes = edits.figure_choices(SOURCES, [{"action": "figure", "figure": "s4f1", "choice": "none"}])
    assert updated["s4f1"]["hidden"] is True
    assert "left off" in notes[0][1]
    assert figures.figure_html(["s4f1"], updated) == ""
    slide = SlideIR(number=4, figures=[Figure(id="s4f1", file="f.png", width=10, height=10)])
    failed = figures.check_figures([("s4f1", [4])], [slide], html="<p>text</p>")
    assert failed and failed["status"] == "fail"
    passed = figures.check_figures([("s4f1", [4])], [slide], html="<p>text</p>", removed={"s4f1"})
    assert passed and passed["status"] == "pass"


def test_choosing_the_original_again_puts_the_picture_back():
    actions = [{"action": "figure", "figure": "s4f1", "choice": "none"},
               {"action": "figure", "figure": "s4f1", "choice": "original"}]
    updated, _ = edits.figure_choices(SOURCES, actions)
    assert not updated["s4f1"].get("hidden")
    assert "data-figure" in figures.figure_html(["s4f1"], updated)
