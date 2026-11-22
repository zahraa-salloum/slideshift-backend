"""Row 289: a title slide after the first is a section divider, not a second cover."""
from pipeline import export
from pipeline.render import render_slide
from pipeline.schemas import SlideSpec, Theme

THEME = Theme(primary="#8b1a3a", accent="#d4a055", text="#1f1f1f", background="#ffffff")
LOGO = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


def page(number: int, **extra) -> str:
    spec = SlideSpec(layout="title", title="The need for Exploratory Data Analysis")
    return render_slide(spec, THEME, number, 20, footer="EECE 490", logo=LOGO, logo_place="cover_footer", **extra)


def test_the_first_title_slide_is_the_cover_with_its_big_logo():
    html = page(1)
    assert '<div class="cover">' in html and 'class="cover-logo"' in html and 'class="pageno cover-pageno"' in html


def test_a_later_title_slide_is_a_divider_with_the_footer_logo():
    html = page(5)
    assert '<div class="cover section">' in html
    assert 'class="cover-logo"' not in html and 'class="foot-logo"' in html
    assert '<div class="pageno">5 / 20</div>' in html     # the footer is on the slide's own background
    assert ".cover.section{background:var(--background)" in html


def test_a_template_keeps_its_cover_and_can_style_its_dividers():
    template_css = ".cover{background:var(--accent)}"
    assert ".cover.section{" in page(5, template_css=template_css)   # two classes win over .cover


def test_the_thank_you_slide_stays_a_cover():
    run = {"knobs": {"thank_you": True, "min_font_px": 14, "logo": LOGO, "logo_place": "cover_footer"},
           "theme": THEME.model_dump()}
    html = export.thank_you_page(run, 12)
    assert '<div class="cover">' in html and 'class="cover-logo"' in html
