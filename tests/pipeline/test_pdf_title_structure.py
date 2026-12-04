from pipeline import config, identity, knobs, pipeline, split
from pipeline.pipeline import _opening_slide, _pdf_title_pages
from pipeline.render import render_slide
from pipeline.schemas import Deck, Figure, SlideElement, SlideIR, SlideSpec, Theme

from .test_creative import _NoBrowser


def page(number, title, *body, figures=None):
    return SlideIR(number=number, title=title, figures=figures or [], elements=[
        SlideElement(id=f'{number}t', kind='title', text=title),
        *[SlideElement(id=f'{number}b{i}', kind='text', text=line) for i, line in enumerate(body)],
    ])


def test_title_roles_keep_a_plain_cover_and_skip_decorative_divider_art(monkeypatch):
    accent = Figure(id='f1', file='rule.png', width=1024, height=80)
    diagram = Figure(id='f2', file='diagram.png', width=1024, height=600, vision_kind='chart')
    deck = Deck(id='sample', name='Source.pdf', kind='pdf', slides=[
        page(1, 'Learning from EEG recordings', 'Research proposal'),
        page(2, 'Background', 'Related work', figures=[accent]),
        page(3, 'Section 2: Evaluation', 'We measured errors across several separate test sets.'),
        page(4, 'Results', figures=[diagram]),
        page(5, 'Design', 'Part III'),
    ])
    monkeypatch.setattr(split, 'slide_shaped', lambda *_: True)
    assert _pdf_title_pages(deck, [1, 2, 3, 4, 5]) == (True, {2: 'Related work', 5: 'Part III'})
    assert _pdf_title_pages(deck, [2, 3, 4, 5]) == (False, {2: 'Related work', 5: 'Part III'})


def test_opening_preserves_title_subtitle_and_single_source_page():
    deck = Deck(id='sample', name='Source.pdf', kind='pdf', slides=[
        page(1, 'Learning from EEG recordings', 'Research proposal', 'Fall 2026'),
    ])
    run = {'slides': [1], 'knobs': {}}
    assert _opening_slide(run, deck, source_cover=True) is deck
    assert run['slides'] == [1]
    assert run['opening_slide']['title'] == 'Learning from EEG recordings'
    assert run['opening_slide']['subtitle'] == 'Research proposal\nFall 2026'


def test_authored_first_slide_with_content_needs_no_generic_cover(pipeline_storage, monkeypatch):
    deck = Deck(id="sample", name="Chapter.pdf", kind="pdf", slides=[
        page(1, "Chapter 1 Introduction", "Every observation begins with a question."),
        page(2, "Recording sessions", "Each trial starts with a calibration period."),
    ])
    monkeypatch.setattr(split, "slide_shaped", lambda *_: True)
    run = {"slides": [1, 2], "knobs": {"output_mode": "template", "enhancement": "pdf_enhance"}}
    (config.DECKS_DIR / deck.id).mkdir()
    assert _pdf_title_pages(deck, run["slides"]) == (False, {})
    assert _opening_slide(run, deck) is deck
    assert "opening_slide" not in run
    assert run["slides"] == [1, 2]


def test_a_mixed_cover_preserves_the_mapping_to_a_later_divider(pipeline_storage):
    deck = Deck(id='sample', name='Source.pdf', kind='pdf', slides=[
        page(1, 'Research project', 'EECE 503N', 'Fall 2026', 'This sentence starts the actual lesson.'),
        page(2, 'Section 1: Methods'),
    ])
    (config.DECKS_DIR / deck.id).mkdir()
    (config.RUNS_DIR / 'test-cover').mkdir()
    run = {'id': 'test-cover', 'slides': [1, 2], 'knobs': {'input_mode': 'text', 'repeats': 1}, 'progress': {}}
    updated = _opening_slide(run, deck)
    assert updated.slides[2].title == 'Section 1: Methods'
    assert run['split']['became'] == {'1': [1, 2], '2': [3]}


def test_a_protected_title_page_is_never_sent_to_split_planner(pipeline_storage, monkeypatch):
    slides = [page(1, 'Learning from EEG recordings'), page(2, 'Section 1: Methods'),
              page(3, 'Training signals', 'The data is sampled over several sessions.')]
    deck = Deck(id='sample', name='Source.pdf', kind='pdf', slides=slides)
    (config.DECKS_DIR / deck.id).mkdir()
    monkeypatch.setattr(split, 'is_dense', lambda *_: True)

    def plan(_deck, slide, *_args, **_kwargs):
        assert slide.number == 3
        return [{'title': slide.title, 'lines': [], 'figures': []}], {
            'page': 3, 'input_tokens': 0, 'output_tokens': 0,
        }

    monkeypatch.setattr(split, 'plan_page', plan)
    derived, record = split.split(deck, [1, 2, 3], 75, None, protected_pages={1, 2})
    assert derived is not None
    assert record['became'] == {'1': [1], '2': [2], '3': [3]}
    assert [slide.title for slide in derived.slides] == [slide.title for slide in slides]


def test_cover_can_show_a_decorative_trace_without_adding_text():
    spec = SlideSpec(layout='title', title='Learning from EEG recordings', title_art=True)
    html = render_slide(spec, Theme(), 1, 3, roles=True)
    assert '<svg class="cover-trace" aria-hidden="true"' in html
    assert html.count('Learning from EEG recordings') == 1
    plain = render_slide(spec.model_copy(update={'title_art': False}), Theme(), 1, 3, roles=True)
    assert '<svg class="cover-trace"' not in plain


def test_short_numbered_heading_with_explanation_is_not_a_divider():
    slide = page(2, 'Section 2: Evaluation', 'We measured errors across several separate test sets.')
    assert identity.divider_subtitle(slide, slide_shaped=True) is None


def test_pdf_title_pages_survive_the_completed_academic_run(pipeline_storage, monkeypatch):
    theme = Theme()
    deck = Deck(id="abcdef123456", name="Study.pdf", kind="pdf", slides=[
        page(1, "Learning from EEG recordings"),
        page(2, "Methods", "Part II"),
        page(3, "Recording sessions", "Each trial starts with a calibration period."),
    ])
    monkeypatch.setattr(split, "slide_shaped", lambda *_: True)
    monkeypatch.setattr(pipeline, "LayoutChecker", _NoBrowser)
    (config.DECKS_DIR / deck.id).mkdir()
    run = {
        "id": "fedcba654321", "deck_id": deck.id, "deck_name": deck.name,
        "status": "running", "model": "mock", "theme": theme.colors(),
        "knobs": knobs.validate({"output_mode": "template", "enhancement": "pdf_enhance",
                                 "repair_loops": 0}),
        "slides": [1, 2, 3], "results": [], "summary": {}, "error": "",
        "progress": {"done": 0, "total": 3, "message": ""},
    }
    folder = config.RUNS_DIR / run["id"]
    folder.mkdir()

    pipeline._execute(run, deck, config.get_provider("mock"), theme)

    assert run["status"] == "done", run["error"]
    assert (folder / "academic_verification.json").is_file()
    assert run["section_dividers"] == {2: "Part II"}
    assert sorted(entry["slide"] for entry in run["results"]) == [1, 2, 3]
    assert [entry["calls"] for entry in run["results"] if entry["slide"] in (1, 2)] == [0, 0]
