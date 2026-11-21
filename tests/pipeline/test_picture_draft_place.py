"""Row 262: Write it for me on an empty AI picture place had no picture to describe and failed, and for
any figure the model only got the slide's title, never its text."""
import json

from pipeline import picture_draft, pipeline
from pipeline.llm import LLMResult

from .test_edits import finished_run


def test_an_empty_picture_place_gets_a_prompt_from_its_slide(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template")
    sent = {}

    def fake(provider, model, system, user, images, knobs, context):
        sent.update(user=user, images=images, mode=context["mode"])
        return LLMResult(text=json.dumps({"picture": "a radio antenna on a hill"}), input_tokens=5, output_tokens=5)

    monkeypatch.setattr(pipeline, "call_llm", fake)
    made = picture_draft.draft(run_id, "s3a1")
    assert sent["mode"] == "picture_subject" and sent["images"] == []
    assert 'titled "Topic 3"' in sent["user"] and "Body text of slide number 3 here" in sent["user"]
    assert made["prompt"].startswith('Make a picture for a lecture slide titled "Topic 3". It shows: a radio '
                                     "antenna on a hill.")
    assert "must contain no writing" in made["prompt"] and made["labels"] == []


def test_a_figure_draft_also_reads_the_slide_text(tmp_path, monkeypatch):
    run_id = finished_run(tmp_path, monkeypatch, mode="template", figure="picture")
    sent = {}

    def fake(provider, model, system, user, images, knobs, context):
        sent.update(user=user, images=images)
        return LLMResult(text=json.dumps({"description": "A bar chart.", "labels": []}), input_tokens=5,
                         output_tokens=5)

    monkeypatch.setattr(pipeline, "call_llm", fake)
    picture_draft.draft(run_id, "s2f1")
    assert len(sent["images"]) == 1 and "Body text of slide number 2 here" in sent["user"]
