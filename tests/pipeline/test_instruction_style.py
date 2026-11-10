"""Instruction style: the built in rules said as "do not X" (original) or as what to do (positive).

Course alignment gap 6 (lecture C4): a negative rule makes the model focus on the thing it should
avoid. The knob keeps both wordings so the same decks can be run both ways and compared.
"""
import re

from pipeline import diagrams, knobs as knob_defs, lesson, pipeline, prompts
from pipeline.schemas import Deck, Figure, Paragraph, SlideElement, SlideIR, Theme

THEME = Theme(primary="#840132", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")
NEGATIVE = re.compile(r"(?i)\b(do not|don't|never|nothing)\b|\bno (other|external|explanations|code)\b")


def slide(number: int) -> SlideIR:
    return SlideIR(number=number, title=f"Title {number}",
                   figures=[Figure(id=f"s{number}f1", file=f"s{number}f1.png", width=100, height=100)],
                   elements=[SlideElement(id=f"t{number}", kind="title", text=f"Title {number}"),
                             SlideElement(id=f"b{number}", kind="text", text=f"Point of slide {number}",
                                          paragraphs=[Paragraph(text=f"Point of slide {number}", bullet=True)])])


DECK = Deck(id="x", name="x", kind="pdf", slides=[slide(n) for n in range(1, 4)])


def knobs(**values) -> dict:
    return knob_defs.validate(values)


def negatives(text: str) -> list[str]:
    return [match.group(0) for match in NEGATIVE.finditer(text)]


def test_the_default_style_is_positive():
    values = knobs()
    assert values["instruction_style"] == "positive"
    system, user, _ = pipeline.build_prompt(DECK, [DECK.slides[1]], THEME, values)
    assert negatives(system) == [] and negatives(user) == []


def test_the_original_style_sends_the_original_prompts():
    for mode, original in (("template", prompts.SYSTEM_TEMPLATE), ("raw_html", prompts.SYSTEM_RAW)):
        values = knobs(instruction_style="negative", output_mode=mode)
        system, _, _ = pipeline.build_prompt(DECK, [DECK.slides[1]], THEME, values)
        assert system.split("\n")[0] == original.split("\n")[0]
        assert "Do not add facts" in system
    values = knobs(instruction_style="negative", output_mode="lesson")
    assert pipeline.system_text(values, "system_lesson") == lesson.SYSTEM_LESSON


def test_positive_template_and_raw_prompts_have_no_negative_rules():
    for mode in ("template", "raw_html"):
        for context in ("outline", "neighbours"):
            for level in ("faithful", "light", "rich"):
                values = knobs(instruction_style="positive", output_mode=mode, deck_context=context,
                               enhancement=level)
                system, user, _ = pipeline.build_prompt(DECK, [DECK.slides[1]], THEME, values)
                assert negatives(system) == [], (mode, level, negatives(system))
                assert negatives(user) == [], (mode, context, negatives(user))


def test_positive_lesson_prompt_has_no_negative_rules():
    for keep in ("free", "keep"):
        values = knobs(instruction_style="positive", output_mode="lesson", lesson_structure=keep,
                       lesson_layout="slides")
        system = prompts.fill(pipeline.system_text(values, "system_lesson"), lesson.prompt_values(values))
        slides_text, _ = pipeline.slides_block(DECK, DECK.slides, values)
        user = prompts.fill(lesson.USER_LESSON, {"count": "3", "slides": slides_text,
                                                 "rules": lesson.structure_rules(values)})
        assert negatives(system) == [], negatives(system)
        assert negatives(user) == [], negatives(user)


def test_positive_figure_prompt_has_no_negative_rules():
    kinds = ["line_chart", "bar_chart", "flow"]
    assert negatives(diagrams.system_prompt(kinds)) != []
    assert negatives(diagrams.system_prompt(kinds, positive=True)) == []


def test_both_styles_keep_the_same_placeholders():
    pairs = [(prompts.SYSTEM_TEMPLATE, prompts.SYSTEM_TEMPLATE_POSITIVE),
             (prompts.SYSTEM_RAW, prompts.SYSTEM_RAW_POSITIVE),
             (lesson.SYSTEM_LESSON, lesson.SYSTEM_LESSON_POSITIVE)]
    for original, positive in pairs:
        assert set(re.findall(r"\{[a-z]+\}", original)) == set(re.findall(r"\{[a-z]+\}", positive))


def test_the_positive_style_keeps_the_rules_that_guard_the_instructors_failures():
    # Failure 1 (wrong brand red) and failure 2 (footer text): the rules stay, only the wording changes.
    assert "Every color on the page is one of these variables" in prompts.SYSTEM_RAW_POSITIVE
    for text in (prompts.SYSTEM_TEMPLATE_POSITIVE, prompts.SYSTEM_RAW_POSITIVE):
        assert "footer" in text.lower() and "slide number" in text.lower()


def test_an_edited_system_prompt_is_sent_as_written():
    for style in ("positive", "negative"):
        values = knobs(instruction_style=style, system_template="My own prompt. Do not change it.")
        system, _, _ = pipeline.build_prompt(DECK, [DECK.slides[1]], THEME, values)
        assert system == "My own prompt. Do not change it."


def test_figure_readings_cached_with_the_original_prompt_stay_valid():
    provider = {"id": "p"}
    original = diagrams._cache_key(b"png", provider, "m", ["flow"])
    assert diagrams._cache_key(b"png", provider, "m", ["flow"], positive=False) == original
    assert diagrams._cache_key(b"png", provider, "m", ["flow"], positive=True) != original
