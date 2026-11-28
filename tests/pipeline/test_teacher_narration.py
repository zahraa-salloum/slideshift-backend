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
