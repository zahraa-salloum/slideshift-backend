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
    assert '"headers": []' in shape and "every header is a word from the slide" in shape


def test_a_preview_of_one_screen_has_its_number_in_the_lecture():
    """Row 277: the editor shows each screen alone, and every screen was numbered 1."""
    plan = LessonPlan.model_validate({"title": "Ch2", "sections": [
        {"component": "text", "heading": "Playfair Cipher", "source_slides": [22], "text": "Not even ..."}]})
    html = render_lesson(plan, Theme(), lambda t: True, False, layout="slides", first_number=23)
    assert '<span class="n" data-role="ui">23</span>' in html


def test_the_editor_offers_the_lecture_title_and_subtitle_to_edit():
    """Row 276: the title screen gets the title and subtitle as text fields."""
    from app.services.editor_service import _title_texts
    state = {"results": [{"repeat": 1, "spec": {"title": "Classical Encryption Techniques",
                                                 "subtitle": "Chapter 2 - Part 1", "sections": []}}]}
    assert [(f.path, f.value) for f in _title_texts(state)] == [
        ("title", "Classical Encryption Techniques"), ("subtitle", "Chapter 2 - Part 1")]


QUIZ = {"id": "s22", "component": "quiz", "heading": "Review Quiz", "source_slides": [2], "questions": [
    {"question": "What is symmetric encryption?", "options": ["A shared key", "Two keys"], "answer_index": 0,
     "explanation": "Both share one key."},
    {"question": "What is a one-time pad?", "options": ["A random key", "A reused key"], "answer_index": 0,
     "explanation": "The key is used once."}]}


def test_removing_a_quiz_question_keeps_the_others():
    """Row 278: a lecturer can take one question out of a lecture's quiz."""
    import pytest

    from pipeline import edits
    spec = {"title": "Ch2", "sections": [QUIZ]}
    action = {"action": "delete_question", "section": "s22", "question": "What is symmetric encryption?"}
    plan, _, _ = edits.lesson_state(spec, [], [action], 0.9)
    assert [q["question"] for q in plan["sections"][0]["questions"]] == ["What is a one-time pad?"]
    with pytest.raises(edits.EditError, match="last question"):
        edits.lesson_state(spec, [], [action, {**action, "question": "What is a one-time pad?"}], 0.9)
    with pytest.raises(edits.EditError, match="not in the lecture"):
        edits.lesson_state(spec, [], [action, action], 0.9)


def test_the_ai_text_of_a_quiz_question_is_one_card():
    """Row 278: a question, its options and its explanation were a card each."""
    from app.schemas.editor import AiTextOut
    from app.services.editor_figures import _quiz_questions
    pieces = ["What is symmetric encryption?", "Two keys", "Both share one key.", "Review Quiz"]
    out = [AiTextOut(id=str(i), kind="heading" if text == "Review Quiz" else "ai", text=text, item_key="s22",
                     approved=False) for i, text in enumerate(pieces)]
    cards = _quiz_questions(out, [QUIZ], set())
    # Every question has a card, in quiz order; one with no AI text has nothing to approve.
    assert [(c.kind, c.text, c.from_slides) for c in cards] == [
        ("heading", "Review Quiz", False),
        ("question", "What is symmetric encryption?", False),
        ("question", "What is a one-time pad?", True)]
    assert not cards[1].approved and cards[2].approved
