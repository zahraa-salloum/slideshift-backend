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


def test_a_chapter_is_split_to_fit_the_length_the_lecturer_chose():
    """Benchmark, 2 December 2026: 15 biology pages made one chapter for a 3 minute video; it ran to 223
    seconds and was not made at all."""
    from pipeline import pipeline

    words = " ".join(["lung"] * 120)
    deck = Deck(id="d", name="Respiratory", kind="pdf",
                slides=[SlideIR(number=n, title=f"Slide {n}", notes=words) for n in range(1, 16)])
    one = [{"number": 1, "title": "Respiration", "first": 1, "last": 15}]
    run = {"knobs": {"video_chapters": __import__("json").dumps(one), "video_minutes": 3}}
    made = pipeline.video_chapters(run, deck, deck.slides)
    assert len(made) > 1
    assert all(c["minutes"] <= 3 for c in made)
    assert [c["first"] for c in made][0] == 1 and made[-1]["last"] == 15
    assert made[0]["title"].startswith("Respiration (part 1 of")
    # The 10 minute ceiling still holds when no length was chosen.
    run["knobs"]["video_minutes"] = 0
    assert len(pipeline.video_chapters(run, deck, deck.slides)) < len(made)


def test_a_chapter_still_too_long_after_its_repairs_is_made_with_a_warning():
    import json

    from pipeline import video
    from pipeline.llm import LLMResult

    spec = {"sections": [{"heading": "Lungs", "items": []}]}
    source = ["The lungs exchange oxygen and carbon dioxide."]
    values = {"minutes": 0.1, "scene_words": 50, "strictness": .8, "explanations": False, "teacher": True,
              "animation": "illustrated"}
    calls = []

    def ask(system, user, context):
        calls.append(context["repair"])
        return LLMResult(text=json.dumps({"beats": [
            {"section": 1, "say": " ".join(["The lungs exchange oxygen and carbon dioxide."] * 4)}]}))

    result, attempts = video.write_script(spec, "Lungs", source, "", values, ask, 1)
    assert len(calls) == 2                                   # the repair was asked to say less
    assert attempts[0]["checks"]["video_length"] == "fail"
    assert next(c for c in result["checks"] if c["name"] == "video_length")["status"] == "warn"
    assert result["beats"]                                   # the chapter keeps its script
