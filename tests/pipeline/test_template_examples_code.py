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
