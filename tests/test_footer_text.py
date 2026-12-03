"""The footer gives the course code once: a title that starts with it is not prefixed again."""

from types import SimpleNamespace

from app.models import ProjectMode
from app.services.run_settings import footer_text


def _project(title: str):
    return SimpleNamespace(
        mode=ProjectMode.PDF_SLIDES, title=title, slides_ai=SimpleNamespace(footer="course")
    )


def test_a_title_starting_with_the_course_code_is_not_given_it_twice():
    assert (
        footer_text(_project("BMEN 610 - Lecture # 4 - Origin of Biopotential"), "BMEN 610")
        == "BMEN 610 - Lecture # 4 - Origin of Biopotential"
    )
    assert footer_text(_project("bmen610 lecture 4"), "BMEN 610") == "bmen610 lecture 4"


def test_any_other_title_gets_the_course_code():
    assert (
        footer_text(_project("C2 - Large Language Models"), "BMEN 610")
        == "BMEN 610 · C2 - Large Language Models"
    )
