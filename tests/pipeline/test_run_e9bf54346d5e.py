"""Run e9bf54346d5e: CENG415 chapter 2 uploaded again (76 slides, Gemini 3.5 Flash Lite), 10 slides failed.

Row 196: a third level of bullets written by the model ("POP" and its "authorization ... and download")
was dropped when the reply was read, so the slide lost text (slide 50). The structure check failed a
two column slide headed "server:" and "clients:" because "communicate with server" holds the word of
the heading "server:" (slide 7).
"""
from pipeline.checks.structure import check_structure
from pipeline.schemas import SlideSpec


def test_a_third_level_of_bullets_is_kept_under_the_second():
    spec = SlideSpec.model_validate({"layout": "bullets", "title": "Mail access protocols", "items": [
        {"text": "Mail access protocol: retrieval from server", "sub": [
            {"text": "POP: Post Office Protocol", "sub": ["authorization (agent <-->server) and download"]},
            {"text": "IMAP: Internet Mail Access Protocol", "sub": ["more features (more complex)"]},
            "HTTP: Hotmail, Yahoo! Mail, etc."]}]})
    assert spec.items[0].sub == ["POP: Post Office Protocol", "authorization (agent <-->server) and download",
                                 "IMAP: Internet Mail Access Protocol", "more features (more complex)",
                                 "HTTP: Hotmail, Yahoo! Mail, etc."]


def test_a_one_word_column_heading_is_a_heading_though_a_bullet_uses_its_word():
    outline = [{"text": "server:", "sub": False, "bullet": False},
               {"text": "always-on host", "sub": True, "bullet": True},
               {"text": "permanent IP address", "sub": True, "bullet": True},
               {"text": "clients:", "sub": False, "bullet": False},
               {"text": "communicate with server", "sub": True, "bullet": True},
               {"text": "may have dynamic IP addresses", "sub": True, "bullet": True}]
    html = ('<div class="col"><h2>server:</h2><ul><li>always-on host</li><li>permanent IP address</li></ul></div>'
            '<div class="col"><h2>clients:</h2><ul><li>communicate with server</li>'
            "<li>may have dynamic IP addresses</li></ul></div>")
    assert check_structure(html, outline)["status"] == "pass"
