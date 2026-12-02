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


def test_a_generated_graphic_goes_beside_the_text_when_too_little_room_is_left_under_it():
    """C2 run 99923d492549: infographics under a table showed as slivers (Razan's screenshot, 2 December 2026)."""
    from pipeline import render
    from pipeline.schemas import SlideSpec
    graphic = {"src": "x", "width": 1400, "height": 760, "drawn": True, "vision_kind": "illustration",
               "vision_place": "below"}
    crowded = SlideSpec(title="Benchmarks", layout="bullets", text="\n".join(["A line of text"] * 9), figures=["g"])
    assert render.picture_place(crowded, {"g": graphic}, 3) in ("left", "right")
    short = SlideSpec(title="Pipeline", layout="bullets", text="One line", figures=["g"])
    assert render.picture_place(short, {"g": graphic}, 3) == "below"


def test_a_known_figure_is_taken_from_its_source_before_one_is_drawn(monkeypatch):
    """Razan, 2 December 2026: attention and the Transformer must come from their source (free), not be invented."""
    import base64

    from pipeline import commons_images
    plan = vp.parse_plan('{"schema_version": 1, "visuals": [{"slide": 2, "mode": "infographic", "image_prompt": "x", '
                         '"labels": ["Encoder", "Decoder"], "search": "transformer model architecture"}]}', {2}, set())
    assert plan[0]["search"] == "transformer model architecture"
    uri = "data:image/png;base64," + base64.b64encode(_png(["Encoder", "Decoder"])).decode()
    monkeypatch.setattr(commons_images, "lookup_many", lambda q: [{"uri": uri, "title": "Transformer model architecture.png", "credit": "Image: A, CC BY-SA, Wikimedia Commons",
                                                             "source": "https://x", "license": "CC BY-SA 4.0"}])
    found = vp.sourced_figure("transformer model architecture", ["Encoder", "Decoder"], ["The encoder feeds the decoder"])
    assert found and "CC BY-SA" in found["credit"]
    other = "data:image/png;base64," + base64.b64encode(_png(["Banana", "Rocket"])).decode()
    monkeypatch.setattr(commons_images, "lookup_many", lambda q: [{"uri": other, "credit": "c", "source": "", "license": ""}])
    assert vp.sourced_figure("transformer model architecture", ["Encoder"], ["The encoder"]) is None


def test_a_slide_title_becomes_a_search_phrase_and_a_credit_shows_on_the_slide():
    from pipeline import figures
    assert vp.title_phrase("Generative Adversarial Networks: Overview (cont.)") == "Generative Adversarial Networks"
    assert vp.title_phrase("Intro") == ""
    html = figures.figure_html(["f"], {"f": {"src": "x", "alt": "a", "width": 10, "height": 10,
                                             "credit": "Image: A, CC BY-SA, Wikimedia Commons"}})
    assert 'data-role="ui">Image: A, CC BY-SA, Wikimedia Commons</figcaption>' in html


def test_a_source_picture_with_no_slide_words_is_refused(monkeypatch):
    """A GAN search returned a photo of a face such a network made: no words, so not the figure."""
    import base64
    import io as _io

    from PIL import Image as _Image

    from pipeline import commons_images
    blank = _io.BytesIO()
    _Image.new("RGB", (600, 400), "white").save(blank, "PNG")
    uri = "data:image/png;base64," + base64.b64encode(blank.getvalue()).decode()
    monkeypatch.setattr(commons_images, "lookup_many", lambda q: [{"uri": uri, "credit": "c", "source": "", "license": ""}])
    assert vp.sourced_figure("generative adversarial networks", ["Generator"], ["The generator"]) is None


def test_a_picture_that_writes_the_slide_title_or_leaves_labels_blank_is_refused():
    """"Evolution of Generative AI M" as a heading and three of five stages unlabelled passed (2 December 2026)."""
    lines = ["Evolution of Generative AI Models", "Markov chains came first"]
    assert "title" in vp.infographic_problem(_png(["Evolution Generative", "Markov"]), ["Markov chains", "GANs"], lines) \
        or "labels" in vp.infographic_problem(_png(["Evolution Generative", "Markov"]), ["Markov chains", "GANs"], lines)
    labels = ["Markov chains", "Definition", "Transformers"]
    assert "labels" in vp.infographic_problem(_png(["Markov"]), labels, ["Markov chains, Definition, Transformers"])
