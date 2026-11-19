"""Run 13084a642622: CENG415 chapter 3 as an interactive lecture in 5 parts.

Row 213: Gemini wrote a line with no key inside one quiz question of part 4 ("RcvWindow, CongWin)",),
so the reply could not be read. The repair, with no plan to patch, wrote the same line again, and
slides 61 to 80 had no plan: 166 blocks of lost text. Now the broken item is left out with a note and
the rest of the reply is read.
"""
import json

import pytest

from pipeline import errors, lesson, replies

BROKEN = """{
  "title": "TCP",
  "sections": [
    {
      "component": "quiz",
      "questions": [
        {
          "question": "How does CongWin grow in slow start?",
          "options": ["It doubles every RTT", "It grows by one"],
          "answer_index": 0
        },
        {
          "question": "What is the sender's maximum transmission limit determined by?",
          RcvWindow, CongWin)",
          "options": ["MIN(RcvBuffer, RcvWindow, CongWin)", "CongWin"],
          "answer_index": 0
        }
      ]
    }
  ]
}"""


def test_a_broken_item_of_a_list_is_left_out_and_the_rest_is_read():
    data, rest, notes = replies.read_object_saving(BROKEN)
    questions = data["sections"][0]["questions"]
    assert [q["question"] for q in questions] == ["How does CongWin grow in slow start?"]
    assert rest == "" and len(notes) == 1 and notes[0].startswith(replies.ITEM_DROPPED)
    assert errors.reply_type(notes[0]) == "item_dropped"


def test_a_broken_item_in_the_middle_keeps_the_items_around_it():
    middle = BROKEN.replace('          "answer_index": 0\n        }\n      ]',
                            '          "answer_index": 0\n        },\n        {\n'
                            '          "question": "Last one?",\n          "options": ["a", "b"],\n'
                            '          "answer_index": 1\n        }\n      ]', 1)
    data, _, notes = replies.read_object_saving(middle)
    assert [q["question"] for q in data["sections"][0]["questions"]] == [
        "How does CongWin grow in slow start?", "Last one?"]
    assert len(notes) == 1


def test_json_broken_outside_a_list_item_still_fails():
    with pytest.raises(json.JSONDecodeError):
        replies.read_object_saving('{"title": "TCP", oops "sections": []}')


def test_the_lesson_plan_is_used_with_a_note():
    reply = BROKEN.replace('"component": "quiz",',
                           '"component": "quiz", "heading": "Check", "source_slides": [1], "reason": "Quiz.",')
    plan, notes = lesson.parse_plan(reply, ["quiz"])
    assert plan is not None and len(plan.sections[0].questions) == 1
    assert any(note.startswith(replies.ITEM_DROPPED) for note in notes)
