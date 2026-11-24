"""Run f0957adaa226 (EECE 503P C0, interactive lecture, slides kept as they are).

Row 346: the lecture failed its text and structure checks for reasons of ours: the chapter objectives
numbered 1 to 8 were shown as key points and every number was "lost"; the words a picture shows,
read with their spaces gone ("Manusreceivesaclearobjective"), were "added" when written out, and
"lost" when the picture itself was on the page; and a section that named no slide left slide 10
with no screen.
"""
from pipeline import lesson
from pipeline.checks.text_source import glued_share, without_counting
from pipeline.schemas import SlideElement, SlideIR

OBJECTIVES = ["1. Explain the shift from traditional code", "2. Describe what makes LLMs powerful",
              "3. Identify the key characteristics"]


def test_a_list_numbered_one_two_three_is_checked_without_its_numbers():
    assert without_counting(OBJECTIVES) == ["Explain the shift from traditional code",
                                            "Describe what makes LLMs powerful", "Identify the key characteristics"]
    assert without_counting(["3. Design", "4. Build"]) == ["3. Design", "4. Build"]       # no count from 1
    assert without_counting(["1. Design", "Build", "2. Test"]) == ["Design", "Build", "Test"]


def test_words_read_from_a_picture_count_with_their_spaces_gone():
    glued = "goal-oriented·theuserneverrequested:manusreceivesaclearobjective:analyzethestartupidea"
    assert glued_share("Manus receives a clear objective: analyze the startup idea", glued) == 1
    assert glued_share("Transition across software eras", glued) < 0.5
    assert glued_share("anything", "") == 0


def test_a_section_that_names_no_slide_gets_the_slide_whose_title_it_shows():
    slides = [SlideIR(number=9, title="Chapter Overview"),
              SlideIR(number=10, title="Part 1: From Code, to Weights, to Prompts")]
    plan = lesson.LessonPlan.model_validate({"title": "C0", "sections": [
        {"component": "text", "heading": "Chapter Overview", "source_slides": [9], "reason": "x", "text": "y"},
        {"component": "callout", "heading": "Part 1 Introduction", "source_slides": [], "reason": "x",
         "text": "Part 1: From Code, to Weights, to Prompts"}]})
    notes = lesson._adopt_orphan_sections(plan, slides)
    assert plan.sections[1].source_slides == [10] and "slide 10" in notes[0]
    # Two slides with that title, or none: nothing is guessed.
    plan.sections[1].source_slides = []
    assert lesson._adopt_orphan_sections(plan, slides + [SlideIR(number=11, title=slides[1].title)]) == []


def test_the_text_of_a_shown_picture_is_not_lost_and_may_be_written():
    from pipeline.schemas import Figure
    slide = SlideIR(number=36, title="LLMs Are Simulations of Humans", elements=[
        SlideElement(id="s36e1", kind="title", text="LLMs Are Simulations of Humans"),
        SlideElement(id="s36e2", kind="text", text="Simulator = autoregressive Transformer"),
        SlideElement(id="s36e3", kind="text", text="(chatlogs,forums,Q&A) Books&Articles", from_picture=True,
                     figure="s36f1")],
        figures=[Figure(id="s36f1", file="f.png", width=10, height=10)])
    assert "(chatlogs,forums,Q&A) Books&Articles" not in slide.source_texts(False, {"s36f1"})
    assert "(chatlogs,forums,Q&A) Books&Articles" in slide.source_texts(False)
