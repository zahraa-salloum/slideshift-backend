"""Numbers and the closeness score.

numbers     a number is compared whole ("3.14", "1500"), never word by word,
            so a changed date or figure can not hide inside a long sentence.
closeness   one score per slide for how near the output is to the source.
            It sits beside pass or fail so runs can be compared. Three parts,
            weighted equally:
              words    share of source words that are on the page
              order    share of source words found in the same order
              numbers  source and page numbers that agree (1.0 when neither has any)
"""
from __future__ import annotations

import difflib
import re
import unicodedata

# A thousands comma is followed by exactly three digits: "1,500" is 1500, but the pair "(20,20)" is 20 and 20.
# It was read as 2020, so a page that spaced it "( 20 , 20 )" lost 2020 and made up 20 (evaluation D1, row 439).
_NUMBER = re.compile(r"\d+(?:\.\d+|,\d{3}(?!\d))*")
# A raised power after a space still belongs to the number before it: "10 ⁵mod 19" is 10 to
# the 5, as "10⁵ mod 19" is. A page that kept the space the PDF had between the two lines lost
# 105 and made up 10 and 5 (evaluation D1 slide 48, recheck of the saved pages, row 457).
_SPACED_POWER = re.compile(r"(?<=\d)[ \t\u00a0]+(?=[\u2070\u00b9\u00b2\u00b3\u2074-\u2079])")
# A segment that is only a page number, such as "3" or "3 / 12". It is never compared.
PAGE_NUMBER = re.compile(r"^\s*\d{1,3}(?:\s*/\s*\d{1,3})?\s*$")


_BRACED = re.compile(r"(?<=[^\W_])[\^_]\{([^{}]{1,40})\}")
# A power or index of up to 3 letters or digits: "2^32", "C_i", "x_max", never "snake_case".
_RAISED = re.compile(r"(?<=[^\W_])[\^_](?=[^\W_]{1,3}(?![^\W_]))")


def plain(text: str) -> str:
    """`text` in NFKC, with a power or index typed with ^ or _ joined to what it is on, as a superscript
    is (row 178: "10³" is "103"): "2^32" is "232", "C_i" is "Ci", "8^{th}" is "8th". A page reads its
    MathML 2 to the 32 as "232", so the slide's "2^32" was lost and 232 was made up (row 437)."""
    text = _RAISED.sub("", _BRACED.sub(r"\1", text))
    return unicodedata.normalize("NFKC", text)


def numbers(text: str) -> list[str]:
    """Every number in `text`, whole. Thousands commas are dropped, so "1,500" and "1500" match."""
    text = plain(_SPACED_POWER.sub("", text))
    return [match.group(0).replace(",", "") for match in _NUMBER.finditer(text)]


def number_set(texts: list[str]) -> set[str]:
    return {number for text in texts for number in numbers(text)}


def is_page_number(text: str) -> bool:
    return bool(PAGE_NUMBER.match(text))


def closeness(source_texts: list[str], page_texts: list[str]) -> dict:
    """Return {"score", "words", "order", "numbers"}, each from 0 to 1."""
    from .text_source import tokens  # here, because text_source imports this module at load time

    source = tokens(" ".join(source_texts))
    page_texts = [text for text in page_texts if not is_page_number(text)]
    page = tokens(" ".join(page_texts))
    if source:
        present = set(page)
        words = sum(1 for token in source if token in present) / len(source)
        blocks = difflib.SequenceMatcher(None, source, page, autojunk=False).get_matching_blocks()
        order = sum(block.size for block in blocks) / len(source)
    else:
        words = order = 1.0
    wanted, shown = number_set(source_texts), number_set(page_texts)
    agree = len(wanted & shown) / len(wanted | shown) if wanted | shown else 1.0
    parts = {"words": round(words, 4), "order": round(order, 4), "numbers": round(agree, 4)}
    return {"score": round((words + order + agree) / 3, 4), **parts}


def describe(score: dict) -> str:
    return (f"Closeness {score['score']:.0%} (words {score['words']:.0%}, order {score['order']:.0%}, "
            f"numbers {score['numbers']:.0%})")
