from io import BytesIO

from PIL import Image

from pipeline import edu_visuals, identity, logo, render, scientific_visual_intelligence, visual_progress
from pipeline.schemas import Deck, SlideElement, SlideIR, SlideSpec, Theme


def page(number, title, *body):
    elements = [SlideElement(id=str(index), kind="title" if index == 0 else "text", text=text)
                for index, text in enumerate((title, *body))]
    return SlideIR(number=number, title=title, elements=elements)


def test_authored_topic_cover_keeps_its_source_lines():
    cover = page(1, "Introduction to Computation and Programming with Applications",
                 "T O P I C 5", "Structured Types in Python",
                 "Lists • Tuples • Strings • Mutability • Dictionaries", "Prepared by: Dr. Example")
    assert identity.is_cover(cover)
    parts = identity.cover_parts(cover)
    assert parts["header"] == "T O P I C 5"
    assert parts["subtitle"].splitlines() == [
        "Structured Types in Python",
        "Lists • Tuples • Strings • Mutability • Dictionaries",
        "Prepared by: Dr. Example",
    ]


def test_short_part_heading_is_a_divider_but_a_lesson_with_the_same_heading_is_not():
    title = "Part I — Lists"
    assert identity.is_divider(page(3, title, "Working with ordered collections that can be modified"))
    assert not identity.is_divider(page(3, title, "Lists store multiple items.", "Use an index to read an item."))


def test_visual_planner_does_not_request_images_for_covers_or_dividers():
    deck = Deck(id="a01234567890", name="Lecture.pdf", kind="pdf", slides=[
        page(1, "Computing", "TOPIC 5", "Prepared by: Dr. Example"),
        page(2, "Part I — Lists", "Working with ordered collections"),
    ])

    def unexpected_call(*args, **kwargs):
        raise AssertionError("A title page reached visual planning")

    _, report = visual_progress.enrich(deck, Theme(), unexpected_call, {"id": "mock"}, "mock",
                                        teaching_slides=[1, 2], cover_all=True)
    assert report["considered_slides"] == []
    assert report["slides"] == []


def test_scientific_visual_stage_skips_an_all_title_selection(monkeypatch, tmp_path):
    deck = Deck(id="a01234567890", name="Lecture.pdf", kind="pdf", slides=[
        page(1, "Computing", "TOPIC 5", "Prepared by: Dr. Example"),
        page(2, "Part I — Lists", "Working with ordered collections"),
    ])
    (tmp_path / deck.id).mkdir()
    monkeypatch.setattr(edu_visuals.config, "DECKS_DIR", tmp_path)

    def unexpected_call(*args, **kwargs):
        raise AssertionError("The scientific planner received an all-title selection")

    monkeypatch.setattr(scientific_visual_intelligence, "plan_deck_visual_intelligence", unexpected_call)
    _, report = edu_visuals.attach_educational_visuals(deck, Theme(), selected_slides=[1, 2],
                                                      source_verified_visuals=True)
    assert report["attached"] == 0


def test_logo_stays_in_the_header_for_short_titles_and_moves_for_long_titles():
    png = BytesIO()
    Image.new("RGBA", (230, 58), (0, 0, 0, 255)).save(png, "PNG")
    kwargs = {"logo": logo.data_uri(png.getvalue()), "logo_place": "top_right", "template": "horizon"}
    short = SlideSpec(layout="bullets", title="Structured Types in Python", items=["Lists"])
    long = short.model_copy(update={
        "title": "Introduction to Computation and Programming with Applications and Examples",
    })
    assert 'class="head-logo"' in render.render_slide(short, Theme(), 2, 3, **kwargs)
    assert 'class="foot-logo"' in render.render_slide(long, Theme(), 2, 3, **kwargs)
