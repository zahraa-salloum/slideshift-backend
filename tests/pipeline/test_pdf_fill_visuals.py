"""PDF to Slides: a slide whose planned visual is refused gets a second way, and "More visuals" covers every
content slide (Muscular System run e5ac3fed788d: 15 of 32 slides left bare, 2 December 2026)."""
from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont

from pipeline import commons_images, config, images as image_gen, visual_progress as vp
from pipeline.llm import LLMResult
from pipeline.schemas import Deck, SlideElement, SlideIR, Theme


def _png(words: list[str]) -> bytes:
    image = Image.new("RGB", (1200, 300), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("arial.ttf", 40)
    for k, word in enumerate(words):
        draw.text((30 + k * 300, 120), word, fill="black", font=font)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _slide(number: int, title: str, lines: list[str]) -> SlideIR:
    return SlideIR(number=number, title=title,
                   elements=[SlideElement(id=f"s{number}e1", kind="title", text=title)]
                   + [SlideElement(id=f"s{number}e{k + 2}", kind="text", text=line) for k, line in enumerate(lines)])


MUSCLE = _slide(1, "Organization of Skeletal Muscle Tissue",
                ["Epimysium: surrounds the whole muscle", "Perimysium: wraps each fascicle",
                 "Endomysium: covers each muscle fiber"])
TWITCH = _slide(2, "Muscle Twitch", ["Latent period: no tension", "Contraction phase: tension rises",
                                     "Relaxation phase: tension falls"])


def _run(monkeypatch, tmp_path, plan_text: str, cover_all: bool):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    deck = Deck(id="d1", name="muscle.pdf", kind="pdf", slides=[MUSCLE.model_copy(deep=True), TWITCH.model_copy(deep=True)])
    (tmp_path / "d1").mkdir()
    calls = []

    def fake_generate(provider, model, prompt, png):
        calls.append(prompt)
        labels = [part.strip('" ') for part in prompt.split("spelled exactly, each once:")[1].split(".")[0].split(";")]
        return image_gen.ImageResult(png=_png(labels[:3]), width=1200, height=300, latency=0, cost=0.034)

    monkeypatch.setattr(image_gen, "generate", fake_generate)
    monkeypatch.setattr(commons_images, "lookup_many", lambda phrase: [])

    def ask(system, user, context):
        return LLMResult(text=plan_text)

    _, report = vp.enrich(deck, Theme(), ask, {"type": "fake"}, "image-model", teaching_slides=[1, 2],
                          pedagogy={"subject": "medicine_biology"}, cover_all=cover_all)
    return report, calls


def test_the_slide_s_own_terms_become_the_labels():
    assert vp.slide_labels(MUSCLE) == ["Epimysium", "Perimysium", "Endomysium"]


def test_a_refused_diagram_gets_a_picture_with_the_slide_s_terms(monkeypatch, tmp_path):
    """A mechanism whose arrows the slide does not state is refused; the slide then gets a labelled picture."""
    plan = ('{"schema_version": 1, "visuals": [{"slide": 1, "mode": "mechanism", "version": 1, "nodes": '
            '[{"id": "a", "label": "Epimysium", "evidence": "L1"}, {"id": "b", "label": "Banana", "evidence": "L2"}], '
            '"links": [{"from": "a", "to": "b", "label": "causes", "evidence": "L1"}]}]}')
    report, calls = _run(monkeypatch, tmp_path, plan, cover_all=False)
    assert 1 in {row["slide"] for row in report["slides"] if row.get("fill")}
    assert 2 not in {row["slide"] for row in report["slides"]}          # not planned, not covered
    assert "anatomical" in calls[0]


def test_more_visuals_covers_every_content_slide(monkeypatch, tmp_path):
    report, _ = _run(monkeypatch, tmp_path, '{"schema_version": 1, "visuals": []}', cover_all=True)
    assert {row["slide"] for row in report["slides"]} == {1, 2}
    assert report["filled"] == 2 and report["cost"] > 0


def test_fully_illustrated_anatomy_gets_a_picture_not_a_chain_of_boxes(monkeypatch, tmp_path):
    """The Contraction Cycle got a drawn chain of boxes, dropped as too small beside its own process layout."""
    plan = ('{"schema_version": 1, "visuals": [{"slide": 2, "mode": "mechanism", "version": 1, "nodes": '
            '[{"id": "a", "label": "Latent period", "evidence": "L1"}, {"id": "b", "label": "Contraction phase", '
            '"evidence": "L2"}], "links": [{"from": "a", "to": "b", "label": "then", "evidence": "L2"}]}]}')
    report, _ = _run(monkeypatch, tmp_path, plan, cover_all=True)
    assert {"slide": 2, "reason": "picture_preferred"} in report["rejected"]
    assert any(row["slide"] == 2 and row["mode"] == "infographic" for row in report["slides"])


def test_labels_never_include_the_title_and_long_sentences_give_their_terms():
    cycle = _slide(3, "The Contraction Cycle",
                   ["Action potential travels over the sarcolemma, down into the T tubules",
                    "Calcium binds to troponin and the contraction cycle starts"])
    labels = vp.slide_labels(cycle)
    assert "The Contraction Cycle" not in labels
    assert {"sarcolemma", "T tubules", "troponin"} <= set(labels)
