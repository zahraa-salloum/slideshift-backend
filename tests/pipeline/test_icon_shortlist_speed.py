"""Row 431: opening the slide templates took about 10 s per template. Each example slide asks for an
icon shortlist, and every shortlist worked out the words of all 5,509 icons again (about 360,000 word
stems), so six examples at once held the server. The icons' words are now worked out once."""

from pipeline import icons


def test_a_shortlist_works_out_only_its_own_words_after_the_first(monkeypatch):
    icons.shortlist("atom energy")                        # the first call may read the pack
    calls = []
    stem = icons._stem
    monkeypatch.setattr(icons, "_stem", lambda word: calls.append(word) or stem(word))
    icons.shortlist("Cells exchange gas through the lungs")
    assert len(calls) < 50


def _as_before(text: str, limit: int = 25) -> list[str]:
    """The shortlist as it was worked out before row 431."""
    words = {icons._stem(w) for w in icons.tokens(text) if len(w) > 2 and w not in icons._STOP}
    if not words:
        return []
    scored = []
    for name, info in icons.pack().items():
        if name.endswith("-off") or name in icons._BLOCKED_ICON_EXACT or name.startswith(icons._BLOCKED_ICON_PREFIXES):
            continue
        parts = {icons._stem(p) for p in name.split("-")}
        tags = {icons._stem(t) for tag in info.get("tags") or [] for t in tag.lower().split()}
        score = 3 * len(words & parts) + len(words & tags)
        if score:
            scored.append((-score, len(name), name))
    return [name for _, _, name in sorted(scored)[:limit]]


def test_the_shortlist_is_the_same_as_before():
    for text in ("atom energy", "Cells exchange gas through the lungs", "The robot moves",
                 "light bulb power", "Merge sort splits and merges", "the and for"):
        assert icons.shortlist(text) == _as_before(text)
        assert icons.shortlist(text, 5) == _as_before(text, 5)
    assert icons.pick("", "The robot moves") == "robot"
