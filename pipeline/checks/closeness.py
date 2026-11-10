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

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
# A segment that is only a page number, such as "3" or "3 / 12". It is never compared.
PAGE_NUMBER = re.compile(r"^\s*\d{1,3}(?:\s*/\s*\d{1,3})?\s*$")


def numbers(text: str) -> list[str]:
    """Every number in `text`, whole. Thousands commas are dropped, so "1,500" and "1500" match."""
    text = unicodedata.normalize("NFKC", text)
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
