"""The course logo (logo.py): drawn by code on template slides and the lesson header, and the deck's own
copies of it left out of what the model is offered."""
import cv2
import numpy as np
import pytest

from pipeline import figures, logo
from pipeline.lesson_render import render_lesson
from pipeline.render import render_slide
from pipeline.lesson import LessonPlan
from pipeline.schemas import Figure, SlideIR, SlideSpec, Theme

THEME = Theme(primary="#0b6e85", accent="#4f9eaf", text="#000000", background="#ffffff")


def _png(image: np.ndarray) -> bytes:
    return bytes(cv2.imencode(".png", image)[1].tobytes())


def emblem(side: int = 300) -> np.ndarray:
    """A logo on white: a ring, a word and a small mark, enough corners for features."""
    image = np.full((side, side, 3), 255, dtype=np.uint8)
    cv2.circle(image, (side // 2, side // 2), int(side * 0.42), (140, 60, 20), int(side * 0.05))
    cv2.putText(image, "LIU", (int(side * 0.2), int(side * 0.58)), cv2.FONT_HERSHEY_DUPLEX,
                side / 130, (40, 120, 30), max(2, side // 60))
    cv2.putText(image, "UNIVERSITY", (int(side * 0.18), int(side * 0.78)), cv2.FONT_HERSHEY_SIMPLEX,
                side / 520, (140, 60, 20), max(1, side // 150))
    return image


def on_grid(picture: np.ndarray, side: int) -> np.ndarray:
    """The logo as a deck carries it: smaller, on a grey grid background (CENG415 slide 1)."""
    canvas = np.full((side, side, 3), 225, dtype=np.uint8)
    canvas[::12, :] = 190
    canvas[:, ::12] = 190
    small = cv2.resize(picture, (int(side * 0.8), int(side * 0.8)), interpolation=cv2.INTER_AREA)
    offset = int(side * 0.1)
    canvas[offset:offset + small.shape[0], offset:offset + small.shape[1]] = small
    return canvas


def other_picture(side: int = 300) -> np.ndarray:
    image = np.full((side, side, 3), 255, dtype=np.uint8)
    cv2.rectangle(image, (30, 40), (250, 200), (20, 20, 200), 4)
    cv2.putText(image, "TCP/IP", (45, 140), cv2.FONT_HERSHEY_DUPLEX, 1.6, (0, 0, 0), 3)
    cv2.line(image, (20, 260), (280, 230), (0, 140, 0), 5)
    return image


def test_the_deck_copy_of_the_logo_is_found_and_other_pictures_are_not():
    mine = _png(emblem(400))
    found = logo.matching_figures(mine, {
        "s1f1": _png(on_grid(emblem(300), 260)),
        "s4f1": _png(other_picture()),
        "s5f1": _png(np.full((120, 200, 3), 255, dtype=np.uint8)),     # blank: no features at all
        "s6f1": b"not a picture",
    })
    assert found == ["s1f1"]


def test_a_logo_copy_is_not_offered_and_is_optional():
    slide = SlideIR(number=3, figures=[Figure(id="s3f1", file="a.png", width=10, height=10, logo=True),
                                       Figure(id="s3f2", file="b.png", width=10, height=10)])
    assert figures.prompt_line(slide) == "[figures] s3f2"
    check = figures.check_figures([("s3f2", [3])], [slide])
    assert check is None or check["status"] == "pass"


LOGO = logo.data_uri(_png(emblem(200)))
COVER = SlideSpec(layout="title", title="CENG415 Communication Networks", subtitle="Chapter 1")
CONTENT = SlideSpec(layout="bullets", title="Protocols", items=[{"text": "A protocol is a set of rules"}])


@pytest.mark.parametrize(("place", "cover_logo", "cover_foot", "content_foot"), [
    ("cover_footer", True, False, True),
    ("cover", True, False, False),
    ("footer", False, True, True),
    ("none", False, False, False),
])
def test_the_logo_goes_where_the_course_asks(place, cover_logo, cover_foot, content_foot):
    cover = render_slide(COVER, THEME, 1, 9, footer="CENG415 · Chapter 1", logo=LOGO, logo_place=place)
    content = render_slide(CONTENT, THEME, 2, 9, footer="CENG415 · Chapter 1", logo=LOGO, logo_place=place)
    assert ('class="cover-logo"' in cover) is cover_logo
    assert ('class="foot-logo"' in cover) is cover_foot
    assert ('class="foot-logo"' in content) is content_foot
    if content_foot:
        # The footer text moves right of the logo: 28 + 26 px wide (a square logo) + 12 (row 328).
        assert 'class="foot-course" style="left:66px"' in content


def test_no_logo_or_a_bad_one_draws_nothing():
    for value in ("", "data:image/svg+xml;base64,PHN2Zz4=", "data:image/png;base64,not-base64!"):
        html = render_slide(CONTENT, THEME, 2, 9, footer="x", logo=value, logo_place="footer")
        assert "logo" not in html.split("<body>", 1)[1]


def test_a_wide_logo_is_kept_short_in_the_footer():
    wide = logo.data_uri(_png(np.full((50, 500, 3), 30, dtype=np.uint8)))
    html = render_slide(CONTENT, THEME, 2, 9, logo=wide, logo_place="footer")
    assert 'style="width:140px"' in html


def test_the_lesson_header_shows_the_logo():
    plan = LessonPlan.model_validate({"title": "Networks", "sections": [
        {"component": "text", "heading": "Intro", "text": "A protocol", "source_slides": [1]}]})
    html = render_lesson(plan, THEME, lambda text: True, False, logo=LOGO)
    header = html.split('<header class="hero">', 1)[1].split("</header>", 1)[0]
    assert header.startswith('<img class="hero-logo"')
    assert 'class="hero-logo"' not in render_lesson(plan, THEME, lambda text: True, False)


def test_the_footer_text_is_centred_on_the_footer_logo():
    """The course text and page number sat 5 px higher than the footer logo (EENG798S run d841e66224f6)."""
    from pipeline.checks import LayoutChecker

    html = render_slide(CONTENT, THEME, 2, 9, footer="EENG798S · Chapter 1", logo=LOGO, logo_place="footer")
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip("no browser")
        browser._page.set_content(html, wait_until="load")
        middles = browser._page.evaluate("""() => ['img.foot-logo', 'div.foot-course', 'div.pageno'].map(s => {
            const r = document.querySelector(s).getBoundingClientRect(); return (r.top + r.bottom) / 2; })""")
    assert max(middles) - min(middles) <= 1, middles


def test_a_padded_cover_logo_is_drawn_at_its_visible_size():
    """The BMEN 610 cover logo was 600 by 406 with near transparent padding round a 500 by 166 seal, so
    the cover drew the seal at a third of its room. The padding is cut before the logo is placed."""
    import io as _io
    from PIL import Image
    from pipeline import logo as logo_tools

    canvas = Image.new("RGBA", (600, 406), (255, 255, 255, 20))       # faint padding
    canvas.paste(Image.new("RGBA", (500, 166), (255, 255, 255, 255)), (50, 120))
    out = _io.BytesIO()
    canvas.save(out, "PNG")
    uri = logo_tools.data_uri(out.getvalue())
    assert logo_tools.size(logo_tools.trimmed(out.getvalue())) == (500, 166)
    cover_html, _, _ = logo_tools.slide_parts(uri, "cover_top_right", True)
    drawn = logo_tools.png_of(cover_html.split('src="')[1].split('"')[0])
    assert logo_tools.size(drawn) == (500, 166)
