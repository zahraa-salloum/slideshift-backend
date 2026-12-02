"""Row 437: on run 26dd6d467503 (ch03S.pdf, a fresh deck) three of the six failed slides were drawn
right. The page reads a power or an index written as MathML (2 to the 32, C sub i) joined, "232" or
"Ci", as it reads a superscript (row 178), but the slide's "2^32" and "C_i" were read as two words,
so the text checks said 232 was made up and "2^32" was lost. A power or an index typed with ^ or _
is now read joined too."""

from pipeline.checks.text_source import check_text, tokens, visible_segments


def _math(inner: str) -> str:
    return f'<span class="math-eq"><math display="block"><mrow>{inner}</mrow></math></span>'


POWER = _math("<msup><mn>2</mn><mrow><mn>32</mn></mrow></msup>")
INDEX = _math("<msub><mi>C</mi><mi>i</mi></msub>")


def _checks(html: str, source: list[str]) -> dict:
    return {check["name"]: check for check in check_text(html, source, 0.6, [])}


def test_a_power_and_an_index_typed_on_the_slide_read_as_the_page_draws_them():
    page = " ".join(segment for segment, _ in visible_segments(f"<h1>{POWER} codewords</h1><p>half {INDEX}</p>"))
    assert tokens(page) == tokens("2^32 codewords half C_i")
    assert tokens("Ignore every 8^{th} bit") == ["ignore", "every", "8th", "bit"]
    assert tokens("snake_case") == ["snake", "case"]       # a word joined by _ is not an index


def test_a_slide_drawn_right_with_powers_and_indexes_passes():
    # Slide 6 of run 26dd6d467503, as the model wrote it.
    source = ["2^32 codewords", "First codeword →any of (2^32) different codewords", "Second codeword →(2^32) – 1"]
    html = (f"<h1>{POWER} codewords</h1><p>First codeword →any of ({POWER}) different codewords</p>"
            f"<ul><li>Second codeword →({POWER}) – 1</li></ul>")
    checks = _checks(html, source)
    assert checks["added_text"]["status"] != "fail", checks["added_text"]["findings"]
    assert checks["lost_text"]["status"] != "fail", checks["lost_text"]["findings"]
    # Slide 26: "Divide key into two halves C_i and D_i".
    halves = _math("<msub><mi>D</mi><mi>i</mi></msub>")
    checks = _checks(f"<ul><li>Divide key into two halves {INDEX} and {halves}</li></ul>",
                     ["Divide key into two halves C_i and D_i"])
    assert checks["added_text"]["status"] != "fail" and checks["lost_text"]["status"] != "fail"


def test_a_wrong_power_still_fails():
    # 2^31 where the slide says 2^32: the number is checked as before.
    wrong = _math("<msup><mn>2</mn><mrow><mn>31</mn></mrow></msup>")
    checks = _checks(f"<h1>{wrong} codewords</h1>", ["2^32 codewords"])
    assert checks["added_text"]["status"] == "fail" or checks["lost_text"]["status"] == "fail"


def test_a_power_typed_on_the_slide_matches_the_same_power_drawn_as_maths():
    # Slide 35: the slide types "2⁵⁶" with superscript digits, the page draws 2 to the 56 as MathML.
    power = _math("<msup><mn>2</mn><mn>56</mn></msup><mo>=</mo><mn>7.2</mn>")
    checks = _checks(f"<ul><li>56-bit keys have {power} x 10¹⁶ values</li></ul>",
                     ["56-bit keys have 2⁵⁶ = 7.2 x 10¹⁶ values"])
    assert checks["added_text"]["status"] != "fail", checks["added_text"]["findings"]
    assert checks["lost_text"]["status"] != "fail", checks["lost_text"]["findings"]
