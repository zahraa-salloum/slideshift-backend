"""Deck context "neighbours": the model sees the text of nearby slides, for context only.

The risk is the instructor's second failure: text that was not on the slide appearing on it.
Nearby slides are never allowed source text, so a leak must fail the text check.
"""
from pipeline import knobs as knob_defs, pipeline
from pipeline.checks.text_source import check_text
from pipeline.schemas import Deck, SlideElement, SlideIR, Theme

THEME = Theme(primary="#840132", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")


def slide(number: int) -> SlideIR:
    return SlideIR(number=number, title=f"Title {number}",
                   elements=[SlideElement(id=f"t{number}", kind="title", text=f"Title {number}"),
                             SlideElement(id=f"b{number}", kind="text", text=f"Body of slide {number}")])


DECK = Deck(id="x", name="x", kind="pdf", slides=[slide(n) for n in range(1, 8)])


def knobs(**values) -> dict:
    return knob_defs.validate({"deck_context": "neighbours", **values})


def numbers(slides: list[SlideIR]) -> list[int]:
    return [s.number for s in slides]


def test_defaults_are_one_before_and_one_after():
    values = knobs()
    assert (values["context_before"], values["context_after"]) == (1, 1)
    assert numbers(pipeline.neighbours(DECK, [DECK.slides[3]], 1, 1)) == [3, 5]


def test_before_and_after_are_set_separately():
    middle = [DECK.slides[3]]                                         # slide 4
    assert numbers(pipeline.neighbours(DECK, middle, 2, 0)) == [2, 3]
    assert numbers(pipeline.neighbours(DECK, middle, 0, 3)) == [5, 6, 7]
    assert pipeline.neighbours(DECK, middle, 0, 0) == []


def test_first_and_last_slides_only_get_the_neighbours_that_exist():
    assert numbers(pipeline.neighbours(DECK, [DECK.slides[0]], 2, 1)) == [2]
    assert numbers(pipeline.neighbours(DECK, [DECK.slides[-1]], 1, 2)) == [6]


def test_slides_in_the_same_call_are_not_repeated_as_context():
    batch = DECK.slides[2:4]                                          # slides 3 and 4
    assert numbers(pipeline.neighbours(DECK, batch, 1, 1)) == [2, 5]


def test_the_prompt_carries_the_nearby_text_without_slide_markers():
    _, user, _ = pipeline.build_prompt(DECK, [DECK.slides[3]], THEME, knobs(instruction_style="negative"))
    assert "Body of slide 3" in user and "Body of slide 5" in user
    assert "Body of slide 2" not in user and "Body of slide 6" not in user
    assert "context only" in user and "Do not copy" in user
    _, user, _ = pipeline.build_prompt(DECK, [DECK.slides[3]], THEME, knobs())
    assert "context only" in user and "take their text only from them" in user
    assert "=== SLIDE 3 ===" not in user and "=== SLIDE 5 ===" not in user   # not mistaken for slides to convert
    assert "=== SLIDE 4 ===" in user


def test_speaker_notes_of_nearby_slides_are_not_sent():
    noted = slide(3).model_copy(update={"elements": slide(3).elements + [
        SlideElement(id="n3", kind="notes", text="Secret note of slide 3")], "notes": "Secret note of slide 3"})
    deck = Deck(id="x", name="x", kind="pdf", slides=[slide(1), slide(2), noted, slide(4)])
    _, user, _ = pipeline.build_prompt(deck, [deck.slides[3]], THEME, knobs(include_notes=True))
    assert "Body of slide 3" in user and "Secret note" not in user


def test_none_and_outline_are_unchanged():
    _, none, _ = pipeline.build_prompt(DECK, [DECK.slides[3]], THEME, knobs(deck_context="none"))
    _, outline, _ = pipeline.build_prompt(DECK, [DECK.slides[3]], THEME, knobs(deck_context="outline"))
    assert "Body of slide 3" not in none and "nearby" not in none
    assert "Deck outline" in outline and "Body of slide 3" not in outline


def test_text_leaked_from_a_nearby_slide_fails_the_text_check():
    target = DECK.slides[3]
    html = ("<html><body><h1>Title 4</h1><p>Body of slide 4</p>"
            "<p>Body of slide 5</p></body></html>")                 # slide 5 was only context
    added, _ = check_text(html, target.source_texts(False), 0.85, [])
    assert added["status"] == "fail"
