"""Template mode is static: every slide shows all of its content, with nothing to click.

A template slide is meant to become a PDF or PowerPoint page, which can not run buttons. In a
template run (ch01 slide 69) the steps layout showed only its first line with Back and Next, so a
printed slide would have lost steps 1 and 2, and the text checks passed anyway because the hidden
steps were still in the page. Lesson pages stay interactive.
"""
import pytest

from pipeline import diagram_render, diagrams, knobs as knob_defs
from pipeline.checks import LayoutChecker
from pipeline.checks.text_source import check_text
from pipeline.render import render_slide
from pipeline.schemas import SlideSpec, Theme

THEME = Theme(primary="#2876DD", accent="#FEE000", background="#FFFFFF", text="#000000")
UI_WORDS = [word.strip() for word in knob_defs.defaults()["ui_text"].split(",")]
STEPS = ["Using this model requires us to:", "Select appropriate gatekeeper functions to identify users",
         "Implement security controls to ensure only authorised users access designated information"]


@pytest.fixture(scope="module")
def browser():
    with LayoutChecker() as checker:
        yield checker


def visible_buttons(browser, html: str) -> list[str]:
    browser.measure(html, 14)
    return browser._page.evaluate("""() => [...document.querySelectorAll('button, input')]
        .filter(b => b.offsetParent !== null && getComputedStyle(b).pointerEvents !== 'none')
        .map(b => b.textContent.trim() || b.tagName)""")


def hidden_text(browser) -> list[str]:
    return browser._page.evaluate("""() => [...document.querySelectorAll('li, p, div')]
        .filter(e => e.textContent.trim() && getComputedStyle(e).visibility === 'hidden')
        .map(e => e.textContent.trim())""")


def test_steps_show_every_step_with_no_buttons(browser):
    html = render_slide(SlideSpec(layout="steps", title="Model for Network Access Security",
                                  items=[{"text": text} for text in STEPS]), THEME, 69, 70)
    assert "<button" not in html and "<script" not in html
    if browser.available:
        assert visible_buttons(browser, html) == [] and hidden_text(browser) == []


def test_a_quiz_shows_its_options_answer_and_explanation_with_no_buttons(browser):
    spec = SlideSpec(layout="quiz", title="Check", question="Which task comes first?",
                     options=["Generate the keys", "Design the algorithm"], answer_index=1,
                     explanation="The algorithm is designed before its keys are generated.")
    html = render_slide(spec, THEME, 3, 9)
    assert "<button" not in html and "<script" not in html
    assert "Design the algorithm" in html and "The algorithm is designed" in html
    added = check_text(html, ["Check", "Which task comes first?", "Generate the keys", "Design the algorithm",
                              "The algorithm is designed before its keys are generated."], 0.8, UI_WORDS)[0]
    assert added["status"] == "pass", added["findings"]           # the "Answer" label is interface text
    if browser.available:
        assert visible_buttons(browser, html) == [] and hidden_text(browser) == []


def test_a_rebuilt_diagram_on_a_template_slide_has_nothing_to_click(browser):
    if not browser.available:
        pytest.skip(browser.reason)
    spec, _ = diagrams.parse_reply('{"kind": "bar_chart", "stacked": true, "categories": ["2023", "2024"], '
                                   '"series": [{"name": "LOW", "values": [1, 2]}, {"name": "HIGH", "values": [3, 4]}]}',
                                   diagrams.KINDS)
    picture = {"src": "data:image/png;base64,iVBORw0KGgo=", "alt": "Trends", "width": 640, "height": 360}
    sources = {"s1f1": {**picture, "diagram": diagram_render.render(spec, "s1f1", picture)}}
    html = render_slide(SlideSpec(layout="figure", title="Trends", figures=["s1f1"]), THEME, 1, 1, figures=sources)
    assert visible_buttons(browser, html) == []
    legend = browser._page.evaluate("() => [...document.querySelectorAll('.dg-key')].map(k => k.offsetParent !== null)")
    assert legend and all(legend)                                  # the series names still show, as a legend


# ------------------------------------------------- numbered items, run 7bc9f5ed83f2
TASKS = [{"text": "There are 4 basic tasks in designing a security service:", "sub": False, "bullet": True},
         {"text": "1. Design a suitable algorithm for the security transformation.", "sub": False, "bullet": False},
         {"text": "2. Generate the secret information (keys) used by the algorithm.", "sub": False, "bullet": False},
         {"text": "3. Develop methods to distribute and share the secret information.", "sub": False, "bullet": False}]


def test_steps_that_carry_their_own_numbers_get_no_second_number(browser):
    """Slides 67 and 69: the lead line took the automatic number 1, then came "1. Design" and "2. Generate"."""
    items = [{"text": p["text"], "bullet": p["bullet"]} for p in TASKS]
    html = render_slide(SlideSpec(layout="steps", title="Designing a Security Service", items=items), THEME, 67, 70)
    if not browser.available:
        pytest.skip(browser.reason)
    browser.measure(html, 14)
    markers = browser._page.evaluate(
        "() => [...document.querySelectorAll('ol > li')].map(li => getComputedStyle(li, '::before').content)")
    assert all(marker in ("none", "normal", '""') for marker in markers), markers


def test_steps_with_no_numbers_of_their_own_are_numbered(browser):
    if not browser.available:
        pytest.skip(browser.reason)
    html = render_slide(SlideSpec(layout="steps", title="Steps", items=[{"text": "Plan"}, {"text": "Build"}]), THEME, 1, 1)
    browser.measure(html, 14)
    markers = browser._page.evaluate(
        "() => [...document.querySelectorAll('ol > li')].map(li => getComputedStyle(li, '::before').content)")
    assert markers == ["counter(step)"] * 2 or all(m not in ("none", "normal") for m in markers), markers


def structure_kinds(items_html: str, outline: list[dict]) -> set[str]:
    from pipeline.checks.structure import check_structure
    return {f["kind"] for f in check_structure(f"<html><body><ul>{items_html}</ul></body></html>", outline)["findings"]}


def test_two_numbered_items_merged_into_one_fail():
    """Slide 55: "2. Single-key ..." and "3. Two-key ..." shown as one item passed the structure check."""
    merged = ("<li>There are 4 basic tasks in designing a security service:</li>"
              '<li class="plain">1. Design a suitable algorithm for the security transformation.</li>'
              '<li class="plain">2. Generate the secret information (keys) used by the algorithm. '
              "3. Develop methods to distribute and share the secret information.</li>")
    assert "merged" in structure_kinds(merged, TASKS)


def test_a_heading_with_its_bullets_written_into_it_fails():
    """Slide 61: "1. Digital signature" and its two bullets came out as one item, dashes and all."""
    outline = [{"text": "1. Digital signature", "sub": False, "bullet": False},
               {"text": "A value computed with a cryptographic algorithm and associated with a data object", "sub": False, "bullet": True},
               {"text": "Typically, the signer of a data object uses the private key to generate the signature", "sub": False, "bullet": True}]
    item = ('<li class="plain">1. Digital signature - A value computed with a cryptographic algorithm and associated '
            "with a data object - Typically, the signer of a data object uses the private key to generate the signature</li>")
    assert "merged" in structure_kinds(item, outline)


def test_each_numbered_item_on_its_own_passes():
    plain = ' class="plain"'
    items = "".join(f"<li{'' if p['bullet'] else plain}>{p['text']}</li>" for p in TASKS)
    assert "merged" not in structure_kinds(items, TASKS)


def test_two_similar_bullets_each_in_its_own_item_pass():
    """Slide 5: every word of the first bullet is also in the second, so the second item looked
    like it held both. A merged item has to be long enough to hold both."""
    outline = [{"text": "Network Security - measures to protect data during their transmission", "sub": False, "bullet": True},
               {"text": "Internet Security - measures to protect data during their transmission over a collection "
                        "of interconnected networks", "sub": False, "bullet": True}]
    items = "".join(f"<li>{p['text']}</li>" for p in outline)
    assert "merged" not in structure_kinds(items, outline)
