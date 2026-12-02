"""The diagram version of a figure in the figure editor is drawn as it is on the page."""

from app.services.editor_figures import diagram_page
from pipeline import diagram_render
from pipeline.render import STATIC_DIAGRAMS
from tests.pipeline.test_diagrams import PICTURE, SPECS, spec_of

THEME = {"primary": "#0f6b7a", "accent": "#d4a017", "background": "#ffffff", "text": "#1f1f1f"}


def diagram() -> str:
    return diagram_render.render(spec_of(SPECS["bar_chart"]), "s12f1", PICTURE)


def test_the_diagram_gets_the_theme_colors_and_its_stylesheet():
    page = diagram_page(diagram(), {"theme": THEME, "knobs": {"output_mode": "template"}})
    assert "--primary:#0F6B7A" in page
    assert "--background:#FFFFFF" in page
    css, _ = diagram_render.page_assets(diagram())
    assert css
    assert css in page


def test_a_template_slide_diagram_hides_the_buttons_and_has_no_script():
    page = diagram_page(diagram(), {"theme": THEME, "knobs": {"output_mode": "template"}})
    assert STATIC_DIAGRAMS in page
    assert "<script>" not in page


def test_a_lesson_diagram_keeps_its_buttons_and_script():
    page = diagram_page(diagram(), {"theme": THEME, "knobs": {"output_mode": "lesson"}})
    assert STATIC_DIAGRAMS not in page
    assert "<script>" in page
