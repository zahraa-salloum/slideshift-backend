import base64
import copy
import io

from PIL import Image, ImageDraw

from app.schemas.editor import FigureOut, FigureVersion
from app.services import editor_look
from pipeline.palettes import readability_problems
from pipeline.schemas import Theme


def _input(edge=(255, 255, 255, 255), font="Source Serif 4"):
    image = Image.new("RGBA", (240, 160), edge)
    ImageDraw.Draw(image).line((35, 60, 180, 102), fill="#123333", width=4)
    data = io.BytesIO()
    image.save(data, "PNG")
    png = f"data:image/png;base64,{base64.b64encode(data.getvalue()).decode()}"
    figure = FigureOut(
        id="s1f1",
        slide=1,
        kind="picture",
        status="picture",
        can_new_picture=False,
        versions=[FigureVersion(key="original", label="Original", on_page=True)],
    )
    state = {
        "id": "aabbcc112233",
        "slides": [1],
        "theme": {
            "primary": "#DBE2EF",
            "accent": "#3F72AF",
            "text": "#F9F7F7",
            "background": "#112D4E",
        },
        "knobs": {
            "output_mode": "template",
            "font": font,
            "slide_template": "horizon",
            "min_font_px": 14,
        },
        "results": [
            {
                "slide": 1,
                "spec": {
                    "layout": "figure",
                    "title": "Amplifier",
                    "text": "Original values",
                    "figures": ["s1f1"],
                },
            }
        ],
    }
    return state, [figure], {"s1f1": {"src": png, "alt": "Amplifier", "width": 240, "height": 160}}


def test_white_crop_on_dark_canvas_gets_readable_light_look():
    state, figures, sources = _input()
    proposal = editor_look.suggest(state, figures, sources)
    assert proposal is not None
    assert proposal.template_id == "classic"
    assert proposal.font == "Inter"
    primary, main_accent, text, background = proposal.colors
    assert primary == "#112D4E"
    assert background == "#FFFFFF"
    assert not readability_problems(
        Theme(primary=primary, accent=main_accent, background=background, text=text)
    )


def test_transparent_and_unused_figures_do_not_trigger_a_background_suggestion():
    state, figures, sources = _input((255, 255, 255, 0), font="Inter")
    assert editor_look.suggest(state, figures, sources) is None
    state, figures, sources = _input(font="Inter")
    state["results"][0]["spec"]["figures"] = []
    assert editor_look.suggest(state, figures, sources) is None


def test_preview_uses_its_own_look_and_leaves_the_saved_slide_intact(monkeypatch):
    state, figures, sources = _input()
    original = copy.deepcopy(state)
    monkeypatch.setattr(editor_look.edits, "_context", lambda state: (None, [], None, sources))
    suggestion = editor_look.suggest(state, figures, sources)
    assert suggestion
    html = editor_look.preview(state, 1, suggestion)
    assert html
    assert "--background:#FFFFFF" in html
    assert "Amplifier" in html
    assert "Original values" in html
    assert 'data-figure="s1f1"' in html
    assert state == original
    assert editor_look.preview(state, 2, suggestion) is None
