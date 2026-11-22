"""Run c01dbf2648a9 (Chapter 2 - Interactive, ch02.pdf, 61 screens from 48 slides): 17 screens failed.

Row 273: the quiz, made from 11 slides, failed for slide 2's lost line and failed the 10 other screens
of those slides with it; "private- key" and slide 17's spaced letters counted as lost text in a
lecture (fixed only for template slides, row 268); the 25 lines of slide 16 made a screen 1188 px
tall; the model wrote "Col 1" to "Col 5" as headers of a key matrix with no header row.
"""
from app.services.pipeline_runner import lesson_trace
from pipeline.checks.lesson_text import check_lesson_text
from pipeline.lesson import LessonPlan
from pipeline.lesson_render import render_lesson
from pipeline.schemas import Theme, mend_broken_words


def _result(sections, lost_details):
    return {"status": "done", "spec": {"sections": sections},
            "checks": [{"name": "lost_text", "label": "No lost text", "status": "fail",
                        "findings": [{"kind": "lost_text", "detail": d} for d in lost_details]}]}


def test_a_quiz_failed_through_one_slide_does_not_fail_the_screens_of_its_other_slides():
    sections = [{"component": "key_points", "source_slides": [2]},
                {"component": "key_points", "source_slides": [11]},
                {"component": "key_points", "source_slides": [15]},
                {"component": "quiz", "source_slides": [2, 11, 15, 18, 19]}]
    trace = lesson_trace(_result(sections, ['"All classical encryption" from slide 2 is missing or changed.']))
    # The editor fails a screen by its section or its slides: slide 2's screen and the quiz, not 2 and 3.
    assert trace.sections == {1, 4} and trace.slides == {2}


def test_a_section_split_over_two_screens_still_fails_both():
    sections = [{"component": "text", "source_slides": [16]}, {"component": "text", "source_slides": [16]}]
    result = {"status": "done", "spec": {"sections": sections},
              "checks": [{"name": "layout", "label": "Layout", "status": "fail",
                          "findings": [{"kind": "tall_screen", "detail": "Screen 1 (section 1) is too tall."}]}]}
    trace = lesson_trace(result)
    assert trace.sections == {1} and trace.slides == {16}      # screen 2 fails through slide 16


def test_a_lecture_counts_a_broken_word_and_spaced_letters_as_kept():
    source = [mend_broken_words("All classical encryption algorithms are private- key"),
              "Plain: a bcdefgh i j k lmnopqr s tuvwx yz"]
    html = ('<section class="sec"><p>All classical encryption algorithms are private-key</p>'
            "<p>Plain: a b c d e f g h i j k l m n o p q r s t u v w x y z</p></section>")
    _, lost, _ = check_lesson_text(html, source, 0.9, [], 12)
    assert lost["status"] == "pass", lost["findings"]


def test_many_short_lines_are_two_columns_in_a_lecture():
    text = "\n".join(f"{n} oggv og chvgt vjg vqic rctva" for n in range(1, 26))
    plan = LessonPlan.model_validate({"title": "Ch2", "sections": [
        {"component": "text", "heading": "Caesar", "source_slides": [16], "text": text}]})
    html = render_lesson(plan, Theme(), lambda t: True, False, layout="slides")
    assert 'class="two"' in html and html.count("<p>") >= 25


def test_the_prompt_says_a_table_with_no_header_row_has_no_headers():
    from pipeline import lesson
    shape = lesson.COMPONENTS["table"][1]
    assert '"headers": []' in shape and "Col 1" in shape
