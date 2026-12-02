"""The board of a worked example (board_math, illustrated_video): equations written as maths, a capacitor the
step opens crossed out on the figure, badges kept off the figure's labels."""
from pipeline import board_math, illustrated_video


def test_book_equations_become_maths():
    latex = board_math.to_latex("Vth = (R2 / (R1 + R2)) * Vcc = (2.7k / (27k + 2.7k)) * 15V = 1.36V")
    assert latex.startswith(r"V_{th} = \frac{R_{2}}{R_{1} + R_{2}}") and r"\cdot" in latex and r"\mathrm{V}" in latex
    assert r"V_{OUT(DC)}" in board_math.to_latex("VOUT(DC) = (Vcc - VRC) = 8.5V")
    assert r"\frac{\beta}{\beta + 1}" in board_math.to_latex("IC = (β / (β + 1)) * IE = 0.65mA")
    assert r"\sin(2\pi ft)" in board_math.to_latex("vOUT = 8.5 - 4.81 sin(2πft)")
    for line in ("IE = VE / RE = 0.66V / 1kΩ = 0.66mA", "Rth = R1 || R2 = 2.7kΩ || 27kΩ = 2.45kΩ", "gm = 0.65mA / 26mV = 25mA/V"):
        assert board_math.mathml(line) and "<math" in board_math.mathml(line), line


def test_only_the_step_that_opens_the_capacitor_crosses_it_out():
    labels = {"C1": (0.4, 0.5), "R1": (0.5, 0.3), "__aspect__": (2.0, 2.0)}
    opened = illustrated_video.opened_parts("Treat the capacitor as an open-circuit for DC", labels)
    assert [o["name"] for o in opened] == ["C1"]
    assert illustrated_video.opened_parts("Find the Thevenin voltage of the divider", labels) == []


def test_the_scene_carries_maths_marks_and_the_labels_to_keep_clear():
    code = illustrated_video.annotated_figure_scene("DC", "s1f1", False, [], [{"equation": "VE = VB - VBE = 0.66V"}], [],
                                                    aspect=2.0, opens=[{"x": .4, "y": .5, "name": "C1"}],
                                                    avoid=[{"x": .5, "y": .3}])
    assert 'u003cmath' in code and '<math' not in code and '"opens": [{"x": 0.4' in code and '"avoid": [{"x": 0.5' in code      # MathML escaped inside the script


def test_any_notation_of_a_derivation_reaches_the_board():
    found = illustrated_video.book_equations(["(1) i_B = i_C/β = 1/β ( I_C,DC + I_C/V_T v_be,AC )",
                                              "rπ = vbe / ib (5.92), (3)", "then v_e = −v_be and"])
    assert [e["equation"] for e in found] == ["i_B = i_C/β = 1/β ( I_C,DC + I_C/V_T v_be,AC )", "rπ = vbe / ib"]
    assert found[0]["step"] == 1
    assert board_math.to_latex("rπ = β / gm") .startswith(r"r_{\pi") and "I_{C,DC}" in board_math.to_latex("I_C,DC + 1")


def test_a_page_footer_is_never_a_point():
    from pipeline import video_render
    assert video_render._items({"items": ["Page 1 of 9", "re is the emitter resistance", "3/9"]}) == ["re is the emitter resistance"]


def test_a_crop_grows_where_a_drawing_is_cut_and_never_shows_half_a_line_of_text(tmp_path):
    import pymupdf
    from pipeline import video
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=400)
    page.draw_rect(pymupdf.Rect(100, 100, 300, 250), color=(0, 0, 0), width=2)     # a drawing
    page.insert_text((60, 95), "signal equivalent circuit above", fontsize=11)   # text just above it
    box, uri = video.refine_crop(page, [150, 90, 300, 260])                        # cut on the left, through the text
    assert box[0] <= 100 and box[1] >= 95 and uri.startswith("data:image/png;base64,")


def test_the_words_after_a_formula_are_not_maths():
    found = illustrated_video.plain_equations("i_c = g_m v_be as required by the hybrid-π model")
    assert found == ["i_c = g_m v_be"]


def test_logarithms_and_powers_are_maths_not_names():
    # The logarithms sheet: "log_{b(x)}" was drawn for log_b(x), 2³ stayed a character, ln(20) was an equation number.
    assert board_math.to_latex("log_b(x) = y ⟺ b^y = x") == r"{\log_{b}(x)} = y  \iff  b^y = x"
    assert board_math.to_latex("log_{10}(100) = 2").startswith(r"{\log_{10}(100)}")
    assert board_math.to_latex("5⁻² = 1/25") == r"5^{-2} = \frac{1}{25}"
    assert r"\frac{{\ln(20)}}{{\ln(3)}}" in board_math.to_latex("x = ln(20) / ln(3) ≈ 2.727")
    page = board_math.inline_html("Example 1: log_2(8) = 3 because 2³ = 8 (b > 0, b ≠ 1).")
    assert page.count('class="math-eq') == 4 and page.endswith("</span>).")
    assert "_" not in board_math.inline_html("Binary Logarithm ( log_2 x ): Uses base 2.").split("<math")[0]
    row = board_math.inline_html("Product Rule | log_b(M · N) = log_b(M) + log_b(N)")
    assert row.startswith("Product Rule | <span")


def test_a_formula_keeps_time_arguments_outside_subscripts():
    formula = "V_C(t) = V_s (1 - exp(-t / (R C)))"
    result = board_math.to_latex(formula)
    assert "V_{C}(t)" in result
    assert "V_{C(t)}" not in result
    net_tex = board_math.to_latex("VOUT(NET) = VOUT(DC) + VOUT(AC)")
    assert "V_{OUT(NET)}" in net_tex
    assert "V_{OUT(DC)}" in net_tex
    assert "V_{OUT(AC)}" in net_tex
    assert "V_{OUT}(t)" in board_math.to_latex("VOUT(t) = VOUT(DC) + v_ac(t)")
