"""Row 229: the right answer of a quiz showed white text on a light fill in a lesson template."""
import pytest

from pipeline.checks import LayoutChecker
from pipeline.lesson import LessonPlan
from pipeline.lesson_render import render_lesson
from pipeline.schemas import Theme

PLAN = {"title": "TCP", "sections": [{
    "component": "quiz", "heading": "Check your understanding", "source_slides": [1], "reason": "Quiz.",
    "questions": [{"question": "Which protocol is reliable?", "options": ["UDP", "TCP"], "answer_index": 1,
                   "explanation": "TCP is reliable."}]}]}


def test_the_right_answer_is_in_the_text_colour_whatever_the_template():
    soft = ".slides .quiz .opt.right{background:var(--accent-soft);color:var(--background)}"
    html = render_lesson(LessonPlan.model_validate(PLAN), Theme(), lambda text: True, True, layout="scroll",
                         template_css=soft)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        page = browser._browser.new_page()
        page.set_content(html)
        page.evaluate("() => document.querySelectorAll('.opt')[1].classList.add('right')")
        color, text = page.evaluate(
            "() => [getComputedStyle(document.querySelector('.opt.right')).color,"
            " getComputedStyle(document.body).color]")
        page.close()
    assert color == text
