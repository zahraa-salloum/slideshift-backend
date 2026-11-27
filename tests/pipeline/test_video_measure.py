"""The video measurement: content kinds per slide, one row per beat, and the report."""
import json

from pipeline import video_measure
from pipeline.checks.animation import check_frames
from pipeline.content_kinds import primary, slide_kinds
from pipeline.schemas import Figure, Paragraph, SlideElement, SlideIR


def _slide(number, *lines, bullets=False, kind="text", figures=(), title=""):
    paragraphs = [Paragraph(text=line, bullet=bullets) for line in lines]
    return SlideIR(number=number, title=title, figures=list(figures),
                   elements=[SlideElement(id="e1", kind=kind, text="\n".join(lines), paragraphs=paragraphs)])


def test_each_kind_is_read_from_the_slide_whatever_the_subject():
    assert "code" in slide_kinds(_slide(1, "def area(r):", "    return 3.14 * r * r", "print(area(2))"))
    assert "equation" in slide_kinds(_slide(2, "Powers", "6² = 6 × 6 = 36"))
    assert "table" in slide_kinds(_slide(3, "Dose | Age", kind="table"))
    assert "picture" in slide_kinds(_slide(4, "An X-ray of the chest",
                                           figures=[Figure(id="s4f1", file="f.png", width=9, height=9)]))
    assert "diagram" in slide_kinds(_slide(5, "Flow", figures=[Figure(id="s5f1", file="f.png", width=9,
                                                                       height=9, drawn=True)]))
    assert "steps" in slide_kinds(_slide(6, "1. Wash hands", "2. Wear gloves", "3. Clean the wound"))
    assert "comparison" in slide_kinds(_slide(7, "Viral versus bacterial infection"))
    assert "definition" in slide_kinds(_slide(8, "Hypertension is defined as high blood pressure"))
    assert "bullets" in slide_kinds(_slide(9, "Fever", "Cough", "Fatigue", bullets=True))
    assert slide_kinds(_slide(10, "Welcome")) == {"title": "1 words"}


def test_a_logo_or_cover_picture_is_not_a_picture_kind():
    logo = Figure(id="s1f1", file="f.png", width=9, height=9, logo=True)
    assert "picture" not in slide_kinds(_slide(1, "Some words about the course and more words here today",
                                               figures=[logo]))


def test_the_harder_kind_counts_first():
    assert primary({"bullets": "", "equation": ""}) == "equation"
    assert primary({"picture": "", "code": ""}) == "code"


def test_a_beat_row_holds_its_kind_scene_and_findings():
    slides = [_slide(1, "6² = 6 × 6 = 36"), _slide(2, "Fever", "Cough", "Fatigue", bullets=True)]
    spec = {"sections": [{"heading": "Powers", "source_slides": [1]}, {"heading": "Signs", "source_slides": [2]}]}
    beats = [{"section": 1, "say": "six squared", "explain": "", "animation": "code"},
             {"section": 2, "say": "fever", "explain": "An aside.", "animation": "code", "narrated_by": "code"}]
    checks = [{"name": "stage", "status": "fail", "findings": [{"kind": "overlap", "detail": "Beat 1: overlap", "beat": 1}]},
              {"name": "marks", "status": "warn", "findings": [{"kind": "mark", "detail": "Beat 2 (section 2): removed"}]},
              {"name": "ai_text", "status": "warn", "findings": [{"kind": "ai", "detail": "New text", "beat": 2}]},
              {"name": "video_length", "status": "fail", "findings": [{"kind": "long", "detail": "Beat 1 too long"}]}]
    rows = video_measure.beat_rows(beats, spec, slides, checks, {1: {"scene": "equation card", "extras": []}})
    assert rows[0]["kind"] == "equation" and rows[0]["scene"] == "equation card"
    assert [f["kind"] for f in rows[0]["failures"]] == ["overlap"]          # the chapter check is not a beat's
    assert rows[1]["kind"] == "bullets" and rows[1]["scene"] == "not recorded"
    assert [f["kind"] for f in rows[1]["warnings"]] == ["mark"]            # an AI explanation is not a problem
    assert rows[1]["ai_explanation"] and rows[1]["narrated_by"] == "code"


def test_the_report_counts_per_kind_and_names_where_chapters_stop(tmp_path, monkeypatch):
    runs, decks = tmp_path / "runs", tmp_path / "decks"
    monkeypatch.setattr(video_measure.config, "DECKS_DIR", decks)
    (decks / "d1").mkdir(parents=True)
    (decks / "d1" / "deck.json").write_text(json.dumps({"id": "d1", "name": "Wound care.pdf", "kind": "pdf",
                                                        "slides": [_slide(1, "1. Wash", "2. Dry", "3. Cover",
                                                                          title="Wound care").model_dump()]}),
                                            encoding="utf-8")
    measure = video_measure.beat_rows([{"section": 1, "say": "wash", "explain": ""}],
                                      {"sections": [{"source_slides": [1]}]}, [_slide(1, "1. Wash", "2. Dry", "3. Cover")],
                                      [{"name": "stage", "status": "fail",
                                        "findings": [{"kind": "overlap", "detail": "Beat 1: x", "beat": 1}]}])
    chapters = [{"number": 1, "state": "fail", "note": "The animation failed its checks, so ...", "beats": [{}],
                 "measure": measure},
                {"number": 2, "state": "fail", "note": "The Edge voice could not be reached (RuntimeError).",
                 "beats": None}]
    for run_id, model in (("r1", "models/gemini"), ("r2", "mock-model")):
        (runs / run_id).mkdir(parents=True)
        (runs / run_id / "run.json").write_text(json.dumps({"id": run_id, "deck_id": "d1", "deck_name": "source.pdf",
                                                            "model": model, "knobs": {"video_animation": "illustrated"},
                                                            "video": {"chapters": chapters}}), encoding="utf-8")
    corpus = tmp_path / "corpus.json"
    corpus.write_text(json.dumps({"decks": [{"match": "wound", "subject": "healthcare"}]}), encoding="utf-8")
    found, rows = video_measure.collect(runs, corpus)
    assert [c["outcome"] for c in found] == ["stage failed its checks", "voice failed"]   # the mock run left out
    assert rows[0]["subject"] == "healthcare"          # found from the first slide, the file is "source.pdf"
    text = video_measure.report(found, rows)
    assert "| steps | 1 | 0% | 100% | 0% | 0% | 0% | 0% | 0% |" in text and "| stage/overlap | 1 | steps 1 |" in text
    path = video_measure.write(found, rows, tmp_path / "reports")
    assert path.exists() and path.with_suffix(".csv").exists()


def test_a_cut_equation_on_the_stage_is_a_finding():
    frame = {"beat": 0, "t": 2.0, "end": True, "objects": [
        {"kind": "text", "textual": True, "text": "√ ab = √", "box": [100, 100, 200, 50], "colors": []},
        {"kind": "text", "textual": True, "text": "6² = 6 × 6 = 36", "box": [100, 300, 200, 50], "colors": []}]}
    found = check_frames({"frames": [frame], "defined": ["m1"]}, {0}, ["√ab = √a × √b", "6² = 6 × 6 = 36"],
                         .8, set(), coded=set())
    assert [f["kind"] for f in found[0]] == ["equation"]
