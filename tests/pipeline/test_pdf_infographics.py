"""PDF to Slides infographics: a generated teaching graphic may carry only labels copied from its slide."""
import io

from PIL import Image, ImageDraw, ImageFont

from pipeline import visual_progress as vp


def _png(words: list[str]) -> bytes:
    image = Image.new("RGB", (900, 300), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("arial.ttf", 40)
    for k, word in enumerate(words):
        draw.text((30 + k * 290, 120), word, fill="black", font=font)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def test_an_infographic_with_the_slides_labels_passes_and_invented_words_are_refused():
    """The reference decks (C0 to C2) teach with generated graphics; OCR keeps their words the slide's."""
    labels = ["Input Text", "Tokenization", "Embedding"]
    assert vp.infographic_problem(_png(labels), labels, ["Text is split by tokenization into an embedding"]) == ""
    assert "Quantum" in vp.infographic_problem(_png(["Quantum", "Banana", "Spaceship"]), labels[:2], ["Text is split"])


def test_the_planner_may_ask_for_an_infographic_with_labels():
    plan = vp.parse_plan('{"schema_version": 1, "visuals": [{"slide": 2, "mode": "infographic", "image_prompt": '
                         '"A pipeline of cards", "labels": ["Input Text", "Output"]}, {"slide": 3, "mode": '
                         '"infographic", "image_prompt": "x", "labels": ["one"]}]}', {2, 3}, set())
    assert [(p["slide"], p["labels"]) for p in plan] == [(2, ["Input Text", "Output"])]
    assert "infographic" in vp.TEACHING_VISUAL_SYSTEM
