"""Row 286: the lecturer removes a text in the Edit text panel. Its item leaves its list, so the
numbers after it follow; the title and a quiz question stay. The last text may go too."""
import pytest

from pipeline import edits, text_edits
from pipeline.schemas import Paragraph, SlideElement, SlideIR


def test_a_removed_step_leaves_the_list_and_the_others_move_up():
    spec = {"layout": "steps", "title": "Sort", "items": [{"text": "One"}, {"text": "Two"}, {"text": "Three"}]}
    edited, done = text_edits.apply(spec, {"items.1.text": "  "})
    assert [item["text"] for item in edited["items"]] == ["One", "Three"]
    assert done == [("items.1.text", "Two", "")]
    assert text_edits.fields(edited)[2] == ("items.1.text", "Three")      # now Step 2


def test_two_removals_in_one_save_use_the_paths_shown():
    spec = {"layout": "bullets", "title": "T", "items": [{"text": "a", "sub": ["x", "y"]}, {"text": "b"}, {"text": "c"}]}
    edited, _ = text_edits.apply(spec, {"items.0.sub.0": "", "items.1.text": ""})
    assert edited["items"] == [{"text": "a", "sub": ["y"]}, {"text": "c"}]


def test_a_card_keeps_its_place_until_both_its_texts_go():
    spec = {"layout": "cards", "title": "T", "items": [{"title": "A", "text": "a"}, {"title": "B", "text": "b"}]}
    edited, _ = text_edits.apply(spec, {"items.0.text": ""})
    assert edited["items"][0] == {"title": "A", "text": ""}
    edited, _ = text_edits.apply(spec, {"items.0.text": "", "items.0.title": ""})
    assert edited["items"] == [{"title": "B", "text": "b"}]


def test_a_column_heading_takes_its_column_and_a_cell_is_left_empty():
    spec = {"layout": "table", "title": "T", "headers": ["H1", "H2"], "rows": [["a", "b"], ["c", "d"]]}
    edited, _ = text_edits.apply(spec, {"headers.0": ""})
    assert edited["headers"] == ["H2"] and edited["rows"] == [["b"], ["d"]]
    edited, _ = text_edits.apply(spec, {"rows.0.1": ""})
    assert edited["rows"] == [["a", ""], ["c", "d"]]
    edited, _ = text_edits.apply(spec, {"rows.0.0": "", "rows.0.1": ""})
    assert edited["rows"] == [["c", "d"]]


def test_a_removed_answer_moves_the_right_answer():
    spec = {"layout": "quiz", "title": "T", "question": "Q?", "options": ["a", "b", "c"], "answer_index": 2}
    edited, _ = text_edits.apply(spec, {"options.0": ""})
    assert edited["options"] == ["b", "c"] and edited["answer_index"] == 1
    with pytest.raises(text_edits.TextEditError, match="right answer"):
        text_edits.apply(spec, {"options.2": ""})


def test_the_title_and_a_question_stay_but_the_last_text_may_go():
    spec = {"layout": "callout", "title": "T", "text": "Only text"}
    with pytest.raises(text_edits.TextEditError):
        text_edits.apply(spec, {"title": ""})
    # The last text was refused ("Keep at least one text besides the title").
    edited, _ = text_edits.apply(spec, {"text": ""})
    assert edited["text"] == "" and text_edits.only_title(edited)
    before = {"layout": "steps", "title": "T", "items": [{"text": "One"}, {"text": "Two"}]}
    emptied, _ = text_edits.apply(before, {"items.0.text": "", "items.1.text": ""})
    edits._still_works(before, emptied, {"slide": 3})      # only the title left: not a broken layout
    assert not text_edits.removable("questions.0.question") and not text_edits.removable("heading")
    assert text_edits.removable("left.heading") and text_edits.removable("subtitle")


def test_a_removal_that_breaks_the_layout_is_refused():
    before = {"layout": "steps", "title": "T", "items": [{"text": "One"}, {"text": "Two"}]}
    edited, _ = text_edits.apply(before, {"items.0.text": ""})
    with pytest.raises(edits.EditError, match="at least two items"):
        edits._still_works(before, edited, {"slide": 3})
    fine = {"layout": "bullets", "title": "T", "items": [{"text": "One"}, {"text": "Two"}]}
    edits._still_works(fine, text_edits.apply(fine, {"items.0.text": ""})[0], {"slide": 3})


def test_removed_text_takes_its_source_line_so_it_is_not_lost():
    slide = SlideIR(number=1, title="T", elements=[SlideElement(id="b", kind="text", text="", paragraphs=[
        Paragraph(text="Drop this point"), Paragraph(text="Keep this one")])])
    edited = text_edits.edited_slide(slide, [("Drop this point", "")])
    assert edited.source_texts(False) == ["Keep this one"]
