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
    assert knobs["deck_context"] == "outline"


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
