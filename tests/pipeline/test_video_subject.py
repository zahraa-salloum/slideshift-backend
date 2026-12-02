"""Biology videos show the slides' own pictures and draw little (pipeline/video_subject.py).

The lecturer asked, more than once, that a biology video "take the images" of the slides and only explain or
illustrate a little. Run 19c8f80c05de (an EEG timeline drawn with shapes) instead paid a drawing planner, a
visual director on a larger model and a scene critic, about 70% of its cost, for scenes scoring 2 to 3 of 5.
"""
import json
import struct
import zlib

import pytest

from pipeline import video_subject
from pipeline.checks.narration import check_script
from pipeline.figures import LOOSE_SHAPES_WARN
from pipeline.schemas import Figure, SlideElement, SlideIR

from . import test_video as tv

BIOLOGY = {"subject": "medicine_biology", "subject_label": "Medicine, Neuroscience & Biology"}
COSTLY = {"video_animation": "illustrated", "video_illustrations": True, "video_director": True,
          "video_storyboard": True, "video_critic": True, "video_ai_images": True, "video_online_art": True,
          "video_visuals": "many"}


def png(width: int = 16, height: int = 9) -> bytes:
    """A small valid PNG, white."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def eeg_slide(number: int = 1, **update) -> SlideIR:
    slide = SlideIR(number=number, title="(a) Labelling EEG windows for training", image=f"slide_{number}.png",
                    loose_shapes=11, elements=[
                        SlideElement(id="t", kind="title", text="(a) Labelling EEG windows for training"),
                        SlideElement(id="a", kind="text", text="Preictal (length = SOP)"),
                        SlideElement(id="b", kind="text", text="Seizure onset")])
    return slide.model_copy(update=update)


# ------------------------------------------------------------------ settings
def test_a_biology_chapter_switches_the_costly_visual_steps_off():
    knobs, changed = video_subject.chapter_knobs(COSTLY, BIOLOGY)
    assert knobs["video_illustrations"] is False and knobs["video_director"] is False
    assert knobs["video_critic"] is False and knobs["video_storyboard"] is False
    assert knobs["video_ai_images"] is False and knobs["video_online_art"] is False
    assert knobs["video_max_explanations"] == 2
    assert "video_director" in changed and "video_illustrations" in changed
    assert COSTLY["video_director"] is True                  # the run's own knobs are not changed


@pytest.mark.parametrize("profile", [None, {}, {"subject": "physics_engineering"}])
def test_other_subjects_keep_their_settings(profile):
    knobs, changed = video_subject.chapter_knobs(COSTLY, profile)
    assert knobs is COSTLY and changed == []


def test_a_biology_chapter_keeps_at_most_two_explanations():
    beats = [{"section": 1, "say": "Light sleep comes first.", "marks": {}, "explain": f"Example {n}."}
             for n in range(5)]
    _, cleaned = check_script(beats, ["Light sleep comes first."], "", {}, 0.8, 600, 0.4, True,
                              max_explanations=2)
    assert sum(1 for beat in cleaned if beat["explain"]) == 2


# ------------------------------------------------------------------ the slide's own picture
def test_a_diagram_that_could_not_be_cut_out_is_shown_as_the_slide_picture(tmp_path):
    (tmp_path / "slide_1.png").write_bytes(png(1600, 656))
    slide = eeg_slide()
    slides, sources, added = video_subject.slide_pictures([slide], tmp_path, {})
    assert added == {1: "s1f1"}
    figure = slides[0].figures[0]
    assert (figure.id, figure.file, figure.width, figure.height) == ("s1f1", "slide_1.png", 1600, 656)
    assert sources["s1f1"]["src"].startswith("data:image/png;base64,") and sources["s1f1"]["slide_picture"]
    assert sources["s1f1"]["alt"] == slide.title                  # no new words on the page
    assert slide.figures == []                                      # the deck's slide is not changed


def test_only_slides_with_an_uncut_diagram_get_the_slide_picture(tmp_path):
    for n in (1, 2, 3, 4):
        (tmp_path / f"slide_{n}.png").write_bytes(png())
    text_only = eeg_slide(2, loose_shapes=0)
    few_shapes = eeg_slide(3, loose_shapes=LOOSE_SHAPES_WARN - 1)
    with_figure = eeg_slide(4, figures=[Figure(id="s4f1", file="s4f1.png", width=10, height=10)])
    no_file = eeg_slide(5)
    _, _, added = video_subject.slide_pictures([text_only, few_shapes, with_figure, no_file], tmp_path, {})
    assert added == {}


def test_the_slide_picture_takes_a_free_figure_id(tmp_path):
    (tmp_path / "slide_1.png").write_bytes(png())
    logo = Figure(id="s1f1", file="logo.png", width=10, height=10, logo=True)
    _, _, added = video_subject.slide_pictures([eeg_slide(figures=[logo])], tmp_path, {"s1f2": {}})
    assert added == {1: "s1f3"}


def test_the_slide_picture_is_listed_on_its_narrated_sections_only():
    spec = {"title": "T", "sections": [
        {"component": "key_points", "heading": "a", "source_slides": [1], "figures": []},
        {"component": "text", "heading": "b", "source_slides": [2]},
        {"component": "quiz", "heading": "c", "source_slides": [1]}]}
    out = video_subject.attach(spec, {1: "s1f1"})
    assert [s.get("figures") for s in out["sections"]] == [["s1f1"], None, None]
    assert spec["sections"][0]["figures"] == []                     # the lesson's plan is not changed


# ------------------------------------------------------------------ a whole chapter
def test_a_biology_video_shows_the_slide_and_makes_no_costly_visual_call(tmp_path, monkeypatch):
    slides = [eeg_slide(1)] + tv.SLIDES[1:]
    monkeypatch.setattr(tv, "SLIDES", slides)
    monkeypatch.setattr(tv, "DECK", tv.DECK.model_copy(update={"slides": slides}))
    picture = png(1600, 656)

    def write_picture():
        (tmp_path / "decks" / tv.DECK.id / "slide_1.png").write_bytes(picture)
    run = tv.video_run(tmp_path, monkeypatch, browser=tv.FakeBrowser(), before=write_picture,
                       subject="medicine_biology", **COSTLY)
    modes = {sent["context"].get("mode") for sent in run["sent"]}
    assert not modes & {"video_director", "video_storyboard", "video_critic", "video_visual"}, modes
    chapter = run["video"]["chapters"][0]
    assert chapter["has_player"], chapter["note"]
    note = {check["name"]: check for check in chapter["checks"]}["subject_video"]
    assert note["status"] == "pass" and "slide(s) 1 show the slide itself" in note["summary"]
    page = (tmp_path / "runs" / run["id"] / "chapters" / "ch01" / "video.html").read_text(encoding="utf-8")
    import base64
    assert base64.b64encode(picture).decode("ascii") in page        # the slide itself is on the stage


def test_a_video_of_another_subject_is_made_as_before(tmp_path, monkeypatch):
    run = tv.video_run(tmp_path, monkeypatch, browser=tv.FakeBrowser(), subject="physics_engineering")
    chapter = run["video"]["chapters"][0]
    assert chapter["has_player"] and "subject_video" not in {check["name"] for check in chapter["checks"]}
    assert json.dumps(run["knobs"]).count("video_max_explanations") == 0


# ------------------------------------------------------------------ redraw and tour (Razan, 2 December 2026)
def diagram_pdf(path, *, photo: bool = False, curves: int = 0, labels=("Topic 1", "Body text of slide number 1 here")):
    """A one page PDF like the EEG slide: coloured boxes in a row, a label in each, a note under the first, an
    arrow line. `photo` puts a picture on it; `curves` draws that many curves (an anatomy-like drawing)."""
    import pymupdf
    document = pymupdf.open()
    page = document.new_page(width=400, height=200)
    x = 10
    for n, label in enumerate(labels):
        rect = pymupdf.Rect(x, 40, x + 180, 90)
        page.draw_rect(rect, color=(0.5, 0.5, 0.5), fill=(0.8, 0.9, 0.95) if n == 0 else (0.95, 0.66, 0.33))
        page.insert_text((x + 8, 62), label, fontsize=9)
        x += 190
    page.insert_text((18, 76), "(far from any seizure)", fontsize=8)
    page.draw_line((10, 150), (390, 150), color=(0.3, 0.3, 0.3))
    page.insert_text((360, 165), "time", fontsize=8)
    for n in range(curves):
        page.draw_bezier((20 + n, 100), (60, 120 + n), (120, 80), (200 + n, 110))
    if photo:
        page.insert_image(pymupdf.Rect(300, 100, 380, 140), stream=png(8, 4))
    document.save(path)
    return document


def page_of(tmp_path, **options):
    diagram_pdf(tmp_path / "d.pdf", **options)
    import pymupdf
    return pymupdf.open(tmp_path / "d.pdf")[0]


def test_parts_are_found_in_reading_order_with_their_notes_and_shapes(tmp_path):
    parts = video_subject.page_parts(page_of(tmp_path))
    assert [part["label"] for part in parts] == ["Topic 1", "Body text of slide number 1 here", "time"]
    assert parts[0]["text"] == "Topic 1 (far from any seizure)"       # the bracketed note belongs to its label
    x, y, w, h = parts[0]["box"]
    assert (round(x * 400), round(y * 200), round(w * 400), round(h * 200)) == (10, 40, 180, 50)   # the box


def test_a_simple_diagram_is_redrawn_and_built_up_part_by_part(tmp_path):
    import base64
    layers = video_subject.page_layers(page_of(tmp_path))
    assert layers and len(layers["parts"]) == 3 and all(layers["parts"])
    first = base64.b64decode(video_subject.redraw_svg(layers, {0}).split(",")[1]).decode()
    assert first.count('<g opacity="1">') == 1 and first.count(f'<g opacity="{video_subject.GHOST}">') == 2
    assert "Topic 1" in first and "<path" in first                      # its own words and shapes, redrawn


@pytest.mark.parametrize("options", [{"photo": True}, {"curves": 40}])
def test_a_complex_page_is_not_redrawn(tmp_path, options):
    assert video_subject.page_layers(page_of(tmp_path, **options)) is None


def test_each_beat_boxes_the_part_it_names_and_keeps_the_ones_before_faint():
    parts = [{"label": "SPH", "box": [0.1, 0.1, 0.1, 0.1]}, {"label": "Ictal", "box": [0.2, 0.1, 0.1, 0.1]},
             {"label": "SPH", "box": [0.3, 0.7, 0.1, 0.1]}]
    spots = video_subject.tour_spots(["First the SPH.", "Then the ictal period.", "Here SPH again, after the alarm."],
                                     parts)
    assert [(s["x"], s["past"]) for s in spots[0]] == [(0.1, False)]
    assert [(s["x"], s["past"]) for s in spots[1]] == [(0.1, True), (0.2, False)]
    assert (0.3, False) in [(s["x"], s["past"]) for s in spots[2]]     # the second SPH, in reading order


def test_a_part_is_named_by_its_words_not_inside_another_word():
    assert video_subject.mentions("The preictal window comes first.", "Preictal (length = SOP)".split(" (")[0])
    assert not video_subject.mentions("An interictal state.", "Ictal")
    assert video_subject.mentions("A seizure that begins inside the SOP is a true prediction.",
                                  "Seizure begins inside the SOP true prediction")


def test_a_biology_diagram_slide_is_redrawn_and_walked_through(tmp_path, monkeypatch):
    from pipeline import pipeline
    slides = [eeg_slide(1).model_copy(update={"title": "Topic 1", "elements": tv.SLIDES[0].elements})] + tv.SLIDES[1:]
    monkeypatch.setattr(tv, "SLIDES", slides)
    monkeypatch.setattr(tv, "DECK", tv.DECK.model_copy(update={"slides": slides}))
    systems = []

    def write_slide():
        folder = tmp_path / "decks" / tv.DECK.id
        document = diagram_pdf(folder / "source.pdf")
        document[0].get_pixmap().save(folder / "slide_1.png")          # the slide picture: the same page
        fake = pipeline.call_llm

        def keep_system(provider, model, system, user, images, knob_values, context):
            if context.get("mode") == "video_script":
                systems.append(system)
            return fake(provider, model, system, user, images, knob_values, context)
        monkeypatch.setattr(pipeline, "call_llm", keep_system)
    run = tv.video_run(tmp_path, monkeypatch, browser=tv.FakeBrowser(), before=write_slide,
                       subject="medicine_biology", **COSTLY)
    assert "Walk the student through the diagram" in systems[0] and "1. Topic 1" in systems[0]
    chapter = run["video"]["chapters"][0]
    assert chapter["has_player"], chapter["note"]
    tour = {check["name"]: check for check in chapter["checks"]}["slide_tour"]
    assert tour["status"] == "pass" and "redrawn by code" in tour["summary"], tour
    page = (tmp_path / "runs" / run["id"] / "chapters" / "ch01" / "video.html").read_text(encoding="utf-8")
    assert "data:image/svg+xml;base64," in page and '"spots"' in page


def test_tour_beats_that_bring_in_a_new_part_are_not_taken_for_a_repeat():
    """Seizure deck, 2 December 2026: every tour beat cited the slide's one claim, so beats were joined or dropped."""
    from pipeline import video_plan
    scene = {"title": "Timeline", "objective": "Read the timeline", "claim_ids": ["C1"],
             "visual_purpose": "point at the diagram", "transition": "continue"}
    beats = [{"section": 1, "say": say, "explain": "", "marks": {}, "scene": dict(scene)} for say in (
        "Interictal windows are far from any seizure.", "Preictal windows come just before it.",
        "The SPH is a short gap before the onset.", "So the timeline sets the labels.")]
    content = {"approved": {"C1": {"section": 1, "text": "Windows are labelled by time to seizure."}}}
    toured = video_subject.tour_objectives(beats, ["Interictal", "Preictal", "SPH"])
    assert [b["scene"]["objective"] for b in toured] == [
        "Read the timeline: Interictal", "Read the timeline: Preictal", "Read the timeline: SPH", "Read the timeline"]
    tidied, notes = video_plan.tidy_scenes(toured, content)
    assert len(tidied) == 4 and notes == []                   # every part keeps its beat; the recap stays too
    assert video_plan.check_scenes(tidied, content) == []
    # Without the part names all four collapse into one beat.
    assert len(video_plan.tidy_scenes(beats, content)[0]) == 1


def test_a_tour_heading_drops_a_label_read_as_its_subscript():
    assert video_subject.plain_heading("(b) Evaluating an alarm_{Alarm raised}") == "(b) Evaluating an alarm"
    assert video_subject.plain_heading("Labelling EEG windows") == "Labelling EEG windows"


def test_a_tour_beat_crowding_parts_or_a_part_never_named_fails_so_it_is_repaired():
    labels = ["Interictal", "Excluded", "SPH", "Ictal", "Seizure onset"]
    crowded = [{"say": "Interictal windows are far from any seizure.", "explain": ""},
               {"say": "Then come Excluded, SPH, Ictal and the Seizure onset.", "explain": ""}]
    check = video_subject.tour_check(crowded, labels)
    assert check["status"] == "fail"
    assert check["findings"][0]["kind"] == "tour_crowded" and "beat" not in check["findings"][0]
    missing = video_subject.tour_check(crowded[:1], labels)
    assert missing["findings"][-1]["kind"] == "tour_missing"
    assert "Seizure onset" in missing["findings"][-1]["detail"]
    one_by_one = [{"say": f"Here is {label}.", "explain": ""} for label in labels]
    assert video_subject.tour_check(one_by_one, labels)["status"] == "pass"

