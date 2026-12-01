"""Teacher narration (narration_style "teacher"): the voice explains in its own words, its numbers and names are
the book's, and the beats in its own words wait for the lecturer. Run 009334b07075 (amplifier): the book style
read headings ("Let us begin with 2. DC Analysis Steps")."""
from pipeline import video
from pipeline.checks.narration import check_script, symbols

BOOK = ["(2) Determine the Open-Circuit (Thevenin) Voltage of the divider: Vth = 2.7k / (27k + 2.7k) x 15V = 1.36V",
        "(5) Determine VE: VE = VB - VBE = 1.36V - 0.7V = 0.66V", "R1 27k", "R2 2.7k", "T1 2N3904"]


def run(say, teacher=True, words=45):
    beats = [{"section": 1, "say": say, "marks": {}, "explain": ""}]
    checks, _ = check_script(beats, BOOK, "", {}, 0.8, 360, 0.4, True, headings=["DC Analysis"], teacher=teacher,
                             beat_words=words)
    return {c["name"]: c for c in checks}


def test_a_teacher_explains_in_its_own_words_with_the_books_numbers():
    found = run("The divider sets the base voltage, so we find Vth: 2.7k over 27k plus 2.7k, times 15V, which is 1.36V.")
    assert found["narration_source"]["status"] == "pass"
    assert found["ai_text"]["status"] == "warn" and found["ai_text"]["taught"] == [1]      # waits for approval
    assert run("The divider sets the base voltage, so we find Vth.", teacher=False)["narration_source"]["status"] == "fail"


def test_a_number_or_a_name_not_in_the_book_is_refused():
    assert "changed_number" in str(run("So Vth is about 1.4V, a little above VE.")["narration_source"]["findings"])
    assert "changed_symbol" in str(run("The divider sets VCE so that Vth is 1.36V.")["narration_source"]["findings"])
    assert symbols("R1, VB, 2N3904 and 1.36V") == ["R1", "VB", "2N3904"]


def test_ocr_spacing_of_a_subscript_still_counts_as_the_books_name():
    checks, _ = check_script([{"section": 1, "say": "Next we find VRC across the resistor using the current.", "marks": {},
                               "explain": ""}], ["(8) Find voltage across RC: V RC = IC RC"], "", {}, 0.8, 360, 0.4, True,
                             teacher=True, beat_words=45)
    assert not any(f["kind"] == "changed_symbol" for c in checks for f in c.get("findings", []))


def test_a_long_worked_example_is_cut_into_beats_by_code_not_shortened():
    say = ("[[a]]First the divider gives Vth, which is 1.36V. Then VE is 1.36V minus 0.7V, so 0.66V. "
           "Next the current follows from VE over the resistor. Finally we check the region.")
    beats = video.split_long([{"section": 1, "say": say, "marks": {"a": {"highlight": "divider"}}, "explain": "why"}], 14)
    assert len(beats) >= 3 and " ".join(b["say"] for b in beats) == say
    assert beats[0]["marks"] == {"a": {"highlight": "divider"}} and all(not b["marks"] for b in beats[1:])
    assert beats[0]["explain"] == "why" and all(b["explain"] == "" for b in beats[1:])
    assert all(b["section"] == 1 for b in beats)


def test_a_script_that_repeats_the_beats_key_keeps_every_beat():
    reply = ('{"beats": [{"section": 0, "say": "Welcome."}], "beats": [{"section": 1, "say": "First the circuit."}], '
             '"beats": [{"section": 2, "say": "Then the DC analysis."}]}')
    beats, problems = video.parse_script(reply, 2)
    assert [b["section"] for b in beats] == [0, 1, 2] and problems == []


def test_a_list_named_in_one_breath_is_rushed():
    # Logarithms sheet: five rules in one beat of 15 seconds.
    from pipeline import video

    spec = {"sections": [{"heading": "Laws", "items": [{"text": f"rule {k}"} for k in range(5)]}]}
    fast = [{"section": 1, "say": "The product, quotient, power, change of base and identity rules turn work into sums."}]
    check = video.pace_check(fast, spec)
    assert check["status"] == "fail" and "5 things" in check["findings"][0]["detail"]
    slow = [{"section": 1, "say": " ".join(["word"] * video.PACE_WORDS)} for _ in range(5)]
    assert video.pace_check(slow, spec)["status"] == "pass"


def test_subscripts_and_powers_stay_in_place_when_a_pdf_line_is_read():
    from pipeline import ingest

    def span(text, y, size=12.0, flags=0):
        return {"text": text, "origin": (0, y), "size": size, "flags": flags}

    line = [span("log", 210), span("b", 215.5, 10.7), span("(x) = y ⟺ b", 210), span("y", 204.8, 10.7, 1),
            span(" = x", 210)]
    assert ingest.script_text(line) == "log_b(x) = y ⟺ b^y = x"
    ten = [span("log", 287), span("10", 291.5, 9.0), span("(100) = 2 because 10", 287), span("2", 282.5, 9.0, 1)]
    assert ingest.script_text(ten) == "log_{10}(100) = 2 because 10²"


def test_a_scene_without_heading_shows_the_section_before_and_a_page_names_its_chapter_by_its_first_title():
    from pipeline import chapters, video

    spec = {"sections": [{"heading": "1. What Is a Logarithm?"}, {"heading": ""}, {"heading": "2. Laws"}]}
    assert video.heading_of(spec, 2, "Chapter") == "1. What Is a Logarithm?"
    assert video.heading_of({"sections": [{"heading": ""}]}, 1, "Chapter") == "Chapter"
    found = chapters.ranges([(1, "1. What Is a Logarithm?"), (1, "3. Common Special Bases"), (2, "4. Solve")], 2)
    assert [c["title"] for c in found] == ["1. What Is a Logarithm?", "4. Solve"]


def test_every_video_has_its_outline_on_the_cover_a_question_scene_and_a_closing_scene():
    # Razan: the beginning, the question pauses and the end are templates, the same in every video.
    from pipeline import video, video_render
    from pipeline.schemas import Theme

    spec = {"sections": [{"heading": "1. What Is a Logarithm?"}, {"heading": ""}, {"heading": "2. Laws"},
                         {"heading": "Test", "component": "quiz",
                          "questions": [{"question": "Solve 3^x = 20?", "options": ["log", "square"], "answer_index": 0}]}]}
    assert video.outline_of(spec) == ["What Is a Logarithm?", "Laws"]
    beats = [{"section": 1, "say": "x"}, {"section": 3, "say": "y"}]
    questions = video_render.questions_of(spec, beats)
    assert questions[0]["question"] == "Solve 3ˣ = 20?"
    media = [{"audio": b"", "extension": "wav", "voice": 1.0, "marks": {}, "cues": [], "title": "a"}]
    page = video_render.page("Logs", Theme(primary="#880033", accent="#cc6677", background="#ffffff", text="#222222"),
                             media, {}, {1: "const p = panel(0);"}, {}, questions, outline=video.outline_of(spec),
                             next_title="Solving equations")
    for part in ("SS_COVER_OUTLINE()", "SS_QUESTION_SCENE(", "['end', 'The end'", '"next": "Solving equations"',
                 '"outline": ["What Is a Logarithm?", "Laws"]'):
        assert part in page, part


def test_a_row_of_equations_drawn_as_shapes_is_not_the_figure_a_video_is_about():
    # Probability sheet: "f(0,0) = C²₄/C²₉ = 0.02777, ..." drawn as shapes stayed on all 32 scenes as the circuit.
    from pipeline import video
    from pipeline.schemas import Figure

    strip = Figure(id="s1f1", file="f.png", width=868, height=144, drawn=True,
                   labels=["f(0,0) =", "𝑪_𝟗", "= 𝟎. 𝟎𝟐𝟕𝟕𝟕", "f(1,0)=", "= 𝟎. 𝟐𝟐𝟐𝟐 f(2,0) =", "𝟐^{=0.33333}"])
    circuit = Figure(id="s2f1", file="c.png", width=600, height=400, drawn=True,
                     labels=["Vcc", "15V", "R1", "27k", "R2", "2.7k", "RC", "1k", "C1", "Vout", "Q1 2N3904"])
    graph = Figure(id="s3f1", file="g.png", width=600, height=400, drawn=True, labels=["or 24sin(30)=12", "90", "30"])
    assert video.equation_picture(strip)
    assert not video.equation_picture(circuit) and not video.equation_picture(graph)


def test_the_english_ava_and_fallback_voices_stay_in_one_locale():
    from pipeline import tts

    # Natural voices only (Razan, 1 December 2026): Ava and Emma, both US English, each the other's fallback.
    ava, other = tts.EDGE_VOICES["edge_ava"], tts.EDGE_VOICES[tts.fallback_voice("edge_ava")]
    assert ava.startswith("en-US-Ava") and other.startswith("en-US-") and other != ava


def test_the_words_for_the_ear_keep_the_approved_explanation():
    say = "Count only the outcomes inside the interval, then add their probabilities."
    changed = "Comptez les resultats dans cet intervalle, puis additionnez les probabilites."
    assert video.ear_check(say, changed) == "explanation changed"
    assert video.ear_check(say, say) is None
    assert video.ear_check("First subtract the lower cumulative probability.", "First add the lower cumulative probability.")


PROBABILITY = [
    "Calculate P(0 < X <= 2) using F and f.",
    "F(1) = 0.238 + 0.535 = 0.773",
    "F(2) - F(0) = 0.987 - 0.238 = 0.749",
    "Using f: f(1)+f(2)=0.535+0.214=0.773",
]


def test_a_wrong_printed_probability_is_rejected_only_in_the_wrong_calculation():
    from pipeline.checks import math_narration

    source = math_narration.source_conflicts(PROBABILITY)
    assert source
    assert math_narration.check("Add f of 1 and f of 2 to get 0.773.", source)[0] == "arithmetic"
    assert math_narration.check("Add 0.535 and 0.214 to get 0.773.", source)[0] == "arithmetic"
    assert math_narration.check("The sum 0.535 plus 0.214 is 0.773.", source)[0] == "arithmetic"
    assert math_narration.check("Add f(1) and f(2) to get 0.749.", source) is None
    assert math_narration.check("F(1) is 0.773 because we include zero and one.", source) is None
    assert math_narration.check("Using f: f(1)+f(2)=0.535+0.214=0.773.", source)[0] == "arithmetic"
    assert math_narration.check("The running total is 0.535 + 0.214 = 0.75.", source, explain=False) is None


def test_a_math_explainer_teaches_the_step_before_reading_the_result():
    from pipeline.checks import math_narration

    assert math_narration.check("F(2) = 0.238 + 0.535 + 0.214 = 0.987.", [])[0] == "equation_dump"
    assert math_narration.check("F(2) = 0.987.", [])[0] == "equation_dump"
    assert math_narration.check("Add the probabilities of zero, one, and two because each of those counts is at most two.", []) is None


def test_unreadable_integral_symbols_are_caught_before_speech():
    from pipeline.checks import math_narration

    reason, _ = math_narration.check("We calculate \u222b\u208b\ua74f\u1d65 f(x) dx = 1.", [])
    assert reason == "unreadable_notation"


def test_math_quality_failures_go_through_script_repair():
    import json
    from pipeline.llm import LLMResult

    calls = []
    spec = {"sections": [{"heading": "Interval probabilities", "items": []}]}
    values = {"minutes": 6, "scene_words": 50, "strictness": .8, "explanations": False, "teacher": True,
              "animation": "illustrated"}
    source = PROBABILITY + ["Include counts of one and two and exclude zero for the interval probability."]

    def ask(system, user, context):
        calls.append((system, user, context))
        say = ("Include the counts of one and two to find this interval probability."
               if context["repair"] else "Add f(1) and f(2) to get 0.773.")
        return LLMResult(text=json.dumps({"beats": [{"section": 1, "say": say}]}))

    result, attempts = video.write_script(spec, "Probability", source, "", values, ask, 1)
    assert len(calls) == 2 and attempts[0]["checks"]["math_narration"] == "fail"
    assert "0.749" in calls[1][1] and "why" in calls[0][0]
    assert next(c for c in result["checks"] if c["name"] == "math_narration")["status"] == "pass"


def test_a_conditional_density_outside_the_stated_range_is_not_evaluated():
    from pipeline.checks import math_narration

    support = math_narration.rectangular_support(["f(x,y) = k(x^2 + y^2), 0 <= x <= 1, 0 <= y <= 1."])
    assert math_narration.check("The conditional density f(X/Y = 3) is 0.9.", [], support=support)[0] == "outside_support"
    assert math_narration.check("Given Y = 3 the conditional density is undefined.", [], support=support) is None
    assert math_narration.check("Find the conditional density given Y = 0.5.", [], support=support) is None
    discrete = "For the conditional probability given Y = 3, count only the matching discrete outcomes."
    assert math_narration.check(discrete, [], support=support) is None



def test_a_missing_pronunciation_reply_does_not_block_the_approved_script():
    from pipeline.llm import LLMError

    def ask(*args):
        raise LLMError("provider unavailable")

    ears, notes = video.for_the_ear([{"say": "Count the pairs in the highlighted row."}], ask)
    assert ears == [None] and notes
