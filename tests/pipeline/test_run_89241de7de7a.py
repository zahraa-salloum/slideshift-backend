"""Run 89241de7de7a (EECE 490 C3, slides mode, 156 slides).

Row 299: two charts under one line of text were stacked in a narrow column beside it, as small as
icons (slides 47 and 49), slide 47's under a code panel and off the slide.
Row 300: a two column slide with both columns empty drew two empty cards above its pictures (110).
Row 301: steps and cards had no place for the slide's lead in sentence, so both replies for slide 62
were refused and it had no page.
"""
from pipeline.render import picture_place, render_slide
from pipeline.schemas import SlideSpec, Theme

CHART = {"src": "data:image/png;base64,AA", "alt": "chart", "width": 517, "height": 569}


def _spec(**fields) -> SlideSpec:
    return SlideSpec.model_validate({"title": "Visualization Analysis: Outliers", **fields})


def test_two_figures_under_a_short_text_go_under_it():
    figures = {"s49f1": CHART, "s49f2": {**CHART, "width": 595, "height": 471}}
    short = _spec(layout="bullets", items=["Boxplots are an easy way to check for outliers in a feature."],
                  figures=["s49f1", "s49f2"])
    assert picture_place(short, figures, 49) == "below"
    # One figure, or a long text, keeps its place beside the text.
    assert picture_place(_spec(layout="bullets", items=["a"], figures=["s49f1"]), figures, 49) == "right"
    long = _spec(layout="bullets", items=[f"point {n}" for n in range(6)], figures=["s49f1", "s49f2"])
    assert picture_place(long, figures, 49) == "right"


def test_empty_columns_are_not_drawn():
    spec = _spec(layout="two_column", left={"heading": "", "items": []}, right={"heading": "", "items": []},
                 figures=["s110f1"])
    html = render_slide(spec, Theme(), 110, 157, figures={"s110f1": CHART})
    assert 'class="cols"' not in html and 'class="col"' not in html


def test_steps_and_cards_show_their_lead_in_sentence():
    lead = "Principal Component Analysis (PCA) is a dimensionality reduction technique."
    for layout, items in (("steps", ["Standardization", "Covariance"]), ("cards", ["Standardization", "Covariance"])):
        spec = _spec(layout=layout, text=lead, items=items)
        assert spec.problems([layout]) == []
        html = render_slide(spec, Theme(), 62, 157)
        assert html.index(lead) < html.index("Standardization")


def test_numbers_a_numbered_list_draws_are_not_lost():
    """Row 303: slide 124 numbered its two points "1." and "2."; shown as steps 1 and 2, both numbers
    were reported lost. Turned into bullets (slide 25), they are lost."""
    from pipeline.checks import text_source

    source = ["1. Images have strong shadows.\n2. Augmentation may help balance the dataset."]
    steps = "<ol><li>Images have strong shadows.</li><li>Augmentation may help balance the dataset.</li></ol>"
    bullets = steps.replace("<ol>", "<ul>").replace("</ol>", "</ul>")
    lost = lambda html: next(c for c in text_source.check_text(html, source, 0.6, []) if c["name"] == "lost_text")
    assert lost(steps)["status"] == "pass"
    assert lost(bullets)["status"] == "fail"
    assert text_source.list_numbers('<ol class="own"><li>1. a</li></ol>') == set()


def test_hanging_spaces_of_a_code_output_are_no_overflow():
    """Row 304 (run 4ef6f323b279): a table printed in a code panel "reached 638 px" on a 390 px phone,
    because the spaces at the end of its wrapped lines hang past the box. The panel showed every line."""
    import pytest
    from pipeline.checks import LayoutChecker

    row = "PassengerId" + " " * 40 + "Survived" + " " * 40 + "Pclass"
    html = ('<!DOCTYPE html><html><body style="margin:16px"><pre style="white-space:pre-wrap;overflow-wrap:anywhere;'
            f'font-size:14px;margin:0">{row}\n{row}</pre></body></html>')
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        data, _, _ = browser.measure(html, 14, width=390, free_height=True)
        assert data["overflow"] == []
        wide = html.replace("white-space:pre-wrap;overflow-wrap:anywhere;", "white-space:pre;")
        data, _, _ = browser.measure(wide, 14, width=390, free_height=True)
        assert data["overflow"]                      # text that really runs off is still found


def test_a_long_label_of_a_downward_flow_wraps_wider():
    """Row 305 (run 4ef6f323b279 screen 118): wrapped at 16 to 20 characters, five boxes of a title and a
    sentence each were narrow and five lines tall, and the flow ran off the screen."""
    from pipeline import diagram_render, diagrams

    label = "Visualize the Data\n\nPlot the time series data to identify patterns."
    spec = diagrams.Flow.model_validate({"kind": "flow", "direction": "down", "nodes": [
        {"id": f"n{i}", "label": label} for i in range(5)],
        "edges": [{"from": f"n{i}", "to": f"n{i + 1}"} for i in range(4)]})
    narrow = diagram_render.NARROW["flow"]
    layout = diagram_render.flow_layout(spec, narrow, True)
    widest = max(box[2] for box in layout["boxes"].values())
    assert widest <= narrow and all(len(line) <= 30 for box in layout["boxes"].values() for line in box[4])
    assert all(len(box[4]) <= 4 for box in layout["boxes"].values())


def test_a_rebuilt_figure_with_no_room_shows_its_picture():
    """Row 306: slide 92 (three code panels and a table) ran off the slide in every run and screen 118
    of the lecture (a flow of five boxes) ran off its screen. A rebuilt figure on a page that still does
    not fit shows its picture, which shrinks to fit, and stays so when the page is built again."""
    from pipeline import figures as figure_tools
    from pipeline.render import _side_heights

    record = {"figure": "s92f1", "status": "rebuilt"}
    sources = {"s92f1": {**CHART, "width": 1400, "height": 263, "diagram": "<div>panel</div>", "fits_slide": True,
                         "record": record},
               "s92f4": {**CHART, "width": 600, "height": 690}}
    assert "s92f1" not in _side_heights(["s92f1", "s92f4"], sources)       # a panel grows with its content
    figure_tools.no_room(sources, ["s92f1"])
    assert sources["s92f1"]["fits_slide"] is False and record["no_room"] is True
    assert "diagram" not in figure_tools.on_fixed_slides(sources)["s92f1"]
    assert 's92f1"] img{max-height' in _side_heights(["s92f1", "s92f4"], sources)   # now a picture, sized


def test_more_than_three_figures_go_under_the_text():
    figures = {f"s92f{n}": CHART for n in range(1, 5)}
    spec = _spec(layout="bullets", items=["In this dataset", "Date: 391 different days", "Time: 24, 15 and 6"],
                 figures=list(figures))
    assert picture_place(spec, figures, 92) == "below"


def test_a_lecture_screen_still_too_tall_gives_up_its_diagram():
    import json

    from pipeline import lesson

    plan = lesson.LessonPlan.model_validate(json.loads(json.dumps({"title": "T", "subtitle": "", "sections": [
        {"component": "figure", "heading": "Decomposition", "figures": ["s93f1"], "source_slides": [93],
         "reason": "r"}]})))
    figures = {"s93f1": {"diagram": "<div>flow</div>", "fits_slide": True}}
    # [content px, screen px, ..., sections on the screen, picture rows]: 1300 px on a 720 px screen.
    tall = [[1300, 720, 0, 0, [], [1], []]]
    assert lesson._stuck_diagrams(plan, tall, figures, 14) == ["s93f1"]
    assert lesson._stuck_diagrams(plan, [[700, 720, 0, 0, [], [1], []]], figures, 14) == []
    figures["s93f1"]["fits_slide"] = False                       # already its picture
    assert lesson._stuck_diagrams(plan, tall, figures, 14) == []
