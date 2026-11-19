"""Run 209f3d6c01c5: CENG415 chapter 3 as an interactive lecture in 5 parts (99% of words kept).

Row 215: the first plan of part 4 (slides 61 to 80) was refused whole because one "cards" section had
a card with no title; only a full repair saved the part.
"""
import json

from pipeline import errors, lesson, replies


def _plan(items: list[dict]) -> str:
    return json.dumps({"title": "TCP", "sections": [
        {"component": "cards", "heading": "Congestion", "source_slides": [61], "reason": "Two ideas.",
         "items": items}]})


def test_cards_with_an_untitled_card_become_key_points_keeping_every_word():
    reply = _plan([{"title": "Slow start", "text": "CongWin doubles every RTT"},
                   {"text": "Congestion avoidance grows CongWin by one MSS"}])
    plan, notes = lesson.parse_plan(reply, ["cards", "key_points"])
    assert plan is not None and plan.sections[0].component == "key_points"
    assert [item.text for item in plan.sections[0].items] == [
        "Slow start: CongWin doubles every RTT", "Congestion avoidance grows CongWin by one MSS"]
    assert notes and errors.reply_type(notes[0]) == "cards_to_points"


def test_titled_cards_stay_cards_and_without_key_points_the_rule_still_holds():
    titled = _plan([{"title": "Slow start", "text": "a"}, {"title": "Avoidance", "text": "b"}])
    assert lesson.parse_plan(titled, ["cards", "key_points"])[0].sections[0].component == "cards"
    untitled = _plan([{"title": "Slow start", "text": "a"}, {"text": "b"}])
    plan, problems = lesson.parse_plan(untitled, ["cards"])
    assert plan is None and any("needs a 'title'" in problem for problem in problems)
    assert replies.CARDS_TO_POINTS.startswith("Cards with no title")
