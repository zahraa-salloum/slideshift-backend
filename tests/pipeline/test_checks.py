"""Regression tests for the automatic checks.

The first three tests are the three failures the instructor pointed out on
his own generated deck: a brand red that was not the right red, text that
appeared in the footer, and overlapping content. Every new failure found
while testing should be added here in the same way.

Run with:  .venv\\Scripts\\python.exe -m pytest
"""
import pymupdf
import pytest

from pipeline import errors
from pipeline import knobs as knob_defs
from pipeline.checks import LayoutChecker, run_checks
from pipeline.checks.closeness import closeness, number_set
from pipeline.checks.colors import check_colors, parse_color
from pipeline.checks.structure import check_structure
from pipeline.checks.text_source import check_footer, check_text
from pipeline.ingest import _pdf_slide
from pipeline.pipeline import auto_nest, evaluate, marker_notes, parse_raw_html, parse_template, split_reply
from pipeline.render import render_slide
from pipeline.schemas import Paragraph, SlideElement, SlideIR, SlideSpec, Theme

THEME = Theme(primary="#840132", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")
SOURCE = ["Bubble Sort Steps", "Compare the first two elements", "Swap them if they are in the wrong order"]
UI_WORDS = ["Next", "Back", "Show answer", "Reset"]


def page(body: str, css: str = "") -> str:
    return ("<!DOCTYPE html><html><head><style>:root{--primary:#840132;--accent:#F2A541;"
            "--background:#FFFFFF;--text:#1A1A1A}body{margin:0;width:1280px;height:720px;overflow:hidden;"
            "background:var(--background);color:var(--text);font:24px Arial}" + css +
            "</style></head><body>" + body + "</body></html>")


GOOD_BODY = ("<h1 style='color:var(--primary)'>Bubble Sort Steps</h1><ul><li>Compare the first two elements</li>"
             "<li>Swap them if they are in the wrong order</li></ul>")


@pytest.fixture(scope="module")
def browser():
    with LayoutChecker() as checker:
        yield checker


def status(checks: list[dict], name: str) -> str:
    return next(check["status"] for check in checks if check["name"] == name)


# ------------------------------------------------ the instructor's examples
def test_wrong_brand_red_is_caught():
    html = page(GOOD_BODY.replace("var(--primary)", "#A00000"))
    result = check_colors(html, THEME.colors(), tolerance=6, allow_neutrals=False)
    assert result["status"] == "fail"
    assert "#A00000" in result["findings"][0]["detail"]


def test_slightly_wrong_red_is_caught_but_exact_red_passes():
    near = check_colors(page(GOOD_BODY.replace("var(--primary)", "#8C0A3A")), THEME.colors(), 6, False)
    exact = check_colors(page(GOOD_BODY.replace("var(--primary)", "#840132")), THEME.colors(), 6, False)
    assert near["status"] == "fail"
    assert exact["status"] == "pass"


def test_added_footer_is_caught():
    html = page(GOOD_BODY + "<footer>Prepared by the AI assistant, Fall 2026</footer>")
    added, lost = check_text(html, SOURCE, 0.85, UI_WORDS)
    assert added["status"] == "fail"
    assert "footer" in added["findings"][0]["detail"]
    assert lost["status"] == "pass"


def test_footer_text_in_a_div_gets_its_own_check():
    # Raw HTML rarely uses a real <footer> tag. A div named "footer" is the same failure.
    html = page(GOOD_BODY + "<div class='slide-footer'>Prepared by the AI assistant</div>")
    footer = check_footer(html, SOURCE, 0.85, UI_WORDS)
    assert footer["status"] == "fail"
    assert "Prepared by the AI assistant" in footer["findings"][0]["detail"]
    added, _ = check_text(html, SOURCE, 0.85, UI_WORDS)
    assert "footer" in added["findings"][0]["detail"]


def test_slide_text_and_page_number_in_the_footer_pass():
    html = page(GOOD_BODY + "<footer>Bubble Sort Steps</footer><div id='pagefooter'>3 / 12</div>")
    assert check_footer(html, SOURCE, 0.85, UI_WORDS)["status"] == "pass"
    assert check_footer(page(GOOD_BODY), SOURCE, 0.85, UI_WORDS)["summary"] == (
        "The slide number on the right, as the course set")


# The lecturer: the footer must be the one the course chose, the same in every chapter. The course line
# ("CMPS 200 · Chapter 1") is written by code on the left, the slide number on the right.
def test_the_course_footer_is_on_the_left_and_passes_the_checks():
    spec = SlideSpec(layout="bullets", title="Bubble Sort Steps",
                     items=[{"text": "Compare the first two elements"}])
    html = render_slide(spec, THEME, 3, 17, footer="CMPS 200 · Chapter 1")
    assert '<div class="foot-course">CMPS 200 · Chapter 1</div><div class="pageno">3 / 17</div>' in html
    footer = check_footer(html, SOURCE, 0.85, UI_WORDS, "CMPS 200 · Chapter 1")
    assert footer["status"] == "pass" and footer["label"] == "Footer as set"
    assert footer["summary"].startswith('"CMPS 200 · Chapter 1" on the left')
    added, _ = check_text(html, SOURCE, 0.85, UI_WORDS + ["CMPS 200 · Chapter 1"])
    assert added["status"] == "pass"
    # Without the course line the slide has the number alone, and a footer the AI added still fails.
    plain = render_slide(spec, THEME, 3, 17)
    assert '<div class="foot-course"' not in plain and '<div class="pageno">3 / 17</div>' in plain
    extra = page(GOOD_BODY + "<div class='slide-footer'>Prepared by the AI assistant</div>")
    assert check_footer(extra, SOURCE, 0.85, UI_WORDS, "CMPS 200 · Chapter 1")["status"] == "fail"


def test_overlapping_content_is_caught(browser):
    if not browser.available:
        pytest.skip(browser.reason)
    html = page(GOOD_BODY + "<div style='position:absolute;left:40px;top:80px;width:500px;"
                            "background:var(--accent)'>Compare the first two elements</div>")
    checks, _ = run_checks(html, SOURCE, THEME.colors(), knob_defs.defaults(), browser)
    layout = next(check for check in checks if check["name"] == "layout")
    assert layout["status"] == "fail"
    assert any(finding["kind"] == "overlap" for finding in layout["findings"])


# ------------------------------------------------------------- other checks
def test_clean_page_passes_everything(browser):
    checks, _ = run_checks(page(GOOD_BODY), SOURCE, THEME.colors(), knob_defs.defaults(), browser)
    for check in checks:
        assert check["status"] in ("pass", "skipped"), check


def test_content_outside_the_slide_is_caught(browser):
    if not browser.available:
        pytest.skip(browser.reason)
    html = page(GOOD_BODY + "<p style='margin-top:900px'>Swap them if they are in the wrong order</p>")
    checks, _ = run_checks(html, SOURCE, THEME.colors(), knob_defs.defaults(), browser)
    assert status(checks, "layout") == "fail"


def test_external_file_is_blocked_and_reported(browser):
    if not browser.available:
        pytest.skip(browser.reason)
    html = page(GOOD_BODY).replace("<style>", '<link rel="stylesheet" href="https://example.com/x.css"><style>')
    checks, _ = run_checks(html, SOURCE, THEME.colors(), knob_defs.defaults(), browser)
    layout = next(check for check in checks if check["name"] == "layout")
    assert any(finding["kind"] == "external" for finding in layout["findings"])


def test_lost_text_is_caught():
    html = page("<h1>Bubble Sort Steps</h1><ul><li>Compare the first two elements</li></ul>")
    _, lost = check_text(html, SOURCE, 0.85, UI_WORDS)
    assert lost["status"] == "fail"


# ---------------------------------------------------------------- numbers
# One changed number in a long line used to pass: 1 wrong word in 10 is 90% coverage.
DATED = ["Bubble Sort Steps", "Bubble sort was first analysed in 1956 by Edward Friend in a paper"]


def test_changed_number_is_caught_even_when_the_words_match():
    html = page("<h1>Bubble Sort Steps</h1><p>Bubble sort was first analysed in 1957 by Edward Friend in a paper</p>")
    added, lost = check_text(html, DATED, 0.85, UI_WORDS)
    assert added["status"] == "fail"
    assert added["findings"][0]["kind"] == "changed_number" and "1957" in added["findings"][0]["detail"]
    assert lost["status"] == "fail"
    assert any(finding["kind"] == "lost_number" and "1956" in finding["detail"] for finding in lost["findings"])


def test_a_number_alone_in_a_table_cell_is_checked_but_a_page_number_is_not():
    cell = page("<h1>Bubble Sort Steps</h1><p>Bubble sort was first analysed in 1956 by Edward Friend in a paper</p>"
                "<table><tr><td>2020</td></tr></table><div>4 / 9</div>")
    added, lost = check_text(cell, DATED, 0.85, UI_WORDS)
    assert [finding["kind"] for finding in added["findings"]] == ["changed_number"]
    assert "2020" in added["findings"][0]["detail"]
    assert lost["status"] == "pass"


def test_numbers_are_compared_whole():
    numbers = number_set(["Pi is 3.14 and a lap is 1,500 metres"])
    assert numbers == {"3.14", "1500"}
    assert "3.15" not in numbers and "14" not in numbers


# -------------------------------------------------------------- closeness
def test_closeness_drops_when_the_order_is_scrambled():
    source = ["Compare the first two elements", "Swap them if they are in the wrong order"]
    kept = closeness(source, source)
    scrambled = closeness(source, [" ".join(reversed(" ".join(source).split()))])
    assert kept == {"score": 1.0, "words": 1.0, "order": 1.0, "numbers": 1.0}
    assert scrambled["words"] == 1.0 and scrambled["order"] < 0.5 and scrambled["score"] < kept["score"]


def test_closeness_counts_numbers_and_sits_beside_pass_or_fail():
    html = page("<h1>Bubble Sort Steps</h1><p>Bubble sort was first analysed in 1957 by Edward Friend in a paper</p>")
    _, lost = check_text(html, DATED, 0.85, UI_WORDS)
    assert lost["closeness"]["numbers"] == 0.0
    assert lost["closeness"]["words"] > 0.9
    assert "Closeness" in lost["summary"]


def test_template_steps_need_two_items_and_tables_need_even_rows():
    one_step = SlideSpec(layout="steps", items=["Compare the first two elements"])
    assert any("at least two" in problem for problem in one_step.problems(["steps"]))
    ragged = SlideSpec(layout="table", headers=["a", "b"], rows=[["1", "2"], ["3"]])
    assert any("same number of cells" in problem for problem in ragged.problems(["table"]))
    even = SlideSpec(layout="table", headers=["a", "b"], rows=[["1", "2"], ["3", "4"]])
    assert even.problems(["table"]) == []


def test_named_colors_and_neutrals():
    html = page(GOOD_BODY, "p{border:1px solid gray}h1{background:red}")
    strict = check_colors(html, THEME.colors(), 6, allow_neutrals=False)
    loose = check_colors(html, THEME.colors(), 6, allow_neutrals=True)
    assert len(strict["findings"]) == 2
    assert len(loose["findings"]) == 1          # gray is allowed, red is not


def test_id_selector_is_not_read_as_a_color():
    html = page(GOOD_BODY, "#add{margin:0}#fff000{padding:0}")
    assert check_colors(html, THEME.colors(), 6, False)["status"] == "pass"


@pytest.mark.parametrize("value,expected", [
    ("#840132", (132, 1, 50)), ("#fff", (255, 255, 255)), ("rgb(132, 1, 50)", (132, 1, 50)),
    ("rgba(132 1 50 / 50%)", (132, 1, 50)), ("hsl(0, 100%, 50%)", (255, 0, 0)), ("red", (255, 0, 0)),
])
def test_parse_color(value, expected):
    assert parse_color(value)[0] == expected


# ------------------------------------------------- structure of the bullets
# Found on the first real run (Cloudflare, Llama 4 Scout): the slide passed every
# check although the old bullet marks were shown as text, the sub-bullets had
# become main bullets and the wrapped last word was a bullet of its own.
OUTLINE = [
    {"text": "The art of war teaches us to rely:", "sub": False},
    {"text": "not on the chance of his not attacking,", "sub": False},
    {"text": "but rather on the fact that we have made our position unassailable.", "sub": True},
]
NESTED = ("<p>The art of war teaches us to rely:</p><ul><li>not on the chance of his not attacking,"
          "<ul><li>but rather on the fact that we have made our position unassailable.</li></ul></li></ul>")


def kinds(html: str) -> set[str]:
    return {finding["kind"] for finding in check_structure(html, OUTLINE)["findings"]}


def test_nested_bullets_pass_the_structure_check():
    assert check_structure(page(NESTED), OUTLINE)["status"] == "pass"


def test_leftover_bullet_mark_is_caught():
    assert "bullet_mark" in kinds(page(NESTED.replace("<li>not on", "<li>• not on")))
    assert "bullet_mark" in kinds(page(NESTED.replace("<li>but rather", "<li>o but rather")))


def test_flattened_sub_bullet_is_caught():
    flat = NESTED.replace("<ul><li>but", "</li><li>but").replace("</li></ul></li></ul>", "</li></ul>")
    assert kinds(page(flat)) == {"flattened"}



SLIDE_3 = [{"text": "Information Security", "sub": False, "bullet": True},
           {"text": "preservation of confidentiality, integrity, and availability of information.", "sub": True, "bullet": True},
           {"text": "authenticity, accountability, nonrepudiation, and reliability", "sub": True, "bullet": True}]


def test_sub_bullets_under_their_bullet_as_a_column_heading_are_not_flattened():
    """Settings sweep, ch01 slide 3: two columns headed by the main bullets, their sub-bullets in
    the column. The check read the column items as main bullets and failed a fair layout."""
    columns = ('<html><body><div class="cols"><div class="col"><h2>Information Security</h2><ul>'
               "<li>preservation of confidentiality, integrity, and availability of information.</li>"
               "<li>authenticity, accountability, nonrepudiation, and reliability</li></ul></div></div></body></html>")
    assert check_structure(columns, SLIDE_3)["status"] == "pass"
    as_list = ("<html><body><ul><li>Information Security</li>"
               "<li>preservation of confidentiality, integrity, and availability of information.</li>"
               "<li>authenticity, accountability, nonrepudiation, and reliability</li></ul></body></html>")
    assert {f["kind"] for f in check_structure(as_list, SLIDE_3)["findings"]} == {"flattened"}

def test_split_paragraph_is_caught():
    split = NESTED.replace("our position unassailable.", "our position</li><li>unassailable.")
    assert "split" in kinds(page(split))


def test_structure_check_is_skipped_for_old_decks():
    assert check_structure(page(NESTED), None)["status"] == "skipped"


def test_pdf_reading_keeps_paragraphs_and_levels():
    doc = pymupdf.open()
    slide = doc.new_page(width=720, height=540)
    rows = [  # (y, bullet, bullet font, bullet x, text x, text)
        (60, "", "", 0, 200, "War"),
        (150, "", "", 0, 50, "The art of war teaches us to rely:"),
        (180, "•", "helv", 68, 95, "not on the chance of his not attacking,"),
        (210, "o", "cour", 108, 131, "but rather on the fact that we have made our position, which is"),
        (236, "", "", 0, 131, "unassailable."),
    ]
    for y, bullet, font, bullet_x, text_x, text in rows:
        if bullet:
            slide.insert_text((bullet_x, y), bullet, fontname=font, fontsize=20)
        slide.insert_text((text_x, y), text, fontname="helv", fontsize=40 if y == 60 else 20)
    result = _pdf_slide(slide, 1)
    doc.close()
    assert result.title == "War"
    assert [(p.text, p.level, p.bullet) for p in result.elements[1].paragraphs] == [
        ("The art of war teaches us to rely:", 0, False),
        ("not on the chance of his not attacking,", 0, True),
        ("but rather on the fact that we have made our position, which is unassailable.", 1, True),
    ]
    assert [entry["sub"] for entry in result.outline()] == [False, False, True]


def test_flattened_sub_bullet_is_nested_without_a_model_call():
    # The reply Llama 4 Scout gave for this slide, even after one repair call.
    reply = ('{"layout": "bullets", "title": "Cybersecurity", "items": ["Cybersecurity is the protection of '
             'information in a networked system of:", {"text": "computers, other digital devices, and network '
             'devices.", "sub": []}, "Protection encompasses confidentiality and integrity."]}')
    slide = SlideIR(number=1, title="Cybersecurity", elements=[
        SlideElement(id="e1", kind="title", text="Cybersecurity", paragraphs=[Paragraph(text="Cybersecurity")]),
        SlideElement(id="e2", kind="text", text="", paragraphs=[
            Paragraph(text="Cybersecurity is the protection of information in a networked system of:", bullet=True),
            Paragraph(text="computers, other digital devices, and network devices.", level=1, bullet=True),
            Paragraph(text="Protection encompasses confidentiality and integrity.", bullet=True)])])
    knobs = knob_defs.defaults()
    first = evaluate(reply, slide, 1, THEME, knobs, None, False)
    assert status(first["checks"], "structure") == "fail"
    fixed = auto_nest(first, slide, 1, THEME, knobs, None)
    assert status(fixed["checks"], "structure") == "pass"
    assert [(item["text"][:9], len(item["sub"])) for item in fixed["spec"]["items"]] == [
        ("Cybersecu", 1), ("Protectio", 0)]
    assert auto_nest(first, slide, 1, THEME, {**knobs, "auto_nest": False}, None) is None


def test_bullet_on_a_plain_line_is_caught_and_removed():
    # Seen on the same deck: the intro line and the quote have no bullet on the old slide.
    reply = ('{"layout": "bullets", "title": "Chapter 1", "items": ["The art of war teaches us to rely:", '
             '{"text": "not on the chance of his not attacking,", "sub": ["but on our own readiness;"]}, '
             '"—The Art of War, Sun Tzu"]}')
    body = [Paragraph(text="The art of war teaches us to rely:"),
            Paragraph(text="not on the chance of his not attacking,", bullet=True),
            Paragraph(text="but on our own readiness;", level=1, bullet=True),
            Paragraph(text="—The Art of War, Sun Tzu")]
    slide = SlideIR(number=1, title="Chapter 1", elements=[
        SlideElement(id="e1", kind="title", text="Chapter 1", paragraphs=[Paragraph(text="Chapter 1")]),
        SlideElement(id="e2", kind="text", text="", paragraphs=body)])
    knobs = knob_defs.defaults()
    first = evaluate(reply, slide, 1, THEME, knobs, None, False)
    structure = next(check for check in first["checks"] if check["name"] == "structure")
    assert [finding["kind"] for finding in structure["findings"]] == ["extra_bullet", "extra_bullet"]
    fixed = auto_nest(first, slide, 1, THEME, knobs, None)
    assert status(fixed["checks"], "structure") == "pass"
    assert [item["bullet"] for item in fixed["spec"]["items"]] == [False, True, False]
    assert fixed["html"].count('<li class="plain">') == 2

    # A slide with no bullet marks at all is left alone: the marks may be pictures.
    for paragraph in body:
        paragraph.bullet, paragraph.level = False, 0
    assert status(evaluate(reply, slide, 1, THEME, knobs, None, False)["checks"], "structure") == "pass"


def test_bullet_written_as_a_plain_line_is_caught_and_put_back():
    # Run 83c64b455b2a, slide 6: both lines are bullets on the old slide, the model wrote the first
    # with "bullet": false. Every check passed.
    reply = ('{"layout": "bullets", "title": "Aim of Course", "items": [{"text": "our focus is on Internet '
             'Security", "sub": [], "bullet": false}, {"text": "which consists of measures to:", "sub": '
             '["Deter, prevent, detect, and correct security violations", "Transmission & storage of '
             'information"], "bullet": true}]}')
    body = [Paragraph(text="our focus is on Internet Security", bullet=True),
            Paragraph(text="which consists of measures to:", bullet=True),
            Paragraph(text="Deter,", level=1, bullet=True),
            Paragraph(text="prevent, detect, and correct security"),
            Paragraph(text="violations"),
            Paragraph(text="Transmission & storage of information", level=1, bullet=True)]
    slide = SlideIR(number=6, title="Aim of Course", elements=[
        SlideElement(id="e1", kind="title", text="Aim of Course", paragraphs=[Paragraph(text="Aim of Course")]),
        SlideElement(id="e2", kind="text", text="", paragraphs=body)])
    knobs = knob_defs.defaults()
    first = evaluate(reply, slide, 1, THEME, knobs, None, False)
    structure = next(check for check in first["checks"] if check["name"] == "structure")
    assert [finding["kind"] for finding in structure["findings"]] == ["missing_bullet"]
    fixed = auto_nest(first, slide, 1, THEME, knobs, None)
    assert status(fixed["checks"], "structure") == "pass"
    assert [item["bullet"] for item in fixed["spec"]["items"]] == [True, True]
    assert fixed["note"] == "bullet put back on 1 line(s)"


@pytest.mark.parametrize("body, reply", [
    # Run 5e0fc2abf03c, slide 6: one sub-bullet the PDF stores as three lines. The model joined
    # them, and the repair cut the sentence apart again to please the check.
    ([Paragraph(text="which consists of measures to:", bullet=True),
      Paragraph(text="Deter,", level=1, bullet=True),
      Paragraph(text="prevent, detect, and correct security"),
      Paragraph(text="violations"),
      Paragraph(text="Transmission & storage of information", level=1, bullet=True)],
     '{"layout": "bullets", "title": "Aim", "items": [{"text": "which consists of measures to:", "sub": '
     '["Deter, prevent, detect, and correct security violations", "Transmission & storage of information"]}]}'),
    # Same run, slide 10: a bullet's sentence goes on in a smaller line with no bullet.
    ([Paragraph(text="Accountability: the ability to trace an entity. This supports", bullet=True),
      Paragraph(text="nonrepudiation, fault isolation, intrusion detection and prevention, and after-action recovery.")],
     '{"layout": "bullets", "title": "Aim", "items": ["Accountability: the ability to trace an entity. This '
     'supports nonrepudiation, fault isolation, intrusion detection and prevention, and after-action recovery."]}'),
])
def test_a_plain_line_joined_to_the_line_before_it_is_not_an_extra_bullet(body, reply):
    slide = SlideIR(number=1, title="Aim", elements=[
        SlideElement(id="e1", kind="title", text="Aim", paragraphs=[Paragraph(text="Aim")]),
        SlideElement(id="e2", kind="text", text="", paragraphs=body)])
    outcome = evaluate(reply, slide, 1, THEME, knob_defs.defaults(), None, False)
    assert status(outcome["checks"], "structure") == "pass"


def test_items_accept_strings_and_sub_bullets():
    spec = SlideSpec.model_validate({"layout": "bullets", "items": ["a", {"text": "b", "sub": ["c", {"text": "d"}]}]})
    assert [(item.text, item.sub) for item in spec.items] == [("a", []), ("b", ["c", "d"])]
    html = render_slide(spec, THEME, 1, 1)
    assert '<li>b<ul class="sub"><li>c</li><li>d</li></ul></li>' in html


# -------------------------------------------------- templates and parsing
@pytest.mark.parametrize("spec", [
    {"layout": "title", "title": "Bubble Sort Steps", "subtitle": SOURCE[1] + ". " + SOURCE[2]},
    {"layout": "bullets", "title": "Bubble Sort Steps", "items": SOURCE[1:]},
    {"layout": "steps", "title": "Bubble Sort Steps", "items": SOURCE[1:]},
    {"layout": "two_column", "title": "Bubble Sort Steps", "left": {"heading": "", "items": [SOURCE[1]]},
     "right": {"heading": "", "items": [SOURCE[2]]}},
    {"layout": "table", "title": "Bubble Sort Steps", "headers": [], "rows": [[SOURCE[1], SOURCE[2]]]},
    {"layout": "callout", "title": "Bubble Sort Steps", "text": SOURCE[1], "items": [SOURCE[2]]},
    {"layout": "bullets", "title": "Bubble Sort Steps", "items": [{"text": SOURCE[1], "sub": [SOURCE[2]]}]},
    {"layout": "steps", "title": "Bubble Sort Steps", "items": [{"text": SOURCE[1], "sub": [SOURCE[2]]}]},
])
def test_every_template_layout_passes_its_own_checks(spec, browser):
    html = render_slide(SlideSpec.model_validate(spec), THEME, 3, 6)
    checks, _ = run_checks(html, SOURCE, THEME.colors(), knob_defs.defaults(), browser)
    for check in checks:
        assert check["status"] in ("pass", "skipped"), check


def test_template_escapes_model_text():
    spec = SlideSpec(layout="bullets", title="<script>alert(1)</script>", items=["<img src=x onerror=alert(1)>"])
    html = render_slide(spec, THEME, 1, 1)
    assert "<script>alert(1)</script>" not in html
    assert "<img src=x" not in html


def test_parse_template_rejects_bad_replies():
    allowed = ["bullets", "steps"]
    assert parse_template("Sure! Here is the slide.", allowed)[0] is None
    assert parse_template('{"layout": "bullets", "title": "x", "items": [', allowed)[0] is None
    assert parse_template('{"layout": "quiz", "question": "q", "options": ["a", "b"]}', allowed)[0] is None
    spec, problems = parse_template('```json\n{"layout": "bullets", "title": "x", "items": ["a"]}\n```', allowed)
    assert spec is not None and not problems


def test_split_reply_and_raw_html():
    reply = "=== SLIDE 2 ===\n<!DOCTYPE html><html><body>a</body></html>\n=== SLIDE 3 ===\n{\"layout\": \"title\"}"
    chunks = split_reply(reply, [2, 3])
    assert set(chunks) == {2, 3}
    html, problems = parse_raw_html("Here you go:\n```html\n" + chunks[2] + "\n```")
    assert html.startswith("<!DOCTYPE html>") and not problems
    assert split_reply("no markers at all", [2, 3]) == {}
    assert split_reply("no markers at all", [2]) == {2: "no markers at all"}


# Run 5e0fc2abf03c, slide 10: one slide per call, nearby slides sent as context, and the reply was
# marked with another slide's number. It was thrown away and reported as an empty reply.
def test_a_reply_marked_with_another_slide_is_used_with_a_warning():
    reply = '=== SLIDE 8 ===\n{"layout": "bullets", "title": "Sorting", "items": ["Compare the first two elements"]}'
    chunks = split_reply(reply, [10])
    assert chunks[10].strip().startswith('{"layout"')
    notes = marker_notes(reply, 10, chunks)
    assert [errors.reply_type(note) for note in notes] == ["wrong_marker"] and "slide 8" in notes[0]
    slide = SlideIR(number=10, title="Sorting", elements=[
        SlideElement(id="t", kind="title", text="Sorting"),
        SlideElement(id="b", kind="text", text="Compare the first two elements")])
    outcome = evaluate(chunks[10], slide, 20, THEME, knob_defs.defaults(), None, False, notes=notes)
    assert outcome["html"] is not None and status(outcome["checks"], "format") == "warn"


def test_a_slide_with_no_part_in_a_reply_is_not_called_an_empty_reply():
    reply = "=== SLIDE 2 ===\n{}\n=== SLIDE 3 ===\n{}"
    chunks = split_reply(reply, [2, 3, 4])
    notes = marker_notes(reply, 4, chunks)
    assert [errors.reply_type(note) for note in notes] == ["no_marker"] and "[2, 3]" in notes[0]
    assert marker_notes(reply, 2, chunks) == [] and marker_notes("", 4, {}) == []
    slide = SlideIR(number=4, title="x", elements=[SlideElement(id="t", kind="title", text="x")])
    outcome = evaluate(None, slide, 4, THEME, knob_defs.defaults(), None, False, notes=notes)
    assert errors.from_checks(outcome["checks"]) == ["no_marker"]
    # Two marks of other slides in a one slide call are not guessed at.
    assert split_reply("=== SLIDE 8 ===\n{}\n=== SLIDE 9 ===\n{}", [10]).get(10) is None


TABLE_SLIDE = SlideIR(number=17, title="Security Trends", elements=[
    SlideElement(id="t", kind="title", text="Security Trends"),
    SlideElement(id="c", kind="text", text="Vulnerabilities Reported in 2024 per Operating System",
                 paragraphs=[Paragraph(text="Vulnerabilities Reported in 2024 per Operating System")]),
    SlideElement(id="g", kind="table", text="Product Name | Vendor Name\nKernel | Linux\nAndroid | Google")])


def test_a_table_caption_is_shown_on_table_and_figure_slides():
    reply = ('{"layout": "table", "title": "Security Trends", "text": "Vulnerabilities Reported in 2024 per '
             'Operating System", "headers": ["Product Name", "Vendor Name"], "rows": [["Kernel", "Linux"], '
             '["Android", "Google"]]}')
    outcome = evaluate(reply, TABLE_SLIDE, 20, THEME, knob_defs.defaults(), None, False)
    assert '<p class="caption">Vulnerabilities Reported in 2024' in outcome["html"]
    assert status(outcome["checks"], "lost_text") == "pass"
    spec = SlideSpec(layout="figure", title="Cyber Crime", text="Estimated cost of cybercrime", figures=["s12f1"])
    assert '<p class="caption">Estimated cost of cybercrime</p>' in render_slide(spec, THEME, 12, 20)


# Run 5e0fc2abf03c, slide 12: the repair put the missing caption in "items" of a figure slide, which
# the figure layout does not show, so the caption vanished with no check saying why.
def test_text_in_a_field_the_layout_does_not_show_is_rejected():
    spec, problems = parse_template('{"layout": "figure", "title": "Cyber Crime", "figures": ["s12f1"], '
                                    '"items": [{"text": "Estimated cost", "bullet": false}]}', ["figure"])
    assert spec is None and "does not show 'items'" in problems[0] and "(text)" in problems[0]
    spec, problems = parse_template('{"layout": "bullets", "title": "x", "subtitle": "a line", "items": ["a"]}',
                                    ["bullets"])
    assert spec is None and "does not show 'subtitle'" in problems[0]


# Run 5e0fc2abf03c, slide 17: the repair turned the table into a callout with "13 | Kernel | ..." lines,
# and every check passed because all the words were there.
def test_a_table_shown_as_lines_of_text_fails_the_structure_check():
    reply = ('{"layout": "callout", "title": "Security Trends", "text": "Vulnerabilities Reported in 2024 per '
             'Operating System", "items": ["Product Name | Vendor Name", "Kernel | Linux", "Android | Google"]}')
    outcome = evaluate(reply, TABLE_SLIDE, 20, THEME, knob_defs.defaults(), None, False)
    structure = next(check for check in outcome["checks"] if check["name"] == "structure")
    assert structure["status"] == "fail" and structure["findings"][0]["kind"] == "table_lost"


def test_a_long_table_gets_tighter_rows():
    rows = [[str(index), "Windows"] for index in range(12)]
    assert '<table class="dense">' in render_slide(SlideSpec(layout="table", headers=["#", "OS"], rows=rows), THEME, 1, 1)
    assert "<table>" in render_slide(SlideSpec(layout="table", headers=["#", "OS"], rows=rows[:8]), THEME, 1, 1)


def test_knob_validation():
    values = knob_defs.validate({"temperature": 9, "top_p": None, "repeats": "3", "unknown": 1})
    assert values["temperature"] == 2          # clamped to the allowed range
    assert values["top_p"] is None             # switched off, so not sent
    assert values["repeats"] == 3
    assert "unknown" not in values
    with pytest.raises(ValueError):
        knob_defs.validate({"output_mode": "magic"})


def test_a_content_slide_drawn_as_a_cover_fails_and_a_real_cover_passes():
    # Row 241 (run f7ea723fb1a9, slide 21): "Example 2" and its question became a cover mid-deck.
    question = ("Suppose we have two implementation of the same instructions of the same instruction set "
                "architecture. Computer A has a clock cycle time of 250 ps and a CPI of 2.0 for some program.")
    cover = render_slide(SlideSpec(layout="title", title="Example 2", subtitle=question), THEME, 21, 25)
    result = check_structure(cover, [{"text": question, "sub": False, "bullet": True}])
    assert result["status"] == "fail"
    assert [f["kind"] for f in result["findings"]] == ["cover_misused"]

    lines = ["Chapter 1", "Inside the Computer, Abstractions, High and Low Level", "Lecture 1-2", "Dr. Zaher Merhi"]
    first = render_slide(SlideSpec(layout="title", title="CENG:400 Computer Organization and Design",
                                   subtitle="\n".join(lines)), THEME, 1, 25)
    outline = [{"text": line, "sub": False, "bullet": False} for line in lines]
    assert check_structure(first, outline)["status"] == "pass"
