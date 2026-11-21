"""Run 0a522cfc8265 (Chapter 2, EECE455/632, ch02.pdf, slides mode, 48 slides).

Row 268: slide 2's "private- key", broken over two lines, failed No lost text though the slide said
"private-key"; slide 23 lost its three bullets because the table layout had no place for them.
Row 269: slide 16's 25 short lines ran off the slide even at 70% text.
"""
from pipeline.checks.text_source import check_text
from pipeline.render import render_slide
from pipeline.schemas import SlideSpec, Theme, mend_broken_words


def test_a_word_broken_after_its_hyphen_matches_the_hyphenated_word():
    source = [mend_broken_words("All classical encryption algorithms are private- key")]
    added, lost = check_text("<p>All classical encryption algorithms are private-key</p>", source, 0.9, [])
    assert lost["status"] == "pass" and added["status"] == "pass"


def test_a_table_slide_shows_its_points_above_the_table():
    spec = SlideSpec(layout="table", title="Playfair Key Matrix",
                     items=["a 5X5 matrix of letters based on a keyword"], text="eg. using the keyword MONARCHY",
                     headers=["M", "O"], rows=[["C", "H"]])
    assert spec.problems(["table"]) == []                               # items are shown, not unused
    html = render_slide(spec, Theme(), 23, 48)
    assert html.index("a 5X5 matrix") < html.index("<table")


def test_a_long_list_of_short_lines_is_shown_in_two_columns():
    lines = [f"{n} oggv og chvgt vjg vqic rctva" for n in range(1, 26)]
    html = render_slide(SlideSpec(layout="bullets", title="Caesar", items=lines), Theme(), 16, 48)
    assert '<ul class="two">' in html
    long = ["a long bullet that has far more than forty characters in it, a sentence"] * 14
    assert '<ul class="two">' not in render_slide(SlideSpec(layout="bullets", title="x", items=long), Theme(), 1, 2)


def _matrix_page(path):
    """Like ch02 slide 28: a sentence, then "K = [matrix]" written as text, its brackets built of pieces."""
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=540)
    writer = pymupdf.TextWriter(page.rect)
    font = pymupdf.Font("helv")
    writer.append((60, 100), "For example, consider the plaintext paymoremoney and the key", font=font, fontsize=18)
    writer.append((60, 200), "K =", font=font, fontsize=20)
    for row, (left, cells, right) in enumerate((("⎡", "17  17  5", "⎤"), ("⎢", "21  18  21", "⎥"),
                                                ("⎣", "2  2  19", "⎦"))):
        y = 180 + 22 * row
        writer.append((100, y), left, font=font, fontsize=20)
        writer.append((115, y), cells, font=font, fontsize=20)
        writer.append((215, y), right, font=font, fontsize=20)
    writer.append((60, 400), "We end up with the ciphertext", font=font, fontsize=18)
    writer.write_text(page)
    doc.save(path)


def test_a_matrix_written_as_text_with_bracket_pieces_is_one_equation(tmp_path):
    """Row 270, slide 28: the Hill cipher's matrices were 40 loose lines of text ("K", "13 12 11", "mod")."""
    import pymupdf

    from pipeline import figures
    _matrix_page(tmp_path / "m.pdf")
    with pymupdf.open(tmp_path / "m.pdf") as doc:
        (area, labels, strays), = figures.bracket_equations(doc[0])
    assert 50 < area.x0 < 70 and area.x1 < 260 and 150 < area.y0 and area.y1 < 240   # K = [...] only
    assert "17  17  5" in labels and "K =" in labels
    assert not any("paymoremoney" in label or "ciphertext" in label for label in labels)
    with pymupdf.open() as empty:
        page = empty.new_page()
        page.insert_text((60, 100), "K = 17 mod 26", fontsize=20)          # no brackets: not an equation figure
        assert figures.bracket_equations(page) == []
