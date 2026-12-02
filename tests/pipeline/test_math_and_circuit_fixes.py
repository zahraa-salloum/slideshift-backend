"""Regression tests for math parsing, unit-aware equation checks, and wrapped-line stage checks."""
from __future__ import annotations

from pipeline import illustrated_video
from pipeline.checks import animation, equations


def test_false_voltage_equality_is_caught_and_valid_si_unit_equations_pass():
    # Beat 2 of run 009334b07075 displayed "0.7V = 0.66V" because units bypassed arithmetic checks.
    assert equations.false("0.7V = 0.66V")
    assert not equations.sound("0.7V = 0.66V")
    # Real electronics equations with SI prefixes must still pass.
    assert equations.sound("0.66V / 1kΩ = 0.66mA")
    assert equations.sound("0.65mA * 10k = 6.5V")
    assert equations.sound("15V - 6.5V = 8.5V")


def test_control_bytes_and_unclosed_parens_make_equation_unsound():
    # Symbol-font control bytes (\x01, \x03) render as tofu boxes on stage.
    assert not equations.sound("vOUT = 8.5 - 4.81 sin(2\x01ft) Volts")
    assert not equations.sound("vOUT = 8.5 - 4.81 sin(2πft")


def test_equation_parts_preserves_multi_letter_engineering_variables():
    # Dropping VE and VB turned "VE = VB - 0.7V = 0.66V" into the absurd "0.7V = 0.66V".
    parts = illustrated_video.equation_parts("Determine VE: VE = VB - 0.7V = 0.66V.")
    assert [eq for eq, _ in parts] == ["VE = VB - 0.7V = 0.66V"]
    parts2 = illustrated_video.equation_parts(
        "Find VOUT(DC): VOUT(DC) = ( VCC - VRC ) = ( 15V - 6.5V ) = 8.5V."
    )
    assert [eq for eq, _ in parts2] == ["VOUT(DC) = ( VCC - VRC ) = ( 15V - 6.5V ) = 8.5V"]
    # Broken symbol-font bytes in a line must not become an equation asset.
    assert illustrated_video.book_equations(["(2) vOUT = 8.5 - 4.81 sin(2\x01ft) Volts"]) == []


def test_wrapped_equation_across_two_lines_in_one_group_is_not_flagged_cut():
    # Beat 8 of run 009334b07075 wrapped "vOUT(NET) = VOUT(DC) + vout(ac)" across two SVG <text> lines.
    probe = {
        "defined": ["m1"],
        "errors": [],
        "frames": [
            {
                "beat": 0,
                "t": 2.0,
                "end": True,
                "failed": "",
                "objects": [
                    {
                        "kind": "text",
                        "textual": True,
                        "text": "vOUT(NET) = VOUT(DC) +",
                        "lineGroup": 1,
                        "box": [100, 200, 420, 34],
                        "colors": ["rgb(17, 24, 39)"],
                    },
                    {
                        "kind": "text",
                        "textual": True,
                        "text": "vout(ac)",
                        "lineGroup": 1,
                        "box": [100, 244, 180, 34],
                        "colors": ["rgb(17, 24, 39)"],
                    },
                ],
            }
        ],
    }
    found = animation.check_frames(
        probe,
        {0},
        ["vOUT(NET) = VOUT(DC) + vout(ac)"],
        0.8,
        {(17, 24, 39)},
        coded=set(),
    )
    assert not any(item["kind"] == "equation" for item in found[0])


def test_source_assets_matches_equations_to_their_narrated_beat():
    from pipeline.schemas import Paragraph, SlideElement, SlideIR

    slide = SlideIR(
        number=1,
        title="DC Analysis Steps",
        elements=[
            SlideElement(
                id="s1e1",
                kind="text",
                text=(
                    "Find Thevenin voltage: Vth = 1.36V.\n"
                    "Determine VE: VE = VB - 0.7V = 0.66V.\n"
                    "Find voltage across RC: VRC = 0.65mA * 10k = 6.5V."
                ),
                paragraphs=[
                    Paragraph(text="Find Thevenin voltage: Vth = 1.36V."),
                    Paragraph(text="Determine VE: VE = VB - 0.7V = 0.66V."),
                    Paragraph(text="Find voltage across RC: VRC = 0.65mA * 10k = 6.5V."),
                ],
            )
        ],
    )
    sections = [{"heading": "DC Analysis Steps", "source_slides": [1], "figures": []}]
    beats = [
        {"section": 1, "say": "Find the voltage across RC using IC and RC.", "marks": {}, "explain": ""},
        {"section": 1, "say": "Next determine VE from VB minus 0.7 volts.", "marks": {}, "explain": ""},
        {"section": 1, "say": "First calculate the Thevenin voltage Vth.", "marks": {}, "explain": ""},
    ]
    assets = illustrated_video.source_assets(beats, sections, [slide], {})
    assert any("VRC" in a.get("equation", "") for a in assets[0])
    assert any("VE" in a.get("equation", "") for a in assets[1])
    assert any("Vth" in a.get("equation", "") for a in assets[2])


def test_persistent_figure_keeps_circuit_visible_and_places_voltages_on_figure():
    from pipeline import video

    beats = [
        {"section": 1, "say": "Determine VE from VB.", "marks": {}, "explain": ""},
        {"section": 1, "say": "Find VOUT(DC) from VCC and VRC.", "marks": {}, "explain": ""},
    ]
    anchors = {
        1: {
            "kind": "figure",
            "figure": "s1f1",
            "about": "BJT Common Emitter circuit",
            "labels": {"VE": (0.42, 0.72), "Vout": (0.78, 0.38), "VB": (0.30, 0.55)},
        }
    }
    section = {"heading": "2. DC Analysis Steps", "items": []}
    drawn = {1: (beats[0], section), 2: (beats[1], section)}
    assets = [
        [{"equation": "VE = VB - 0.7V = 0.66V", "words": "", "error": False}],
        [{"equation": "VOUT(DC) = 15V - 6.5V = 8.5V", "words": "", "error": False}],
    ]
    fallbacks, scenes, safe = {}, {}, {}
    video.draw_section_anchors(beats, anchors, drawn, assets, "Amplifier", fallbacks, scenes, safe)
    # The circuit figure must stay on screen (never hidden before equations) and get on-figure badges.
    assert "hide(p, slot" not in fallbacks[1]
    assert "SS_ANNOTATED(" in fallbacks[1]
    assert "0.66V" in fallbacks[1]
    # Beat 2 keeps the same circuit figure, adds VOUT(DC) = 8.5V on the figure, and carries prior VE badge dimmed.
    assert "hide(p, slot" not in fallbacks[2]
    assert "SS_ANNOTATED(" in fallbacks[2]
    assert "8.5V" in fallbacks[2]
    assert "0.66V" in fallbacks[2]


def test_anatomy_has_no_pointer_lines_on_ai_image_and_uses_found_anchor_on_book_figure():
    from pipeline import storyboard

    ai_scene = {
        "template": "anatomy",
        "title": "Common Emitter",
        "subject": {"image": "a diagram of an amplifier"},
        "labels": [{"text": "Collector", "region": "top-right", "at": ""}],
    }
    ai_code = storyboard.scene_code(
        ai_scene,
        {("image", "a diagram of an amplifier"): "ai:abc"},
        [],
        6.0,
        [],
        {},
    )
    assert '"anchored": false' in ai_code

    fig_scene = {
        "template": "anatomy",
        "title": "Common Emitter",
        "subject": {"figure": "s1f1"},
        "labels": [{"text": "Vout", "region": "top-right", "at": ""}],
    }
    fig_code = storyboard.scene_code(
        fig_scene,
        {("figure", "s1f1"): "s1f1"},
        [],
        6.0,
        [],
        {},
        figure_anchors={"s1f1": {"Vout": (0.78, 0.38)}},
    )
    assert '"anchored": true' in fig_code
    assert "0.78" in fig_code


def test_overlay_badge_on_figure_passes_while_overlapping_text_fails_stage_check():
    # R53: two overlapping text labels must fail.
    bad_probe = {
        "defined": ["m1"],
        "errors": [],
        "frames": [
            {
                "beat": 0,
                "t": 2.0,
                "end": True,
                "failed": "",
                "objects": [
                    {"kind": "text", "textual": True, "text": "VE = 0.66V", "overlay": True,
                     "box": [200, 300, 140, 32], "colors": ["rgb(17, 24, 39)"]},
                    {"kind": "text", "textual": True, "text": "VB = 1.36V", "overlay": True,
                     "box": [210, 305, 140, 32], "colors": ["rgb(17, 24, 39)"]},
                ],
            }
        ],
    }
    bad_found = animation.check_frames(
        bad_probe, {0}, ["VE = 0.66V", "VB = 1.36V"], 0.8, {(17, 24, 39)}, coded=set()
    )
    assert any(item["kind"] == "overlap" for item in bad_found[0])

    # An intentional on-figure badge sitting over its circuit image must pass when it does not overlap other text.
    ok_probe = {
        "defined": ["m1"],
        "errors": [],
        "frames": [
            {
                "beat": 0,
                "t": 2.0,
                "end": True,
                "failed": "",
                "objects": [
                    {"kind": "image", "textual": True, "text": "",
                     "box": [70, 155, 860, 620], "colors": []},
                    {"kind": "text", "textual": True, "text": "VE = 0.66V", "overlay": True,
                     "box": [380, 520, 140, 32], "colors": ["rgb(17, 24, 39)"]},
                ],
            }
        ],
    }
    ok_found = animation.check_frames(
        ok_probe, {0}, ["VE = 0.66V"], 0.8, {(17, 24, 39)}, coded=set()
    )
    assert not any(item["kind"] == "overlap" for item in ok_found[0])


def test_figure_vision_keeps_speakable_steps_and_transcribes_calculation_lines(tmp_path, monkeypatch):
    import json
    import pymupdf
    from pipeline import config, figure_vision
    from pipeline.llm import LLMResult
    from pipeline.schemas import Deck, Paragraph, SlideElement, SlideIR

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    folder = tmp_path / "amp"
    folder.mkdir()
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        page.draw_polyline([(100, 100), (260, 100), (260, 220), (100, 220)], color=(0, 0, 0), width=2)
        page.insert_text((110, 150), "R1 27k")
        page.insert_text((80, 340), "Treat the capacitor as an open-circuit for DC analysis.")
        page.insert_text((80, 380), "Determine VE and IE from the voltage divider.")
        page.get_pixmap().save(folder / "slide_1.png")
        pdf.save(folder / "source.pdf")

    # Simulate fragmented math shards alongside readable prose steps.
    shards = [SlideElement(id=f"sh{i}", kind="text", text="x", paragraphs=[Paragraph(text="x")]) for i in range(10)]
    slide = SlideIR(
        number=1,
        title="V",
        image="slide_1.png",
        loose_shapes=12,
        elements=[
            SlideElement(id="t", kind="title", text="V"),
            SlideElement(id="l1", kind="text", text="R1 27k", paragraphs=[Paragraph(text="R1 27k")]),
            SlideElement(
                id="p1",
                kind="text",
                text="Treat the capacitor as an open-circuit for DC analysis.\nDetermine VE and IE from the voltage divider.",
                paragraphs=[
                    Paragraph(text="Treat the capacitor as an open-circuit for DC analysis."),
                    Paragraph(text="Determine VE and IE from the voltage divider."),
                ],
            ),
            *shards,
        ],
    )
    deck = Deck(id="amp", name="Amplifier", kind="pdf", slides=[slide])
    reply = {
        "pages": [
            {
                "page": 1,
                "figures": [
                    {
                        "kind": "circuit",
                        "name": "BJT Amplifier Circuit",
                        "box": [110, 150, 290, 460],
                        "place": "right",
                        "flat_background": True,
                    },
                    {
                        "kind": "calculation",
                        "name": "DC Analysis Steps",
                        "box": [400, 100, 620, 880],
                        "place": "below",
                        "flat_background": True,
                        "lines": [
                            "Vth = 15V * 2.7k / (27k + 2.7k) = 1.36V",
                            "VE = VB - 0.7V = 0.66V",
                        ],
                    },
                ],
            }
        ]
    }
    ask = lambda s, u, imgs: LLMResult(text=json.dumps(reply), input_tokens=100, output_tokens=50)
    updated, report = figure_vision.recover(deck, [1], ask, lambda _: b"page1")
    texts = updated.slides[0].source_texts(False)
    # Readable prose steps must NOT be deleted into a bare screenshot, AND transcribed math lines are added.
    assert any("open-circuit for DC analysis" in t for t in texts)
    assert any("VE = VB - 0.7V = 0.66V" in t for t in texts)
    # Video mode (include_calculations=False) must skip calculation crops entirely.
    updated_vid, _ = figure_vision.recover(deck, [1], ask, lambda _: b"page1-vid", include_calculations=False)
    assert [f.vision_kind for f in updated_vid.slides[0].figures] == ["circuit"]


def test_split_never_uses_single_letter_circuit_label_as_slide_title():
    from pipeline import split
    from pipeline.schemas import Figure

    lines = [{"id": "1.1", "text": "Determine VE and IE from the voltage divider.", "level": 0, "bullet": False}]
    figs = {
        "s1f2": (1, Figure(id="s1f2", file="dc.png", width=600, height=300,
                           vision_kind="calculation", vision_name="DC Analysis Steps")),
    }
    rows, _ = split.check(
        [{"title": "V", "lines": ["1.1"], "figures": ["s1f2"], "picture": ""}],
        lines,
        "V",
        150,
        figs,
    )
    assert rows[0]["title"] != "V"
    assert len(rows[0]["title"]) >= 4


def test_explain_split_slide_grounds_labels_from_its_own_figure_and_supports_bjt_ce(tmp_path, monkeypatch):
    from pipeline import config, explain
    from pipeline.schemas import Deck, Figure, SlideIR

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    folder = tmp_path / "splitdeck"
    folder.mkdir()
    # A split slide that holds only a figure with extracted circuit labels (like Amplifier slide 1).
    fig = Figure(
        id="s1f1",
        file="circuit.png",
        width=600,
        height=400,
        vision_kind="circuit",
        vision_name="Common Emitter BJT Amplifier",
        labels=["R1 27k", "R2 2.7k", "R3 10k", "R4 1k", "VCC 15V", "Vin 0.5V"],
    )
    slide = SlideIR(number=1, title="1. Circuit:", figures=[fig])
    deck = Deck(id="splitdeck", name="Amplifier", kind="pdf", slides=[slide])
    material = explain.split_slide_words(deck, slide)
    assert "27k" in material and "15V" in material and "Common Emitter" in material

    spec = {
        "visual": {
            "kind": "circuit",
            "circuit": "bjt_ce",
            "r1": "27k",
            "r2": "2.7k",
            "rc": "10k",
            "re": "1k",
            "vcc": "15V",
            "vin": "0.5",
        }
    }
    assert explain.check(spec, material, slide.title) == []
    els, _ = explain.compile_scene(spec)
    assert any(e["kind"] == "bjt" for e in els)
    assert any(e["kind"] == "tex" and "V_B" in e.get("tex", "") for e in els)
    assert any(e["kind"] == "scope" for e in els)


def test_animate_finds_parts_in_wire_connected_circuit_schematic():
    from PIL import Image, ImageDraw
    from pipeline import animate

    # Staggered circuit blocks (overlapping in both x and y projections so columns/rows fail)
    # joined by thin 1px wires into one connected component: _wire_blocks splits them cleanly.
    img = Image.new("RGB", (900, 620), "white")
    draw = ImageDraw.Draw(img)
    boxes = [(60, 40, 260, 220), (220, 320, 480, 520), (440, 60, 680, 240)]
    for b in boxes:
        draw.rectangle(b, fill=(30, 40, 60))
    draw.line((260, 120, 440, 120), fill=(30, 40, 60), width=1)
    draw.line((180, 220, 180, 420), fill=(30, 40, 60), width=1)
    draw.line((180, 420, 220, 420), fill=(30, 40, 60), width=1)
    draw.line((480, 420, 560, 420), fill=(30, 40, 60), width=1)
    draw.line((560, 240, 560, 420), fill=(30, 40, 60), width=1)
    mask = animate._ink(img, (255, 255, 255))
    assert animate._blocks(mask) == []
    assert len(animate._wire_blocks(mask)) == 3
    mode, parts = animate.find_parts(img, (255, 255, 255))
    assert mode != "reveal" and len(parts) >= 2


def test_annotated_persistent_circuit_passes_stage_checks_in_real_browser():
    import base64
    import io
    from PIL import Image, ImageDraw
    from pipeline import video_render
    from pipeline.checks.layout import LayoutChecker
    from pipeline.schemas import Theme

    # Make a tiny synthetic circuit PNG as a data URI.
    pic = Image.new("RGB", (600, 400), "white")
    ImageDraw.Draw(pic).rectangle((80, 60, 520, 340), outline=(40, 40, 40), width=4)
    buf = io.BytesIO()
    pic.save(buf, "PNG")
    uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    theme = Theme(primary="#0b6e85", accent="#4f9eaf", background="#ffffff", text="#1f2937")
    code = illustrated_video.annotated_figure_scene(
        "2. DC Analysis Steps",
        "s1f1",
        False,
        [
            {"text": "VB = 1.36V", "x": 0.30, "y": 0.55, "at": 0.0, "past": True},
            {"text": "VE = 0.66V", "x": 0.42, "y": 0.72, "at": 0.4, "past": False},
        ],
        [{"equation": "VE = VB - 0.7V = 0.66V", "error": False}],
        [],
    )
    media = [{"audio": b"", "extension": "wav", "voice": 3.0, "length": 3.6,
              "title": "DC Analysis", "marks": {}, "cues": [], "words": []}]
    html = video_render.page("Amplifier", theme, media, {}, {1: code}, {"s1f1": uri}, [],
                             capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            return
        probe = browser.probe_page(html, animation.PROBE_JS, [1])
    assert probe.get("errors") == []
    source = ["2. DC Analysis Steps", "VB = 1.36V", "VE = VB - 0.7V = 0.66V", "VE = 0.66V"]
    found = animation.check_frames(probe, {0}, source, 0.8, video_render.allowed_colors(theme), coded=set())
    assert found[0] == []



def test_math_detect_catches_corrupted_pdf_rows_and_cleans_latex():
    from pipeline import math_detect

    assert math_detect.is_corrupted_math_row("65\n.0\n)\n(\n=\nBias\nC\nm")
    assert math_detect.is_corrupted_math_row("E e e")
    assert math_detect.is_corrupted_math_row("62 .9 1 40 k 10 k R r R v v A E")
    assert math_detect.is_corrupted_math_row("C in C C out R r")
    assert math_detect.is_corrupted_math_row("Vth 36")
    # Clean sentences and complete equations must NOT be flagged.
    assert not math_detect.is_corrupted_math_row("Treat the capacitor as an open-circuit for DC analysis.")
    assert not math_detect.is_corrupted_math_row("(6) Determine IE: I_E = V_E / R_E = 0.66V / 1kΩ = 0.66mA")
    # Double-escaped and single-escaped LaTeX symbols convert to clean Unicode.
    cleaned = math_detect.clean_math_line(
        r"(6) Determine IE: I_E = V_E / R_E = 0.66V / 1k\\Omega = 0.66mA, \therefore V_{OUT(DC)} \approx 8.5V"
    )
    assert "1kΩ" in cleaned and "∴" in cleaned and "≈" in cleaned and "\\Omega" not in cleaned


def test_original_image_maps_split_pdf_slide_number_to_its_source_page(tmp_path, monkeypatch):
    import json
    from app.services import editor_service
    from pipeline import config
    from pipeline.schemas import Deck, SlideIR

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path / "decks")
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    src = config.DECKS_DIR / "aaaa00000001"
    drv = config.DECKS_DIR / "bbbb00000002"
    rdir = config.RUNS_DIR / "cccc00000003"
    for p in (src, drv, rdir):
        p.mkdir(parents=True)
    (src / "slide_2.png").write_bytes(b"PNG-PAGE-2")
    (drv / "slide_2.png").write_bytes(b"PNG-PAGE-2")
    src_deck = Deck(id="aaaa00000001", name="Amp", kind="pdf",
                    slides=[SlideIR(number=1, title="P1", image="slide_1.png"),
                            SlideIR(number=2, title="P2", image="slide_2.png")])
    drv_deck = Deck(id="bbbb00000002", name="Amp", kind="pdf",
                    slides=[SlideIR(number=5, title="Small-Signal", image="slide_2.png")])
    (src / "deck.json").write_text(src_deck.model_dump_json(), encoding="utf-8")
    (drv / "deck.json").write_text(drv_deck.model_dump_json(), encoding="utf-8")
    (rdir / "run.json").write_text(
        json.dumps({"id": "cccc00000003", "deck_id": "bbbb00000002", "split": {"became": {"1": [1, 2, 3], "2": [4, 5]}}}),
        encoding="utf-8",
    )
    path = editor_service.original_image("aaaa00000001", 5, "cccc00000003")
    assert path.exists() and path.read_bytes() == b"PNG-PAGE-2"


def test_run_settings_defaults_include_smartart_diagrams():
    from app.schemas.course import DIAGRAM_LAYOUTS
    from app.schemas.wizard import ProjectCreate
    from app.services.run_settings import build_knobs

    body = {
        "course_id": "5aa41c26-895c-45d9-915f-1a072442fc53",
        "deck_id": "9ab1b43f-0e92-436f-b60e-9ca9b4edd828",
        "title": "Amp",
        "mode": "pdf_slides",
        "slides": [1, 2, 3],
        "look": {"colors": ["#0b6e85", "#4f9eaf", "#000000", "#ffffff"]},
    }
    knobs = build_knobs(ProjectCreate.model_validate(body))
    for dia in DIAGRAM_LAYOUTS:
        assert dia in knobs["components"]
    assert knobs["deck_context"] == "full"
    assert knobs["enhancement"] == "pdf_enhance"


def test_dedicated_page_math_transcriber_recovers_page2_and_purges_shards(tmp_path, monkeypatch):
    import json
    import pymupdf
    from pipeline import config, figure_vision, math_detect
    from pipeline.llm import LLMResult
    from pipeline.schemas import Deck, Paragraph, SlideElement, SlideIR

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    folder = tmp_path / "amp2"
    folder.mkdir()
    with pymupdf.open() as pdf:
        p1 = pdf.new_page(width=600, height=800)
        p1.insert_text((60, 60), "3. Small-Signal (ac) Analysis:")
        p1.draw_rect(pymupdf.Rect(150, 180, 460, 360), color=(0, 0, 0), width=2)
        p1.get_pixmap().save(folder / "slide_1.png")
        pdf.save(folder / "source.pdf")

    broken_rows = [
        "3. Small-Signal (ac) Analysis:",
        "mA nV 65 .0 ) ( = Bias C m / 25 ) 26 ( 1",
        "e e in r E e",
        "r g v v g i",
        "(7) Compare to Approximation: 10 1 R A E 10 k k R C v (within 5%)",
        "(8) Solve for vout: Vpk Vpk v A",
        "v in v out 81 .4 ) 5.0 ( 62 .9 -",
        "(2) vOUT = 8.5 - 4.81 sin(2\x01ft) Volts , where f = 1kHz",
    ]
    assert math_detect.is_corrupted_math_row("(7) Compare to Approximation: 10 1 R A E 10 k k R C v (within 5%)")
    assert math_detect.is_corrupted_math_row("(8) Solve for vout: Vpk Vpk v A")
    cleaned = math_detect.clean_math_line(
        "IE = VE / RE = 0.66V / 1kOhm = 0.66mA, IC = (beta/(beta+1))*IE approx 0.65mA, (1/jwC)=infinity, sin(2 ft)"
    )
    assert "1kΩ" in cleaned and "β" in cleaned and "≈" in cleaned and "∞" in cleaned and "jωC" in cleaned and "sin(2πft)" in cleaned

    slide = SlideIR(
        number=1,
        title="3. Small-Signal (ac) Analysis:",
        image="slide_1.png",
        loose_shapes=8,
        elements=[SlideElement(id="s1e1", kind="text", text="\n".join(broken_rows),
                               paragraphs=[Paragraph(text=r) for r in broken_rows])],
    )
    deck = Deck(id="amp2", name="Amp", kind="pdf", slides=[slide])
    calls = []

    def ask(system, user, images):
        calls.append(system)
        if "transcribe every section heading" in system.lower():
            return LLMResult(
                text=json.dumps({"lines": [
                    "(1) gm = IC(Bias) / VT = 0.65mA / 26mV = 25mA/V",
                    "re = (beta / (beta + 1)) * (1 / gm) approx 1 / gm = 40Ohm",
                    "(3) Find vbe: vbe = vin * (re / (re + RE))",
                    "(6) Solve for Av: Av = -RC / (re + RE) = -10kOhm / (40Ohm + 1kOhm) = -9.62",
                    "(2) vOUT = 8.5 - 4.81 sin(2 ft) Volts, where f = 1kHz",
                ]}),
                input_tokens=300,
                output_tokens=120,
            )
        # First call returns ONLY the circuit figure and omits calculation lines (just like Amplifier6 Page 2!).
        return LLMResult(
            text=json.dumps({"pages": [{"page": 1, "figures": [
                {"kind": "circuit", "name": "Small-Signal Model", "box": [220, 240, 460, 770],
                 "place": "right", "flat_background": True}
            ]}]}),
            input_tokens=200,
            output_tokens=60,
        )

    updated, report = figure_vision.recover(deck, [1], ask, lambda _: b"page1-png", include_calculations=True)
    assert len(calls) == 2
    texts = updated.slides[0].source_texts(False)
    joined = "\n".join(texts)
    assert "40Ω" in joined and "10kΩ" in joined and "sin(2πft)" in joined and "β" in joined
    assert "e e in r E e" not in joined
    assert "r g v v g i" not in joined
    assert "65 .0" not in joined
    assert "Vpk Vpk" not in joined


def test_slides_render_equations_as_mathml_and_pass_text_source_checks():
    from pipeline import board_math, render
    from pipeline.checks.text_source import check_text
    from pipeline.schemas import SlideSpec, Theme

    items = [
        "(5) Determine VE: VE = VB - VBE = 1.36V - 0.7V = 0.66V",
        "(6) Determine IE: IE = VE / RE = 0.66V / 1kΩ = 0.66mA",
        "(7) Determine IC: IC = (β / (β + 1)) * IE = (100 / 101) * 0.66mA = 0.65mA (*Notice that IC ≈ IE!)",
        "(10) Verify ACTIVE Region, is VSAT < VOUT(DC) < VCC? 0.2V < 8.5V < 15V? YES! Therefore VOUT(DC) = 8.5V",
    ]
    assert "<math" in board_math.inline_html(items[1]) and "<mfrac>" in board_math.inline_html(items[1])
    # Plain prose and URLs stay untouched.
    assert "<math" not in board_math.inline_html("Machine learning uses data to improve predictions.")
    assert "<math" not in board_math.inline_html("See https://example.com/path?a=1&b=2 for reference.")

    spec = SlideSpec(layout="steps", title="Bias Verification and Output Voltage", items=items)
    theme = Theme(primary="#0b6e85", accent="#4f9eaf", background="#ffffff", text="#000000")
    html = render.render_slide(spec, theme, 2, 10)
    assert "<math" in html and "<mfrac>" in html and "<msub>" in html
    checks = check_text(html, [spec.title, *items], 0.85, [])
    for chk in checks:
        assert chk["status"] == "pass", f"{chk['name']} failed: {chk['findings']}"


def test_split_rejects_pdf_filename_as_slide_title():
    from pipeline import split
    from pipeline.schemas import Figure

    assert not split._usable_title("Amplifier examples.pdf")
    figs = {
        "s3f4": (3, Figure(id="s3f4", file="scope.png", width=600, height=400,
                           vision_kind="photo", vision_name="Oscilloscope Measurement")),
    }
    title = split._fallback_title({"lines": [], "figures": ["s3f4"]}, {}, "Amplifier examples.pdf", figs)
    assert title == "Oscilloscope Measurement"


def test_visual_progress_creates_annotated_and_edited_visuals_with_deck_memory(tmp_path, monkeypatch):
    import json
    from PIL import Image, ImageDraw
    from pipeline import config, images as image_gen, visual_progress
    from pipeline.llm import LLMResult
    from pipeline.schemas import Deck, Figure, Paragraph, SlideElement, SlideIR, Theme

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    folder = tmp_path / "progdeck"
    folder.mkdir()
    ref_img = Image.new("RGB", (640, 360), "white")
    ImageDraw.Draw(ref_img).rectangle((60, 40, 580, 320), outline=(20, 40, 60), width=4)
    ref_img.save(folder / "figure_s1f1.png")

    s1 = SlideIR(
        number=1,
        title="Circuit DC Analysis",
        elements=[SlideElement(id="e1", kind="text", text="VB = 1.36V", paragraphs=[Paragraph(text="VB = 1.36V")])],
        figures=[Figure(id="s1f1", file="figure_s1f1.png", width=640, height=360,
                        vision_kind="circuit", vision_name="Common Emitter Amplifier")],
    )
    s2 = SlideIR(
        number=2,
        title="Bias Verification",
        elements=[SlideElement(id="e2", kind="text", text="VE = 0.66V, VOUT(DC) = 8.5V",
                               paragraphs=[Paragraph(text="VE = 0.66V, VOUT(DC) = 8.5V")])],
    )
    s3 = SlideIR(
        number=3,
        title="AC Equivalent Model",
        elements=[SlideElement(id="e3", kind="text", text="Short C1 and ground VCC for AC analysis.",
                               paragraphs=[Paragraph(text="Short C1 and ground VCC for AC analysis.")])],
    )
    deck = Deck(id="progdeck", name="Amp", kind="pdf", slides=[s1, s2, s3])
    theme = Theme(primary="#0b6e85", accent="#4f9eaf", background="#ffffff", text="#000000")

    def fake_ask(system, user, context):
        assert "s1f1" in user and "Slide 2" in user and "Slide 3" in user
        return LLMResult(
            text=json.dumps({"visuals": [
                {
                    "slide": 2,
                    "source_figure": "s1f1",
                    "mode": "annotate",
                    "change_summary": "DC node voltages solved from VB = 1.36V to VOUT(DC) = 8.5V",
                    "callouts": [
                        {"label": "VB (prev)", "value": "1.36V", "is_new": False},
                        {"label": "VE", "value": "0.66V", "is_new": True},
                        {"label": "VOUT(DC)", "value": "8.5V", "is_new": True},
                    ],
                },
                {
                    "slide": 3,
                    "source_figure": "s1f1",
                    "mode": "edit_image",
                    "change_summary": "AC equivalent: C1 shorted and VCC grounded",
                    "callouts": [{"label": "C1", "value": "Shorted", "is_new": True}],
                    "image_prompt": "Modify this schematic to show C1 shorted and VCC connected to AC ground.",
                },
            ]}),
            input_tokens=400,
            output_tokens=180,
        )

    edited_calls = []

    def fake_generate(provider, model, prompt, png):
        edited_calls.append((prompt, bool(png)))
        buf_img = Image.new("RGB", (600, 340), "white")
        import io
        b = io.BytesIO()
        buf_img.save(b, "PNG")
        return image_gen.ImageResult(png=b.getvalue(), width=600, height=340, latency=0.2, cost=0.01)

    monkeypatch.setattr(image_gen, "generate", fake_generate)
    updated, report = visual_progress.enrich(
        deck, theme, fake_ask, {"id": "gemini", "type": "gemini", "api_key": "k"}, "gemini-img"
    )
    assert report["annotated"] == 1 and report["edited"] == 1
    assert len(edited_calls) == 1 and edited_calls[0][1] is True
    assert len(updated.slides[1].figures) == 1 and (folder / updated.slides[1].figures[0].file).exists()
    assert len(updated.slides[2].figures) == 1 and (folder / updated.slides[2].figures[0].file).exists()


def test_bjt_slide11_equations_and_slide9_cards_and_prose_guard():
    from pipeline import board_math, render, split, visual_progress
    from pipeline.schemas import Deck, Figure, SlideIR, SlideSpec, Theme

    # Slide 11 equations with ≡, ⇒, unary minus, underscore subscripts, and newlines must all render as MathML.
    s11_lines = [
        "re ≡ (v_e / -i_e) (8)",
        "Assuming an ideal signal voltage source, then v_e = −v_be and\nr_e ≡ (v_be / i_e) (5.97), (9)",
        "Using (7) in this equation we find\nr_e = (V_T / I_E) (5.98), (10)",
        "But from (5.87)\ng_m = (I_C / V_T) = (α I_E / V_T) ⇒ (V_T / I_E) = (α / g_m)",
    ]
    for line in s11_lines:
        out = board_math.inline_html(line)
        assert "<math" in out, f"Expected MathML for: {line!r}, got: {out!r}"
        assert "<mfrac>" in out, f"Expected stacked fraction for: {line!r}"
    # Unary minus in denominator must stay inside the denominator (\frac{v_e}{-i_e}), not empty denominator.
    assert r"\frac{v_{e}}{-i_{e}}" in board_math.to_latex("re ≡ (v_e / -i_e)")
    # Inline equation surrounded by prose ("then v_e = −v_be and") must also render as MathML.
    assert board_math.inline_html(s11_lines[1]).count("<math") == 2
    # Slide 17 bare leading '=' prose must NEVER be turned into MathML.
    assert "<math" not in board_math.inline_html("= as required by KCL.")
    # Slide 9 equation numbers sit in .eq-ref outside <math>, and cards with math stack cleanly beside figures.
    out9 = board_math.inline_html("rπ = (β / gm) [Ω] (5.93), (4)")
    assert "<math" in out9 and 'class="eq-ref"' in out9
    spec9 = SlideSpec(
        layout="cards",
        title="Determining Small-Signal Resistance rπ",
        items=["rπ = (vbe / ib) (5.92), (3)", "rπ = (β / gm) [Ω] (5.93), (4)", "We determine re next"],
    )
    html9 = render.render_slide(spec9, Theme(primary="#0b6e85", accent="#4f9eaf", background="#ffffff", text="#000000"), 9, 21)
    assert ".withfig ul.cards:has(.math-eq){grid-template-columns:1fr" in html9
    # Omitted figures in split.check() must never use a .pdf filename as slide title.
    figs = {"s5f2": (5, Figure(id="s5f2", file="f.png", width=400, height=200,
                               vision_kind="circuit", vision_name="Small-Signal Emitter Circuit"))}
    rows, _ = split.check([{"title": "Intro", "lines": ["1.1"], "figures": [], "picture": ""}],
                          [{"id": "1.1", "text": "Intro text"}], "BJT-SMALSIGNAL.pdf", 150, figs)
    assert all(not r["title"].endswith(".pdf") for r in rows)
    # visual_progress ignores vision_kind='calculation' crops as reference figures and prettifies math labels.
    assert "rπ" in visual_progress._pretty_math("r_pi = beta / gm != re") and "β" in visual_progress._pretty_math("r_pi = beta / gm != re")
    dk = Deck(id="x", name="BJT", kind="pdf", slides=[
        SlideIR(number=1, title="Eq", figures=[Figure(id="s1f1", file="eq.png", width=200, height=80, vision_kind="calculation")]),
    ])
    _, refs, _ = visual_progress._deck_summary(dk)
    assert refs == {}


def test_pdf_enhancement_boilerplate_continuity_and_smartart_derivation():
    from pipeline import pipeline, render, smart, split
    from pipeline.checks.text_source import check_text
    from pipeline.schemas import Deck, Paragraph, SlideElement, SlideIR, SlideSpec, Theme

    # 1. Repeated PDF headers/footers ('Whites, EE 320', 'Lecture 14', 'Page 5 of 9') are stripped cleanly.
    p1 = SlideIR(number=1, title="DC Bias", elements=[
        SlideElement(id="e1", kind="text", text="Whites, EE 320\nLecture 14\nPage 1 of 9\n(1) Determine VB = 1.36V",
                     paragraphs=[Paragraph(text="Whites, EE 320"), Paragraph(text="Lecture 14"),
                                 Paragraph(text="Page 1 of 9"), Paragraph(text="(1) Determine VB = 1.36V")])
    ])
    p2 = SlideIR(number=2, title="Small-Signal Model", elements=[
        SlideElement(id="e2", kind="text", text="Whites, EE 320\nLecture 14\nPage 2 of 9\n(1) Solve gm = 25mA/V\n(2) Find re = 40Ω",
                     paragraphs=[Paragraph(text="Whites, EE 320"), Paragraph(text="Lecture 14"),
                                 Paragraph(text="Page 2 of 9"), Paragraph(text="(1) Solve gm = 25mA/V"),
                                 Paragraph(text="(2) Find re = 40Ω")])
    ])
    p3 = SlideIR(number=3, title="Voltage Gain", elements=[
        SlideElement(id="e3", kind="text", text="Calculate Av = -9.62",
                     paragraphs=[Paragraph(text="Calculate Av = -9.62")])
    ])
    deck = Deck(id="bjt", name="BJT", kind="pdf", slides=[p1, p2, p3])
    split.strip_boilerplate(deck, [1, 2, 3])
    joined = "\n".join(p2.source_texts(False))
    assert "Whites, EE 320" not in joined and "Page 2 of 9" not in joined and "Lecture 14" not in joined
    assert "gm = 25mA/V" in joined and "re = 40Ω" in joined

    # 2. Full deck context gives BOTH the full deck outline AND previous/next slide content.
    ctx = pipeline.deck_context(deck, [p2], {"deck_context": "full", "context_before": 1, "context_after": 1,
                                             "instruction_style": "positive"})
    assert "1. DC Bias" in ctx and "3. Voltage Gain" in ctx
    assert "Determine VB = 1.36V" in ctx and "Calculate Av = -9.62" in ctx

    # 3. Numbered derivations qualify for SmartArt process layout in PDF enhancement mode.
    assert smart.has_arrow_evidence("process", p2, allow_derivation=True)

    # 4. Continuity bridge renders cleanly and is not penalized by text_source checks.
    spec = SlideSpec(
        layout="process",
        title="Small-Signal Parameters",
        bridge="Builds on DC bias (VB = 1.36V) → sets up AC gain next",
        items=["Solve gm = 25mA/V", "Find re = 40Ω"],
    )
    html = render.render_slide(spec, Theme(primary="#0b6e85", accent="#4f9eaf", background="#ffffff", text="#000000"), 2, 3)
    assert 'class="bridge" data-role="bridge"' in html
    checks = check_text(html, [spec.title, "Solve gm = 25mA/V", "Find re = 40Ω"], 0.85, [])
    assert all(c["status"] == "pass" for c in checks)


def test_pptx_export_exports_smartart_shapes_arrows_and_mathml_for_powerpoint_and_google_slides():
    import io
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
    from pipeline import pptx_export, render
    from pipeline.checks.layout import LayoutChecker
    from pipeline.schemas import SlideSpec, Theme

    theme = Theme(primary="#0b6e85", accent="#4f9eaf", background="#ffffff", text="#000000")
    proc_spec = SlideSpec(
        layout="process",
        title="DC Bias Procedure",
        bridge="From circuit schematic → verifying Active Mode",
        items=[
            {"text": "Open Capacitor C1", "sub": ["1/jωC = ∞ at DC"]},
            {"text": "Find Thevenin VB", "sub": ["VB = 1.36V"]},
            {"text": "Verify Active Mode", "sub": ["VOUT(DC) = 8.5V"]},
        ],
    )
    math_spec = SlideSpec(
        layout="steps",
        title="Emitter Current Calculation",
        items=["Determine IE: IE = VE / RE = 0.66V / 1kΩ = 0.66mA"],
    )
    html1 = render.render_slide(proc_spec, theme, 1, 2)
    html2 = render.render_slide(math_spec, theme, 2, 2)
    with LayoutChecker() as browser:
        if not browser.available:
            return
        pptx_bytes = pptx_export.build([html1, html2], browser)
    prs = Presentation(io.BytesIO(pptx_bytes))
    assert len(prs.slides) == 2

    # Slide 1 (SmartArt process): native shapes (step boxes, oval badges, right-arrow connectors) + safe fonts.
    s1 = prs.slides[0]
    auto_types = [s.auto_shape_type for s in s1.shapes if s.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE]
    assert MSO_SHAPE.RIGHT_ARROW in auto_types, f"Expected SmartArt RIGHT_ARROW connectors, got {auto_types}"
    assert MSO_SHAPE.OVAL in auto_types, f"Expected SmartArt step badge OVALs, got {auto_types}"
    fonts = {run.font.name for s in s1.shapes if s.has_text_frame for p in s.text_frame.paragraphs for run in p.runs if run.font.name}
    assert "Segoe UI" not in fonts, f"Windows-only Segoe UI should map to Google Slides/PowerPoint-safe Arial: {fonts}"

    # Slide 2 (MathML equation): exported as native PowerPoint OMML (<m:oMath>) or crisp image, never flat garbled 'VERE'.
    s2 = prs.slides[1]
    s2_xml = s2._element.xml
    pics = [s for s in s2.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert ("<m:oMath" in s2_xml) or (len(pics) >= 1), "Expected MathML equation to export as native OMML (<m:oMath>) or high-DPI picture"


def test_visual_progress_autonomously_illustrates_conceptual_slides_without_source_figures(tmp_path, monkeypatch):
    import io, json
    from PIL import Image
    from pipeline import config, images as image_gen, visual_progress
    from pipeline.llm import LLMResult
    from pipeline.schemas import Deck, Paragraph, SlideElement, SlideIR, Theme

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    folder = tmp_path / "conceptdeck"
    folder.mkdir()
    s1 = SlideIR(
        number=1,
        title="Why BJTs Are Non-Reciprocal",
        elements=[SlideElement(id="e1", kind="text", text="Transistor behavior changes if terminals are swapped.",
                               paragraphs=[Paragraph(text="Transistor behavior changes if terminals are swapped.")])],
    )
    deck = Deck(id="conceptdeck", name="Concept", kind="pdf", slides=[s1])
    theme = Theme(primary="#0b6e85", accent="#4f9eaf", background="#ffffff", text="#000000")

    def fake_ask(system, user, context):
        return LLMResult(
            text=json.dumps({"visuals": [{
                "slide": 1,
                "source_figure": "",
                "mode": "illustrate",
                "change_summary": "One-way valve analogy for non-reciprocal BJT terminals",
                "callouts": [],
                "image_prompt": "Minimalist flat vector illustration of a sleek one-way valve guiding teal current",
            }]}),
            input_tokens=200,
            output_tokens=90,
        )

    def fake_generate(provider, model, prompt, png):
        assert png is None and "one-way valve" in prompt.lower()
        buf = io.BytesIO()
        Image.new("RGB", (600, 400), "white").save(buf, "PNG")
        return image_gen.ImageResult(png=buf.getvalue(), width=600, height=400, latency=0.1, cost=0.01)

    monkeypatch.setattr(image_gen, "generate", fake_generate)
    updated, report = visual_progress.enrich(
        deck, theme, fake_ask, {"id": "gemini", "type": "gemini", "api_key": "k"}, "gemini-img"
    )
    assert report["illustrated"] == 1
    assert len(updated.slides[0].figures) == 1
    assert updated.slides[0].figures[0].vision_kind == "illustration"
    assert (folder / updated.slides[0].figures[0].file).exists()


def test_deck_style_extractor_and_top_right_logo_and_faithful_toggle(tmp_path):
    import io
    import pymupdf
    from PIL import Image
    from app.schemas.wizard import ProjectCreate
    from app.services.run_settings import build_knobs
    from pipeline import deck_style, logo as logo_tools, render
    from pipeline.schemas import SlideSpec, Theme

    # Build a synthetic PDF matching the doctor's burgundy cover + top-right logo + long rule + dashed cards.
    pdf_path = tmp_path / "doctor_style.pdf"
    cover_logo_buf = io.BytesIO()
    Image.new("RGBA", (120, 48), (255, 255, 255, 255)).save(cover_logo_buf, format="PNG")
    content_logo_buf = io.BytesIO()
    Image.new("RGBA", (120, 48), (132, 1, 50, 255)).save(content_logo_buf, format="PNG")

    with pymupdf.open() as doc:
        p1 = doc.new_page(width=720, height=405)
        p1.draw_rect(p1.rect, fill=(132 / 255, 1 / 255, 50 / 255), color=None)
        p1.insert_image(pymupdf.Rect(40, 20, 180, 68), stream=cover_logo_buf.getvalue())
        p1.insert_text((40, 240), "EECE 503P: Agentic Systems", fontsize=28, color=(1, 1, 1))
        for pno in (2, 3):
            pg = doc.new_page(width=720, height=405)
            pg.draw_rect(pymupdf.Rect(0, 0, 720, 8), fill=(132 / 255, 1 / 255, 50 / 255), color=None)
            pg.insert_image(pymupdf.Rect(560, 14, 700, 62), stream=content_logo_buf.getvalue())
            pg.insert_text((36, 48), f"Chapter Topic {pno}", fontsize=22, color=(0, 0, 0))
            pg.draw_rect(pymupdf.Rect(36, 56, 460, 60), fill=(132 / 255, 1 / 255, 50 / 255), color=None)
            pg.draw_rect(pymupdf.Rect(40, 140, 240, 240), color=(132 / 255, 1 / 255, 50 / 255), dashes="[4 4] 0")
            pg.insert_text((36, 120), "Body point explaining generative models.", fontsize=14, color=(0.3, 0.3, 0.3))
            pg.insert_text((28, 385), "EECE 503P: Agentic Systems", fontsize=10, color=(0.35, 0.35, 0.35))
        doc.save(pdf_path)

    style = deck_style.extract_from_pdf(pdf_path, web_logo_fallback=False)
    assert style.colors[0] == "#840132"
    assert style.logo_place == "cover_top_right"
    assert style.content_logo_png is not None and style.cover_logo_png is not None
    assert style.footer == "course"
    assert style.details["cover_solid"] and style.details["long_rule"] and style.details["dashed_cards"]
    assert "dashed var(--primary)" in style.css

    # Render cover and content slide using extracted style + cover_top_right logos.
    theme = Theme(primary=style.colors[0], accent=style.colors[1], text=style.colors[2], background=style.colors[3])
    logo_uri = logo_tools.data_uri(style.content_logo_png)
    cover_uri = logo_tools.data_uri(style.cover_logo_png)
    cover_html = render.render_slide(
        SlideSpec(layout="title", title="BMEN 610", subtitle="Origin of Biopotentials"),
        theme, 1, 2, template_css=style.css, logo=logo_uri, cover_logo=cover_uri, logo_place=style.logo_place,
    )
    body_html = render.render_slide(
        SlideSpec(layout="bullets", title="Origins", items=["Cell resting potential"]),
        theme, 2, 2, template_css=style.css, logo=logo_uri, cover_logo=cover_uri, logo_place=style.logo_place,
        footer="BMEN 610",
    )
    assert 'class="cover-logo"' in cover_html and cover_uri in cover_html
    assert 'class="head-logo"' in body_html and logo_uri in body_html

    # Faithful mode toggle keeps enhancement='faithful' (no rewriting).
    knobs = build_knobs(ProjectCreate.model_validate({
        "course_id": "5aa41c26-895c-45d9-915f-1a072442fc53",
        "deck_id": "9ab1b43f-0e92-436f-b60e-9ca9b4edd828",
        "title": "BMEN Faithful",
        "mode": "pdf_slides",
        "slides": [1, 2],
        "look": {"colors": style.colors},
        "slides_ai": {"change_level": "faithful"},
    }))
    assert knobs["enhancement"] == "faithful"


def test_clean_logo_strips_solid_padding_box_and_keeps_crisp_white_alpha():
    import io
    import numpy as np
    from PIL import Image, ImageDraw
    from pipeline import deck_style, logo as logo_tools

    # Simulate the doctor's cover logo: a huge opaque burgundy box with a crisp white seal in the center.
    padded = Image.new("RGBA", (800, 450), (132, 0, 50, 255))
    draw = ImageDraw.Draw(padded)
    draw.ellipse((220, 150, 340, 270), fill=(255, 255, 255, 255))
    draw.rectangle((370, 175, 580, 245), fill=(255, 255, 255, 255))
    buf = io.BytesIO()
    padded.save(buf, format="PNG")

    cleaned = deck_style._clean_logo_png(buf.getvalue(), for_dark_cover=True)
    w, h = logo_tools.size(cleaned)
    assert w < 420 and h < 160, f"Expected tight crop removing massive solid padding, got {(w, h)}"
    arr = np.array(Image.open(io.BytesIO(cleaned)).convert("RGBA"))
    assert int(arr[0, 0, 3]) == 0, "Corner background must become fully transparent"
    assert int(arr[h // 2, 60, 3]) == 255 and tuple(arr[h // 2, 60, :3]) == (255, 255, 255)

    # Monochrome white synthesis from a coloured transparent logo preserves alpha cleanly.
    coloured = Image.new("RGBA", (300, 100), (0, 0, 0, 0))
    ImageDraw.Draw(coloured).rectangle((20, 20, 280, 80), fill=(132, 0, 50, 255))
    cbuf = io.BytesIO()
    coloured.save(cbuf, format="PNG")
    white_ver = deck_style._make_white_logo_png(cbuf.getvalue())
    warr = np.array(Image.open(io.BytesIO(white_ver)).convert("RGBA"))
    assert int(warr[0, 0, 3]) == 0
    assert int(warr[50, 150, 3]) == 255 and tuple(warr[50, 150, :3]) == (255, 255, 255)
    assert deck_style._detect_institution_name(["American University of Beirut — Maroun Semaan Faculty"]) == "American University" or "University" in deck_style._detect_institution_name(["American University of Beirut"])

    # Exact Office/PDF font detection & offline CSS generation (Calibri, Arial, Times New Roman, etc.).
    from collections import Counter
    from pipeline import fonts
    assert deck_style._map_font(Counter({"BCDEEE+Calibri": 800, "BCDEEE+Calibri-Bold": 200})) == "Calibri"
    assert deck_style._map_font(Counter({"ArialMT": 1200, "Arial-BoldMT": 400})) == "Arial"
    assert deck_style._map_font(Counter({"TimesNewRomanPSMT": 900})) == "Times New Roman"
    assert '"Calibri"' in fonts.font_css("Calibri")
    assert '"Arial"' in fonts.font_css("Arial")


def test_pptx_dashed_borders_smartart_hexagons_blocks_footer_guard_and_pptx_extract(tmp_path):
    import io
    from pptx import Presentation
    from pptx.enum.dml import MSO_LINE_DASH_STYLE
    from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
    from pipeline import deck_style, pptx_export, render
    from pipeline.checks.layout import LayoutChecker
    from pipeline.schemas import SlideSpec, Theme

    theme = Theme(primary="#840031", accent="#a6476b", background="#ffffff", text="#111111")
    dashed_css = deck_style.build_style_css({
        "top_strip_px": 10, "dark_title": True, "gray_body": True, "title_px": 39,
        "body_px": 24, "long_rule": True, "dashed_cards": True, "cover_solid": True,
    })
    assert "var(--muted)" in dashed_css and "ul.cards>li ul.sub" in dashed_css

    # 1. Dashed rounded cards must export with MSO_LINE_DASH_STYLE.DASH (not solid rectangles).
    card_spec = SlideSpec(
        layout="cards",
        title="Clinical Symptoms and Epilepsy Periods",
        items=[
            {"text": "Ictal Period", "sub": ["Obvious clinical symptoms", "Abnormal brain discharges"]},
            {"text": "Pre-ictal Period", "sub": ["Asymptomatic interval", "Key for prediction"]},
        ],
    )
    # 2. PowerPoint SmartArt Basic Block List & Alternating Hexagons export as native AutoShapes.
    blocks_spec = SlideSpec(
        layout="blocks",
        title="Epilepsy Prediction Pipeline Themes",
        items=["Signal Filtering", "Time Domain", "Frequency Domain", "Nonlinear Entropy", "Brain Network"],
    )
    hex_spec = SlideSpec(
        layout="hexagons",
        title="EEG Feature Domains",
        items=["Time", "Frequency", "Time-Frequency", "Nonlinear"],
    )
    html_cards = render.render_slide(card_spec, theme, 1, 3, template_css=dashed_css, footer="BMEN 610 · test", font_name="Arial")
    html_blocks = render.render_slide(blocks_spec, theme, 2, 3, template_css=dashed_css, footer="BMEN 610 · test", font_name="Arial")
    html_hex = render.render_slide(hex_spec, theme, 3, 3, template_css=dashed_css, footer="BMEN 610 · test", font_name="Arial")

    with LayoutChecker() as browser:
        if not browser.available:
            return
        # Footer collision rule must FAIL when a tall card intrudes into the footer band.
        tall_card_spec = SlideSpec(
            layout="cards",
            title="Clinical Symptoms and Epilepsy Periods",
            items=[
                {"text": "Ictal Period", "sub": [f"Long clinical symptom line {i} describing epileptic seizure activity" for i in range(8)]},
                {"text": "Pre-ictal Period", "sub": [f"Long pre-ictal detail line {i} ahead of seizure onset" for i in range(8)]},
            ],
        )
        tall_html = render.render_slide(tall_card_spec, theme, 9, 41, template_css=dashed_css, footer="BMEN 610 · test", font_name="Arial")
        tall_data, _, _ = browser.measure(tall_html, 14)
        assert tall_data and (tall_data["overflow"] or tall_data["overlaps"]), (
            f"Expected strict footer-overlap/overflow rule to catch colliding card, got {tall_data}"
        )

        # Clean SmartArt & dashed cards export cleanly to PPTX.
        pptx_bytes = pptx_export.build([html_cards, html_blocks, html_hex], browser)

    prs = Presentation(io.BytesIO(pptx_bytes))
    assert len(prs.slides) == 3
    s1_dashes = [
        s.line.dash_style for s in prs.slides[0].shapes
        if s.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and s.auto_shape_type == MSO_SHAPE.ROUNDED_RECTANGLE
    ]
    assert MSO_LINE_DASH_STYLE.DASH in s1_dashes, f"Expected dashed rounded cards in PPTX, got {s1_dashes}"
    s3_shapes = [s.auto_shape_type for s in prs.slides[2].shapes if s.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE]
    assert MSO_SHAPE.HEXAGON in s3_shapes, f"Expected native MSO_SHAPE.HEXAGON SmartArt shapes, got {s3_shapes}"

    # 3. Direct PPTX template extraction reads exact colours, font, and dashed cards from OpenXML.
    sample_pptx = tmp_path / "doctor_template.pptx"
    sample_pptx.write_bytes(pptx_bytes)
    extracted = deck_style.extract_from_pptx(sample_pptx, web_logo_fallback=False)
    assert extracted.font == "Arial"
    assert extracted.details["dashed_cards"] is True
    assert extracted.colors[0] == "#840031"
    # Embedded font-family travels inside the template CSS itself so picking the template migrates the font!
    assert 'font-family:"Arial"' in extracted.css


def test_llm_vision_style_and_wording_guide_extraction_and_prompt_injection(tmp_path, monkeypatch):
    import json
    from pathlib import Path
    from pipeline import deck_style, knobs as knobs_mod, llm as llm_mod, pipeline as pipe
    from pipeline.llm import LLMResult
    from pipeline.schemas import Deck, Paragraph, SlideElement, SlideIR, Theme

    # Use real aub.pptx if present, otherwise synthesize a small deck.
    aub = Path("pipeline/pptx_templates/aub.pptx")
    assert aub.exists()

    def fake_call_llm(provider, model, system, user_text, images, knobs, context=None):
        assert "Reference deck:" in user_text
        return LLMResult(
            text=json.dumps({
                "secondary_accent": "#1e7b45",
                "font": "Arial",
                "card_style": "left_bar",
                "dark_title": True,
                "gray_body": False,
                "cover_solid": True,
                "writing_tone": "concise engineering lecture notes",
                "style_guide": "Open sections with solid burgundy dividers. Use crisp 6-10 word bullets with bold lead-in terms and green callout highlights.",
            }),
            input_tokens=300,
            output_tokens=110,
        )

    monkeypatch.setattr(llm_mod, "call_llm", fake_call_llm)
    style = deck_style.extract_from_file(
        aub,
        web_logo_fallback=False,
        llm_provider={"id": "gemini", "type": "openai", "api_key": "k"},
        llm_model="gemini-test",
    )
    assert style.colors[0] == "#840132"
    assert style.colors[1] == "#1e7b45"
    assert style.font == "Arial"
    assert 'font-family:"Arial"' in style.css
    assert "var(--accent)" in style.css
    assert "bold lead-in terms" in style.style_guide

    # Verify style_guide is injected into the slide-generation system prompt cleanly.
    deck = Deck(id="d", name="Test", kind="pdf", slides=[
        SlideIR(number=1, title="Intro", elements=[SlideElement(id="e1", kind="text", text="AUB ECG", paragraphs=[Paragraph(text="AUB ECG")])])
    ])
    theme = Theme(primary=style.colors[0], accent=style.colors[1], text=style.colors[2], background=style.colors[3])
    knobs = {
        **knobs_mod.defaults(),
        "output_mode": "template",
        "enhancement": "diagrams",
        "style_guide": style.style_guide,
    }
    sys_prompt, _, _ = pipe.build_prompt(deck, deck.slides, theme, knobs)
    assert "Lecturer writing & presentation style guide" in sys_prompt
    assert "bold lead-in terms" in sys_prompt


def test_proba_math_integrals_differentials_and_split_prevents_micro_fragmentation():
    from pipeline import board_math, split

    # Integrals without '=', differentials (dx/dy), function denominators h(1), and conditional P(X | Y = 1).
    cases = [
        "Evaluate inner integral: k ∫_0^1 ((x^3) / 3 + y^2 x) dy",
        "Simplify expression: k ∫_0^1 (1 / 3 + y^2) dy",
        "∫_0^1 ∫_0^1 k(x^2 + y^2) dx dy = 1",
        "P(0 < X ≤ 2) = F(2) - F(0) = 0.749",
        "P(X | Y = 1) = f(x, 1) / h(1) = 0.99",
    ]
    for line in cases:
        html = board_math.inline_html(line)
        assert "<math" in html, f"Expected MathML for {line!r}, got {html!r}"
        assert "∫_" not in html and "<msub><mi>d</mi>" not in html, f"Corrupted integral/differential in {html!r}"
    assert r"\frac{f(x, 1)}{h(1)}" in board_math.to_latex("P(X | Y = 1) = f(x, 1) / h(1) = 0.99")
    # Space-separated integral/evaluation limits ("∫ 0^1", "| 0^1", "| 0 → 1") must stay subscripted & unsplit.
    assert r"\int_{0}^{1}" in board_math.to_latex("∫ 0^1 ∫ 0^1 k(x^2 + y^2) dx dy = 1")
    assert r"|_{0}^{1}" in board_math.to_latex("k(y/3 + y^3/3) | 0^1 = 1")
    eval_html = board_math.inline_html("g(x) = ∫ 0^1 (3/2)(x^2 + y^2) dy = (3/2)x^2 y | 0 → 1 = (3/2)x^2 + 1/2")
    assert eval_html.count("<math") == 1 and " | " not in eval_html

    # split.fit must NEVER halve short 3-line slides into sparse 1-line micro-slides.
    lines = [{"id": f"1.{i}", "text": f"Short math step {i}"} for i in range(1, 5)]
    rows = [{"title": "Exercise 1: Joint Setup", "lines": ["1.1", "1.2", "1.3"], "figures": [], "picture": ""}]
    fitted, cuts = split.fit(rows, lines, fits=lambda *_: False, limit=200)
    assert cuts == 0 and len(fitted) == 1
