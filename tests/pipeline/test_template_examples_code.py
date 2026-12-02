"""Row 271: the template previews show a code panel, the look of a code screenshot rebuilt (row 264),
so a lecturer and an admin see it in each template and palette before a run."""
from pipeline import template_examples
from pipeline.schemas import Theme


def test_the_slide_previews_have_a_code_example_keyed_code():
    pages = template_examples.example_slides("classic", Theme())
    keys = [page["layout"] for page in pages]
    assert len(keys) == len(set(keys))                                  # the preview tracks pages by key
    code = next(page for page in pages if page["layout"] == "code")
    assert code["label"] == "Code" and 'class="cb"' in code["html"] and "Loaded in 0.20 s" in code["html"]


def test_the_example_lecture_has_a_code_panel():
    assert template_examples.example_lesson("classic", Theme()).count('class="cb"') == 1


def test_process_preview_counts_clipped_text_but_accepts_arrows_between_steps():
    import pytest
    from pipeline.checks import LayoutChecker

    process = next(page["html"] for page in template_examples.example_slides("classic", Theme())
                   if page["layout"] == "process")
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        normal, _, _ = browser.measure(process, 14)
        assert normal is not None and not normal["clipped"]
        style = "<style>.process > li:first-child .pt{white-space:nowrap;font-size:54px}</style>"
        broken, _, _ = browser.measure(process.replace("</head>", style + "</head>"), 14)
        assert broken is not None
        assert any("Resolve DNS" in report and "text overflows box" in report for report in broken["clipped"])
