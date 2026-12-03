"""The check and reader faults of the evaluation's error analysis (EVALUATION_PLAN.md, deck D1,
cryptography): right pages that failed the text check in every repeat."""

from pipeline import board_math
from pipeline.checks.closeness import numbers
from pipeline.checks.text_source import check_text
from pipeline.schemas import SlideElement, SlideIR, join_raised_lines


def _check(source: list[str], title: str, line: str) -> dict:
    html = f"<html><body><h1>{title}</h1><p>{board_math.inline_html(line)}</p></body></html>"
    return {c["name"]: c["status"] for c in check_text(html, join_raised_lines(source), 1.0, [])}


def test_a_coordinate_pair_is_two_numbers_not_a_thousands_number():
    """D1 slides 30 to 36: "(20,20)" was read as 2020, so a page spacing it "( 20 , 20 )" failed."""
    assert numbers("(20,20)") == ["20", "20"]
    assert numbers("1,500 and 1,234,567 and 3.14") == ["1500", "1234567", "3.14"]
    assert _check(
        ["Points", "The point (20,20) is on E(23)"], "Points", "The point ( 20 , 20 ) is on E(23)"
    ) == {"added_text": "pass", "lost_text": "pass"}


def test_mod_is_drawn_as_one_operator():
    """D1: "mod 5" as maths was drawn as the letters m, o, d, and the page read "53mod7"."""
    assert "<mo>mod</mo>" in board_math.inline_html("K = 5^3 mod 7")
    assert _check(["Reduce", "K = 5^3 mod 7"], "Reduce", "K = 5^3 mod 7") == {
        "added_text": "pass",
        "lost_text": "pass",
    }


def test_a_power_the_pdf_put_on_its_own_line_is_joined_to_its_base():
    """D1 slides 19, 20, 47, 48: the PDF gives "y_A=3" then "⁹⁷mod 353 = 40"; the slide's 3 to the
    97 was lost."""
    assert join_raised_lines(["y_A=3", "⁹⁷mod 353 = 40", "next"]) == [
        "y_A=3⁹⁷ mod 353 = 40",
        "next",
    ]
    slide = SlideIR(
        number=1,
        title="Example",
        elements=[
            SlideElement(id="e1", kind="text", text="y_A=3"),
            SlideElement(id="e2", kind="text", text="⁹⁷mod 353 = 40"),
        ],
    )
    assert slide.source_texts(False) == ["y_A=3⁹⁷ mod 353 = 40"]
    assert _check(
        ["Diffie-Hellman example", "y_A=3", "⁹⁷mod 353 = 40"],
        "Diffie-Hellman example",
        "y_A = 3^97 mod 353 = 40",
    ) == {"added_text": "pass", "lost_text": "pass"}


def test_a_power_after_a_space_still_belongs_to_its_number():
    """D1 slide 48, recheck of the saved pages: the page wrote "10 ⁵mod 19 = 3", the power still
    raised, and the check read 10 and 5 where the source reads 10 to the 5 (105) (row 457)."""
    assert numbers("y_A=10 ⁵mod 19 = 3") == numbers("y_A=10⁵ mod 19 = 3") == ["105", "19", "3"]
    assert numbers("11 ⁵mod 19") == ["115", "19"]
    # A plain number after a space is still its own number.
    assert numbers("10 5 mod 19") == ["10", "5", "19"]
    html = "<html><body><h1>ElGamal</h1><p>A computes y_A=10 ⁵mod 19 = 3</p></body></html>"
    found = {
        c["name"]: c["status"]
        for c in check_text(
            html, join_raised_lines(["ElGamal", "A computes y_A=10", "⁵mod 19 = 3"]), 1.0, []
        )
    }
    assert found["lost_text"] == "pass"


def test_the_recheck_failures_that_are_real_page_errors_still_fail():
    """The recheck's other new failures are right: the model's page was wrong, and the old comma
    rule and the split source hid it (row 457). D1 slide 38: the model wrote "j=01" for the deck's
    "j=0,1"."""
    found = _check(
        ["Embedding", "x = mk + j with j=0,1, … k-1"], "Embedding", "x = mk + j with j=01, … k-1"
    )
    assert "fail" in found.values()
