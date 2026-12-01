"""What a voice reads (readable.py) and the beats code narrates (video.book_narration). Run c87547d00f88, an
amplifier PDF: the voice read a circuit's labels and a formula's pieces ("V. 1. Circuit: Vcc Vcc. Vcc. V1 15...")
and two beats of one slide read the same lines."""
from pipeline import readable, video
from pipeline.schemas import SlideElement, SlideIR


def test_labels_and_pieces_of_formulas_are_not_read():
    for soup in ("V. 1. Circuit: Vcc Vcc. Vcc. V1 15. Vout.", "R1 27k", "\x03 = 100", "V. mA. mV. (1). I. g. T.",
                 "Vth 36 .1 15 7.2 27", "0.00 500.00u 1.00m 1.50m 2.00m", "VB"):
        assert not readable.speakable(soup), soup
    for line in ("(1) Treat the capacitor as an open-circuit", "(4) Solve for ic:", "Notice that IC IE!",
                 "(6) Determine IE: IE = VE/RE = 0.66V/1k\x01 = 0.66mA", "Vin = 0.5 sin(2 πft)"):
        assert readable.speakable(line), line


def test_the_voice_says_formulas_in_words_and_no_broken_symbols():
    said = readable.for_voice("(6) Determine IE: IE = VE/RE = 0.66V/1k\x01 = 0.66mA")
    assert said == "Determine IE: IE equals VE over RE equals 0.66 volts over 1 k equals 0.66 milliamps"
    assert readable.for_voice("Rth = R1||R2, (β+1)RE >> Rth, f = 1kHz") == (
        "Rth equals R1 in parallel with R2, ( beta plus 1)RE much greater than Rth, f equals 1 kilohertz")
    assert readable.for_voice("Vin = 0.5 sin(2 πft)") == "Vin equals 0.5 sine(2 pi ft)"
    assert "\x01" not in readable.for_voice("a\x01b") and readable.for_voice("its reactance ( ) is") == "its reactance is"
    assert readable.for_voice("Go [[a]]here = there") == "Go [[a]]here equals there"           # marks stay


def _slide():
    lines = ["V1 15", "Vout", "R1 27k", "(1) Treat the capacitor as an open-circuit for DC",
             "(2) Determine the Thevenin voltage of the divider", "(3) Determine the Thevenin resistance of the divider",
             "(4) Solve for the small signal gain of the amplifier", "(5) Find the output of the amplifier"]
    return SlideIR(number=1, title="Amplifier", elements=[SlideElement(id=f"e{k}", kind="text", text=t) for k, t in enumerate(lines)])


def test_two_sections_of_one_slide_read_different_lines_and_never_labels():
    spec = {"title": "Amplifier", "sections": [
        {"heading": "DC analysis: Thevenin divider", "source_slides": [1], "items": [{"title": "Thevenin voltage of the divider"}]},
        {"heading": "Small signal amplifier output", "source_slides": [1], "items": [{"title": "gain of the amplifier"}]}]}
    used: set[str] = set()
    first = video.book_narration({"section": 1}, spec, [_slide()], "Amplifier", 60, False, used)
    second = video.book_narration({"section": 2}, spec, [_slide()], "Amplifier", 60, False, used)
    assert "Thevenin" in first["say"] and "Thevenin" not in second["say"] and "gain" in second["say"]
    assert not any(label in first["say"] + second["say"] for label in ("V1 15", "R1 27k", "Vout"))
    assert first["narrated_by"] == second["narrated_by"] == "code"


def test_a_section_with_nothing_readable_says_its_heading():
    spec = {"title": "Amplifier", "sections": [{"heading": "Circuit", "source_slides": [2], "items": []}]}
    slide = SlideIR(number=2, title="", elements=[SlideElement(id="x", kind="text", text="R1 27k")])
    assert video.book_narration({"section": 1}, spec, [slide], "Amplifier", 60, False)["say"] == "Circuit."


def test_subscripts_and_signs_are_said_in_words():
    from pipeline import readable

    said = readable.for_voice("v_BE ≠ V_{CE} -> I_C")
    assert "_" not in said and "≠" not in said
    assert "v BE is different from V CE gives I C" == said


def test_the_words_for_the_ear_keep_numbers_and_marks():
    from pipeline import video

    said = "First [[a]]Vth is 1.36V, so v_BE ≈ 0.7V."
    assert video.ear_check(said, "First [[a]] the Thevenin voltage is 1.36 volts, so the base to emitter voltage is about 0.7 volts.") is None
    assert video.ear_check(said, "First the Thevenin voltage is 1.36 volts.") == "marks moved or lost"
    assert video.ear_check(said, "First [[a]] the Thevenin voltage is 1.4 volts, about 0.7 volts.") == "numbers changed"


def test_a_refused_rewrite_is_said_by_code():
    from types import SimpleNamespace
    from pipeline import video

    beats = [{"say": "VBE is 0.7V."}, {"say": "IC is 2mA."}]
    reply = '{"spoken": ["The base to emitter voltage is 0.7 volts.", "The collector current is 5 milliamps."]}'
    ears, notes = video.for_the_ear(beats, lambda s, u, c: SimpleNamespace(text=reply, input_tokens=1, output_tokens=1))
    assert ears[0].startswith("The base to emitter") and ears[1] is None and len(notes) == 1


def test_a_bracketed_superscript_is_an_index_not_a_power():
    """Row R107: 'Θ21⁽²⁾' was said and captioned as 'Θ21⁽ squared ⁾'."""
    from pipeline import readable
    assert readable.for_voice("Θ21⁽²⁾ = 0.4") == "Theta 21 superscript 2 equals 0.4"
    assert readable.for_voice("x² + y³") == "x squared plus y cubed"
    assert readable.for_voice("10⁻³ A") == "10 to the power -3 A"
    assert readable.for_voice("x¹⁰") == "x to the power 10"
    assert readable.for_voice("∂J/∂a") == "partial J over partial a"


def test_a_layer_index_is_not_a_power_and_products_are_said():
    """Phase 6: 'Z_1^(2)' was said 'Z 1 to the power (2)' and '*' was not said at all."""
    from pipeline import readable
    assert readable.for_voice("Z_1^(2) = (0.5 * 0.1) + 0.4") == "Z 1 superscript 2 equals (0.5 times 0.1) plus 0.4"
    assert readable.for_voice("Θ_11^(1) * a_1^(1)") == "Theta 11 superscript 1 times a 1 superscript 1"
    assert readable.for_voice("1 / (1 + e^(-0.48))") == "1 over (1 plus e to the power (-0.48))"


def test_captions_keep_the_books_symbols_at_the_voices_timing():
    """The setting promises captions keep the book's symbols; they showed the voice's words."""
    from pipeline import video
    from pipeline.checks.narration import spoken
    from pipeline import readable
    say = "First, [[a]]Z_1^(2) = (0.5 * 0.1) + (0.1 * 0.3) + 0.4 = 0.48."
    voice = spoken(readable.for_voice(say))
    words = [(w, i * 0.3, i * 0.3 + 0.25) for i, w in enumerate(voice.split())]
    cues = video._book_cues(video.beat_cues(words, voice, "", len(words) * 0.3), {"say": say, "explain": ""})
    assert " ".join(c["text"] for c in cues) == spoken(say)
    assert all("superscript" not in c["text"] and "equals" not in c["text"] for c in cues)
    assert [c["at"] for c in cues] == [c["at"] for c in video.beat_cues(words, voice, "", len(words) * 0.3)]
