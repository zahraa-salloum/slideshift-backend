import json

import pymupdf
from PIL import Image

from pipeline import config, diagrams, edits, figure_vision, llm, split
from pipeline.llm import LLMResult
from pipeline.schemas import Deck, Figure, Paragraph, SlideElement, SlideIR


def test_vision_recovers_a_missing_circuit_and_preserves_the_source(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    folder = tmp_path / "source"
    folder.mkdir()
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        page.draw_polyline([(135, 205), (135, 245), (280, 245), (280, 205)], color=(0, 0, 0), width=3)
        page.insert_text((150, 235), "10 kOhm")
        page.insert_text((85, 395), "Compare voltages.")
        page.get_pixmap().save(folder / "slide_1.png")
        pdf.save(folder / "source.pdf")
    slide = SlideIR(number=1, title="Amplifier", image="slide_1.png", loose_shapes=11, elements=[
        SlideElement(id="t", kind="title", text="Amplifier"),
        SlideElement(id="r", kind="text", text="10 kOhm", paragraphs=[Paragraph(text="10 kOhm")]),
        SlideElement(id="p", kind="text", text="Compare voltages.", paragraphs=[Paragraph(text="Compare voltages.")]),
    ])
    deck = Deck(id="source", name="Amplifier", kind="pdf", slides=[slide])
    reply = {"pages": [{"page": 1, "figures": [{
        "kind": "circuit", "name": "Amplifier circuit", "box": [240, 210, 330, 490],
        "place": "below", "flat_background": True,
    }]}]}
    calls = []

    def ask(system, user, images):
        calls.append(len(images))
        return LLMResult(text=json.dumps(reply), input_tokens=200, output_tokens=50)

    updated, record = figure_vision.recover(deck, [1], ask, lambda _: b"same rendered page")
    assert calls == [1]
    assert record["recovered"] == 1 and record["input_tokens"] == 200
    assert not deck.slides[0].figures
    recovered = updated.slides[0].figures[0]
    assert recovered.id == "s1f1"
    assert recovered.vision_kind == "circuit" and recovered.vision_place == "below"
    assert "10 kOhm" in recovered.labels
    assert "Compare voltages." in updated.slides[0].source_texts(False)
    with Image.open(tmp_path / updated.id / recovered.file) as image:
        assert image.mode == "RGBA"
        assert image.getchannel("A").getextrema() == (0, 255)
    _, cached = figure_vision.recover(deck, [1], ask, lambda _: b"same rendered page")
    assert calls == [1] and cached["calls"] == 0


def test_bad_boxes_and_unrequested_pages_are_ignored():
    proposed = {"pages": [
        {"page": 1, "figures": [
            {"kind": "photo", "box": [0, 0, 1000, 1000]},
            {"kind": "circuit", "box": [420, 32, 213, 500]},
            {"kind": "chart", "box": [140, 190, 360, 530], "place": "right"},
            {"kind": "chart", "box": [141, 191, 358, 532], "place": "left"},
        ]},
        {"page": 2, "figures": [{"kind": "photo", "box": [40, 50, 200, 400]}]},
    ]}
    regions = figure_vision.parse(json.dumps(proposed), {1})
    assert len(regions[1]) == 1 and regions[1][0]["kind"] == "chart"
    assert 2 not in regions


def test_page_split_keeps_figures_the_planner_omitted():
    lines = [{"id": "1.1", "text": "Simulation waveforms show gain.", "level": 0, "bullet": False}]
    plots = {
        "s1f1": (1, Figure(id="s1f1", file="chart.png", width=600, height=320, vision_name="Simulation waveforms")),
        "s1f2": (1, Figure(id="s1f2", file="scope.png", width=600, height=320, vision_name="Oscilloscope")),
    }
    rows, findings = split.check([{"title": "Simulation", "lines": ["1.1"], "figures": [], "picture": ""}],
                                 lines, "Amplifier", 100, plots)
    assert [figure for row in rows for figure in row["figures"]] == ["s1f1", "s1f2"]
    assert findings
    assert [f for row in split.cut(lines, list(plots), "Amplifier", 100) for f in row["figures"]] == list(plots)



def test_adjacent_visuals_keep_their_own_printed_captions():
    titles = ("5. Simulation:", "6. Lab Circuit:", "7. Lab Measurement:")
    images = {
        f"s3f{index}": (3, Figure(id=f"s3f{index}", file=f"{index}.png", width=480, height=300,
                                vision_kind="chart" if index == 1 else "photo", vision_caption=title))
        for index, title in enumerate(titles, 1)
    }
    lines = [{"id": f"3.{i}", "text": title} for i, title in enumerate(titles, 1)]
    rows = split._captioned_visuals(lines, images)
    assert [r["title"] for r in rows] == list(titles)
    assert [r["figures"][0] for r in rows] == list(images)
    assert [r["lines"][0] for r in rows] == [line["id"] for line in lines]



def test_crop_completes_crossing_marks_and_stays_near_the_figure():
    original = pymupdf.Rect(150, 180, 350, 310)
    page = pymupdf.Rect(0, 0, 600, 800)
    label = pymupdf.Rect(130, 220, 210, 243)
    wire = pymupdf.Rect(302, 298, 316, 328)
    unrelated = pymupdf.Rect(90, 160, 560, 203)
    clip = figure_vision._complete_region(original, page, [label, wire, unrelated])
    assert label in clip
    assert wire in clip
    assert unrelated not in clip


def test_redraw_uses_original_page_and_creates_a_preview_only(tmp_path, monkeypatch):
    decks, runs = tmp_path / "decks", tmp_path / "runs"
    monkeypatch.setattr(config, "DECKS_DIR", decks)
    monkeypatch.setattr(config, "RUNS_DIR", runs)
    source, rendered = decks / "123456abcdef", decks / "0192837465aa"
    run_id = "998877aabbcc"
    run_dir = runs / run_id
    source.mkdir(parents=True)
    rendered.mkdir()
    run_dir.mkdir(parents=True)
    with pymupdf.open() as pdf:
        pdf.new_page(width=600, height=800).insert_text((50, 50), "Unrelated page")
        page = pdf.new_page(width=600, height=800)
        page.insert_text((150, 250), "x + 2 = 8")
        page.get_pixmap(clip=pymupdf.Rect(100, 220, 300, 290)).save(rendered / "math.png")
        pdf.save(source / "source.pdf")
    figure = Figure(id="s2f1", file="math.png", width=200, height=70, drawn=True,
                    vision_kind="calculation", box=[100, 220, 300, 290])
    slide = SlideIR(number=5, title="Solve", figures=[figure])
    deck = Deck(id=rendered.name, name="Demo", kind="pdf", slides=[slide])
    (rendered / "deck.json").write_text(deck.model_dump_json(), encoding="utf-8")
    run = {
        "id": run_id, "deck_id": deck.id, "slides": [5], "provider": "mock", "model": "mock-model",
        "status": "done", "results": [], "theme": deck.suggested_theme.colors(),
        "knobs": {"show_original": True, "text_match": 0.85, "output_mode": "template"},
        "split": {"source_deck_id": source.name, "became": {"2": [4, 5, 6]}},
    }
    (run_dir / "run.json").write_text(json.dumps(run), encoding="utf-8")
    assert diagrams.original_page(run, rendered, 5) == (source / "source.pdf", 2)

    def fake(provider, model, system, user, images, knobs, context):
        assert len(images) == 2
        assert "original PDF page" in user
        assert "x + 2 = 8" in context["figure_text"]
        return LLMResult(text='{"kind":"equation","equations":["x+2=8"]}', input_tokens=50, output_tokens=20)

    monkeypatch.setattr(llm, "call_llm", fake)
    updated, record = edits.redraw_figure(run_id, figure.id)
    assert record["status"] == "rebuilt"
    assert record["labels"] == "unverified"
    assert "diagram" not in edits._context(updated)[3][figure.id]
    _, _, _, sources = edits._context(updated, include_drafts=True)
    assert "diagram" in sources[figure.id]
    default, _ = edits.figure_choices(sources, [])
    assert "diagram" not in default[figure.id]
    selected, _ = edits.figure_choices(sources, [{"action": "figure", "figure": figure.id, "choice": "generated"}])
    assert "diagram" in selected[figure.id]
    assert not updated.get("edits")
