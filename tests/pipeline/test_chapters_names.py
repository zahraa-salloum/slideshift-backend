"""Chapter names from the deck's own slide titles (the video cover showed "Pages 1 to 15", BMEN 610)."""
from pipeline import chapters
from pipeline.schemas import Deck, SlideIR


def test_page_blocks_are_named_by_their_slide_titles_and_generic_titles_are_skipped():
    titles = ["Introduction", "Donnan equilibrium", "Donnan equilibrium", "Na-K pump", "Thank you"]
    deck = Deck(id="d", name="Book", kind="pdf", slides=[SlideIR(number=n, title=t) for n, t in enumerate(titles, 1)])
    named = chapters.named([{"number": 1, "title": "Pages 1 to 5", "first": 1, "last": 5}], deck)
    assert named[0]["title"] == "Donnan equilibrium, Na-K pump"
    empty = chapters.named([{"number": 1, "title": "Pages 1 to 1", "first": 1, "last": 1}], deck)
    assert empty[0]["title"] == "Pages 1 to 1"
