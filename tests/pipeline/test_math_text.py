r"""Row 260 (run 04f345277f23, EENG447 Lecture 2): the model wrote equations as LaTeX and the slides
showed the code ("$x_c(t) = A_c m(t)\cos(2\pi f_c t)$"); the text checks also could not match them to
the plain notation of the source, so real lines were reported as changed."""
from pipeline import pipeline
from pipeline.math_text import plain


def test_latex_becomes_the_plain_notation_of_the_source():
    assert plain(r"A carrier: $x_c(t) = A(t)\cos(2\pi f_c t)$") == "A carrier: x_c(t) = A(t)cos(2π f_c t)"
    assert plain(r"$X_c(f) = \frac{1}{2} A_c M(f + f_c)$") == "X_c(f) = 1/2 A_c M(f + f_c)"
    assert plain(r"Using the identity: 2 \cos^2 x = 1 + \cos 2x") == "Using the identity: 2 cos² x = 1 + cos 2x"
    assert plain(r"$\lambda/2 = 3\times 10^{8}$") == "λ/2 = 3× 10⁸"


def test_text_with_no_latex_is_left_as_it_is():
    for text in ("Costs $5 and $6 today", "x_c(t) = A_c m(t)cos(2πf_c t)", "plain words"):
        assert plain(text) == text


def test_a_slide_reply_with_latex_is_read_as_plain_text_and_the_prompt_asks_for_it():
    reply = '{"layout": "bullets", "title": "DSB", "items": ["$y_D(t) = A_c m(t)$"]}'
    spec, problems = pipeline.parse_template(reply, ["bullets"])
    assert not problems and spec.items[0].text == "y_D(t) = A_c m(t)"
    from pipeline import prompts
    assert "Write equations in plain text" in prompts.SYSTEM_TEMPLATE


def test_an_equation_spaced_differently_from_the_source_is_not_lost_or_added():
    from pipeline.checks.text_source import check_text
    source = ["Using the identity: 2cos²x=1+cos2x", "d(t)= A_cm(t)+ A_cm(t)cos(4πf_ct)"]
    html = ('<div class="slide"><ul><li>Using the identity: 2 cos² x = 1 + cos 2x</li>'
            '<li>d(t) = A_c m(t) + A_c m(t)cos(4πf_ct)</li></ul></div>')
    found = {c["name"]: c for c in check_text(html, source, 0.6, [])}
    assert found["lost_text"]["status"] == "pass" and found["added_text"]["status"] == "pass"
    assert plain(r"$x_c(t) = A_c m(t)\cos(2\pi f_c t + \varphi_0)$") == "x_c(t) = A_c m(t)cos(2π f_c t + φ₀)"
