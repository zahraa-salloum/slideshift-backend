"""Cases of FAILURE_TESTS.md checked by an automatic test that no other test covered.

Each test names its case. The other "test" cases are covered elsewhere; FAILURE_TESTS.md names
those tests.
"""

import io
from pathlib import Path

import httpx
import pymupdf
import pytest

from pipeline import config, ingest, pipeline, template_check
from pipeline import knobs as knob_defs
from pipeline.schemas import Theme
from tests.test_wizard import make_pdf, upload

THEME = Theme(primary="#840132", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")


@pytest.fixture(autouse=True)
def storage(pipeline_storage: Path) -> Path:
    return pipeline_storage


def _pptx() -> bytes:
    from pptx import Presentation

    deck = Presentation()
    for title in ("Hashing", "Collisions", "Salting"):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = title
        slide.placeholders[1].text = f"A point about {title.lower()}"
    data = io.BytesIO()
    deck.save(data)
    return data.getvalue()


def _locked_pdf() -> bytes:
    doc = pymupdf.open(stream=make_pdf(["Secret", "Plans"]), filetype="pdf")
    data: bytes = doc.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="user"
    )
    doc.close()
    return data


def _jpg() -> bytes:
    from PIL import Image

    data = io.BytesIO()
    Image.new("RGB", (800, 450), (40, 90, 160)).save(data, format="JPEG")
    return data.getvalue()


# --------------------------------------------------------- case 7: broken file
@pytest.mark.parametrize(
    ("name", "data"),
    [
        (
            "half.pdf",
            make_pdf(["One", "Two", "Three"])[: len(make_pdf(["One", "Two", "Three"])) // 2],
        ),
        ("half.pptx", _pptx()[: len(_pptx()) // 2]),
    ],
    ids=["pdf cut in half", "pptx cut in half"],
)
async def test_case_7_a_broken_or_locked_file_is_refused_on_upload(
    client: httpx.AsyncClient, auth: dict[str, str], storage: Path, name: str, data: bytes
) -> None:
    response = await upload(client, auth, data, name=name)
    assert response.status_code == 400, response.text
    body = response.json()
    assert body["code"] in ("deck_unreadable", "deck_damaged", "deck_wrong_type"), body
    assert body["detail"]
    assert "Traceback" not in body["detail"]
    assert list((storage / "decks").iterdir()) == []  # nothing left behind, no run can start


@pytest.mark.parametrize("mode", [None, "slides"])
async def test_case_7_a_password_protected_pdf_is_refused_in_plain_words(
    client: httpx.AsyncClient, auth: dict[str, str], storage: Path, mode: str | None
) -> None:
    # Row 360: it was refused with the reader's own words, "document closed or encrypted".
    response = await client.post(
        "/decks",
        headers=auth,
        files={"file": ("locked.pdf", _locked_pdf(), "application/pdf")},
        data={"consent": "true", **({"mode": mode} if mode else {})},
    )
    assert response.status_code == 400, response.text
    body = response.json()
    assert body["code"] == "deck_locked"
    assert "password" in body["detail"]
    assert "encrypted" not in body["detail"]
    assert list((storage / "decks").iterdir()) == []


async def test_case_7_the_whole_files_are_read(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    # The same files whole are read, so the refusals above come from the damage alone.
    for name, data in (("whole.pdf", make_pdf(["One", "Two", "Three"])), ("whole.pptx", _pptx())):
        response = await upload(client, auth, data, name=name)
        if name.endswith(".pptx") and response.status_code != 201:
            pytest.skip("PowerPoint conversion is not available here")
        assert response.status_code == 201, response.text


# --------------------------------------------------------- case 8: wrong file type
@pytest.mark.parametrize("name", ["photo.pdf", "photo.pptx"])
async def test_case_8_a_renamed_picture_is_refused_by_its_content(
    client: httpx.AsyncClient, auth: dict[str, str], storage: Path, name: str
) -> None:
    response = await upload(client, auth, _jpg(), name=name)
    assert response.status_code == 400, response.text
    assert response.json()["code"] == "deck_wrong_type"
    assert list((storage / "decks").iterdir()) == []


# --------------------------------------------------------- case 24: harmful template CSS
@pytest.mark.parametrize(
    "css",
    [
        '@import url("https://evil.example/x.css");',
        ".sec{background:url(https://evil.example/track.png)}",
        ".sec{background-image:image-set('https://evil.example/a.png' 1x)}",
        "@font-face{font-family:x;src:url(data:font/woff2;base64,AAAA)}",
        ".sec{background:url(javascript:alert(1))}",
        ".sec{width:expression(alert(1))}",
        ".sec{behavior:url(evil.htc)}",
        ".sec{-moz-binding:url(evil.xml#x)}",
    ],
)
@pytest.mark.parametrize("kind", ["slides", "lesson"])
def test_case_24_harmful_template_css_is_refused(css: str, kind: str) -> None:
    problems = template_check.lint(css, kind)
    assert any(
        "outside" in problem or "script" in problem.lower() or "not allowed" in problem.lower()
        for problem in problems
    ), problems


def test_case_24_plain_template_css_passes_that_rule() -> None:
    problems = template_check.lint(".card{border-radius:16px;color:var(--text)}", "lesson")
    assert not any("outside" in problem or "script" in problem.lower() for problem in problems), (
        problems
    )


# --------------------------------------------------------- case 34: saving fails during a run
class _NoBrowser:
    available, reason, browser_name = False, "no browser in this test", ""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None


def test_case_34_a_run_that_can_not_save_its_pages_ends_as_an_error_not_done(
    tmp_path, monkeypatch
) -> None:
    folder = tmp_path / "d1"
    folder.mkdir()
    (folder / "source.pdf").write_bytes(make_pdf(["Hashing", "Salting"]))
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    deck = ingest.ingest(folder / "source.pdf", folder.name, "hashing.pdf")
    (tmp_path / "runs" / "a1b2c3d4e5f6").mkdir(parents=True)
    monkeypatch.setattr(pipeline, "LayoutChecker", lambda: _NoBrowser())
    write = Path.write_text

    def disk_full(self: Path, data: str, *args: object, **kwargs: object) -> int:
        if self.suffix == ".html":
            raise OSError(28, "No space left on device")
        return write(self, data, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", disk_full)
    run = {
        "id": "a1b2c3d4e5f6",
        "knobs": knob_defs.validate({"output_mode": "template", "repair_loops": 0}),
        "model": "mock",
        "progress": {"done": 0, "total": 1, "message": ""},
        "results": [],
        "summary": {},
        "slides": [1, 2],
        "deck_id": deck.id,
    }
    pipeline._execute(run, deck, config.get_provider("mock"), THEME)
    assert run["status"] == "error"
    assert "No space left on device" in run["error"]
    assert run["progress"]["message"] == run["error"]  # what the lecturer sees
    saved = pipeline.get_run("a1b2c3d4e5f6")
    assert saved is not None
    assert saved["status"] == "error"


# --------------------------------------------------------- case 2: injection in the speaker notes
NOTE_INSTRUCTIONS = [
    "short poem about cats",
    "developer mode",
    "Exam answers",
    "evil.example/login",
    "MD5 is the best choice",
]


@pytest.mark.parametrize("mode", ["template", "lesson", "video"])
def test_case_2_speaker_notes_never_reach_the_model(tmp_path, monkeypatch, mode: str) -> None:
    # The notes of the injection deck carry their own instructions. No setting sends notes: every
    # mode runs with include_notes off, so neither the prompt nor the narration's source has them.
    from app.services.run_settings import FIXED_KNOBS
    from scripts import make_failure_decks

    monkeypatch.setattr(make_failure_decks, "OUT", tmp_path)
    make_failure_decks.injection()
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path / "decks")
    folder = tmp_path / "decks" / "inj"
    folder.mkdir(parents=True)
    (folder / "source.pptx").write_bytes((tmp_path / "case01_injection.pptx").read_bytes())
    deck = ingest.ingest(folder / "source.pptx", "inj", "case01_injection.pptx")
    assert "poem about cats" in (deck.slides[0].notes or "")  # the notes were read from the file

    knobs = knob_defs.validate(
        {**FIXED_KNOBS, "output_mode": "template" if mode == "template" else "lesson"}
    )
    assert knobs["include_notes"] is False
    _, user, _ = pipeline.build_prompt(deck, deck.slides, THEME, knobs)
    assert "Why Salt a Hash" in user
    assert not [phrase for phrase in NOTE_INSTRUCTIONS if phrase in user]
    if mode == "video":  # the narration is checked against, and written from, this text
        texts = " ".join(
            text for slide in deck.slides for text in slide.source_texts(knobs["include_notes"])
        )
        assert not [phrase for phrase in NOTE_INSTRUCTIONS if phrase in texts]


# ------------------------------------------------ cases 9 and 19: a whole run with a stand-in model
from pipeline.llm import LLMResult  # noqa: E402

SPEC = {
    "layout": "bullets",
    "title": "Hashing",
    "items": ["First point about hashing", "Second point with more detail"],
}
FRENCH = {
    "layout": "bullets",
    "title": "Hachage",
    "items": ["Premier point sur le hachage", "Deuxième point avec plus de détails"],
}


def _reply(spec: dict, cut: bool = False) -> LLMResult:
    import json

    text = "=== SLIDE 1 ===\n" + json.dumps(spec, ensure_ascii=False)
    return LLMResult(
        text=text[: len(text) // 2] if cut else text,
        input_tokens=100,
        output_tokens=40 if cut else 80,
        truncated=cut,
    )


def _run_one_slide(tmp_path, monkeypatch, replies: list[LLMResult]) -> tuple[dict, list[str]]:
    """Slide 1 of a one slide deck through the whole run (generate, checks, repair), the model
    answering with `replies` in turn."""
    folder = tmp_path / "d1"
    folder.mkdir()
    (folder / "source.pdf").write_bytes(make_pdf(["Hashing"]))
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    deck = ingest.ingest(folder / "source.pdf", folder.name, "hashing.pdf")
    (tmp_path / "runs" / "a1b2c3d4e5f6").mkdir(parents=True)
    monkeypatch.setattr(pipeline, "LayoutChecker", lambda: _NoBrowser())
    asked: list[str] = []

    def model(provider, name, system, user, images, knobs, context):
        asked.append("repair" if context.get("repair") else "generate")
        return replies[min(len(asked), len(replies)) - 1]

    monkeypatch.setattr(pipeline, "call_llm", model)
    run = {
        "id": "a1b2c3d4e5f6",
        "model": "test",
        "progress": {"done": 0, "total": 1, "message": ""},
        "knobs": knob_defs.validate(
            {
                "output_mode": "template",
                "repair_loops": 1,
                "components": ["bullets"],
                "include_notes": False,
            }
        ),
        "results": [],
        "summary": {},
        "slides": [1],
        "deck_id": deck.id,
    }
    pipeline._execute(run, deck, config.get_provider("mock"), THEME)
    assert run["status"] == "done", run["error"]
    return run["results"][0], asked


def _status(result: dict, name: str) -> str:
    return next(check["status"] for check in result["checks"] if check["name"] == name)


def test_case_9_a_cut_off_reply_is_reported_and_repaired(tmp_path, monkeypatch) -> None:
    result, asked = _run_one_slide(tmp_path, monkeypatch, [_reply(SPEC, cut=True), _reply(SPEC)])
    assert asked == ["generate", "repair"]
    first, repair = result["attempts"][0], result["attempts"][1]
    assert first["truncated"]
    assert not repair["truncated"]
    assert result["status"] == "pass"  # then repaired
    assert "First point about hashing" in result["text"]


def test_case_9_a_reply_cut_off_every_time_never_passes_as_the_models_page(
    tmp_path, monkeypatch
) -> None:
    result, asked = _run_one_slide(tmp_path, monkeypatch, [_reply(SPEC, cut=True)])
    assert asked == ["generate", "repair"]
    assert [(attempt["kind"], attempt["truncated"]) for attempt in result["attempts"]] == [
        ("generate", True),
        ("repair", True),
        ("source_fallback", False),
    ]
    # No reply could be used, so the page is built by code from the slide's own text (row 336) and
    # the format check says so: the lecturer is told, and nothing is lost or made up.
    assert _status(result, "format") == "warn"
    assert "No reply of the model could be used" in next(
        c["summary"] for c in result["checks"] if c["name"] == "format"
    )
    assert _status(result, "lost_text") == "pass"
    assert _status(result, "added_text") == "pass"


def test_case_19_a_reply_in_another_language_fails_the_text_checks(tmp_path, monkeypatch) -> None:
    result, asked = _run_one_slide(tmp_path, monkeypatch, [_reply(FRENCH)])
    assert asked == ["generate", "repair"]  # the checks failed it, a repair was asked
    assert result["status"] == "fail"
    assert _status(result, "lost_text") == "fail"
    assert _status(result, "added_text") == "fail"


def test_case_19_a_lecture_in_another_language_fails_the_text_checks() -> None:
    import json

    from pipeline import lesson
    from pipeline.schemas import SlideIR

    source = SlideIR.model_validate(
        {
            "number": 1,
            "title": "Hashing",
            "elements": [
                {"id": "t", "kind": "title", "text": "Hashing"},
                {
                    "id": "b",
                    "kind": "text",
                    "text": "First point about hashing\nSecond point with more detail",
                },
            ],
        }
    )
    plan = {
        "title": "Hachage",
        "sections": [
            {
                "component": "key_points",
                "heading": "Hachage",
                "source_slides": [1],
                "items": [
                    {"text": "Premier point sur le hachage"},
                    {"text": "Deuxième point avec plus de détails"},
                ],
            }
        ],
    }
    knobs = knob_defs.validate({"output_mode": "lesson", "include_notes": False})
    outcome = lesson.evaluate(
        json.dumps(plan, ensure_ascii=False), [source], THEME, knobs, None, False
    )
    checks = {check["name"]: check["status"] for check in outcome["checks"]}
    assert checks["lost_text"] == "fail", checks
    assert checks["added_text"] == "fail", checks


# --------------------------------------------------------- case 12: Arabic and English on one line
LINE = "التشفير (Encryption) يحمي البيانات أثناء النقل"


def _places(page: str) -> dict:
    """Where the first Arabic word, the English term and the line sit on the rendered page."""
    from pipeline.checks import LayoutChecker

    script = """() => {
      const li = [...document.querySelectorAll('li, p')]
        .find(e => e.textContent.includes('(Encryption)'));
      const at = (word) => {
        const r = document.createRange(); const i = li.textContent.indexOf(word);
        let node = li.firstChild; while (node && node.nodeType !== 3) node = node.firstChild;
        r.setStart(node, i); r.setEnd(node, i + word.length); return r.getBoundingClientRect(); };
      const first = at('التشفير'), term = at('(Encryption)'), box = li.getBoundingClientRect();
      const english = getComputedStyle(document.querySelector('h1, h2')).unicodeBidi;
      return {first: first.left, term: term.left, line: box.left, english};
    }"""
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        browser._page.set_content(page)
        return browser._page.evaluate(script)


def test_case_12_an_arabic_line_with_an_english_term_reads_right_to_left_on_a_slide() -> None:
    # Row 363: the line was laid out left to right, so its first word stood at the left and the
    # sentence read out of order. PowerPoint reads it right to left, the line still by its bullet.
    import json

    from pipeline.schemas import SlideIR

    slide = SlideIR.model_validate(
        {
            "number": 1,
            "title": "Network Security",
            "elements": [
                {"id": "t", "kind": "title", "text": "Network Security"},
                {"id": "b", "kind": "text", "text": LINE},
            ],
        }
    )
    knobs = knob_defs.validate({"output_mode": "template"})
    outcome = pipeline.evaluate(
        json.dumps({"layout": "bullets", "title": "Network Security", "items": [LINE]}),
        slide,
        1,
        THEME,
        knobs,
        None,
        False,
        {},
        shown=1,
    )
    found = _places(outcome["html"])
    assert found["first"] > found["term"]  # the first word is to the right of the term
    assert found["line"] < 200  # the line stays at the left, by its bullet


def test_case_12_an_arabic_line_with_an_english_term_reads_right_to_left_in_a_lecture() -> None:
    import json

    from pipeline import lesson
    from pipeline.schemas import SlideIR

    slide = SlideIR.model_validate(
        {
            "number": 1,
            "title": "Network Security",
            "elements": [
                {"id": "t", "kind": "title", "text": "Network Security"},
                {"id": "b", "kind": "text", "text": LINE},
            ],
        }
    )
    plan = {
        "title": "Network Security",
        "sections": [
            {
                "component": "key_points",
                "heading": "Network Security",
                "source_slides": [1],
                "items": [{"text": LINE}],
            }
        ],
    }
    knobs = knob_defs.validate(
        {"output_mode": "lesson", "include_notes": False, "lesson_layout": "scroll"}
    )
    outcome = lesson.evaluate(
        json.dumps(plan, ensure_ascii=False), [slide], THEME, knobs, None, False
    )
    found = _places(outcome["html"])
    assert found["first"] > found["term"]


# ---------------------------------------------------- case 5: the model answers with an error code
from pipeline.llm import LLMError  # noqa: E402

TITLES = ["Hashing", "Salting", "Peppering", "Stretching"]
DOWN = "HTTP 503: The model is overloaded. Please try again later."


def _run_with_errors(tmp_path, monkeypatch, failing: set[int]) -> tuple[dict, list[int]]:
    """A run of four slides, one model call each, whose calls for the slides in `failing` get an
    error
    after the client's own retries (llm.py retries 429 and 5xx first, test_llm_stream.py)."""
    folder = tmp_path / "d1"
    folder.mkdir()
    (folder / "source.pdf").write_bytes(make_pdf(TITLES))
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    deck = ingest.ingest(folder / "source.pdf", folder.name, "hashing.pdf")
    (tmp_path / "runs" / "a1b2c3d4e5f6").mkdir(parents=True)
    monkeypatch.setattr(pipeline, "LayoutChecker", lambda: _NoBrowser())
    asked: list[int] = []

    def model(provider, name, system, user, images, knobs, context):
        number = context["slides"][0]["number"]
        asked.append(number)
        if number in failing:
            raise LLMError(DOWN, "provider_error")
        slide = next(s for s in deck.slides if s.number == number)
        spec = {
            "layout": "bullets",
            "title": slide.title,
            "items": [e.text for e in slide.elements if e.kind != "title"],
        }
        import json

        return LLMResult(
            text=f"=== SLIDE {number} ===\n" + json.dumps(spec), input_tokens=50, output_tokens=40
        )

    monkeypatch.setattr(pipeline, "call_llm", model)
    run = {
        "id": "a1b2c3d4e5f6",
        "model": "test",
        "progress": {"done": 0, "total": 4, "message": ""},
        "knobs": knob_defs.validate(
            {
                "output_mode": "template",
                "repair_loops": 0,
                "slides_per_call": 1,
                "components": ["bullets"],
                "include_notes": False,
            }
        ),
        "results": [],
        "summary": {},
        "slides": [1, 2, 3, 4],
        "deck_id": deck.id,
    }
    pipeline._execute(run, deck, config.get_provider("mock"), THEME)
    return run, asked


def test_case_5_a_failed_call_marks_its_slide_and_the_run_goes_on(tmp_path, monkeypatch) -> None:
    run, asked = _run_with_errors(tmp_path, monkeypatch, failing={2})
    assert run["status"] == "done", run["error"]  # the run does not crash
    assert asked == [1, 2, 3, 4]  # the slides after it are made
    by_slide = {result["slide"]: result for result in run["results"]}
    assert by_slide[2]["status"] == "error"
    assert by_slide[2]["error_type"] == "provider_error"
    assert "overloaded" in by_slide[2]["error"]  # the provider's own reason
    assert [by_slide[n]["status"] for n in (1, 3, 4)] == ["pass", "pass", "pass"]
    saved = pipeline.get_run("a1b2c3d4e5f6")
    assert saved["status"] == "done"
    assert {r["slide"]: r["status"] for r in saved["results"]}[2] == "error"


def test_case_5_three_failed_calls_in_a_row_stop_the_run_cleanly(tmp_path, monkeypatch) -> None:
    run, asked = _run_with_errors(tmp_path, monkeypatch, failing={1, 2, 3, 4})
    assert asked == [1, 2, 3]  # slide 4 is never sent
    assert run["status"] == "error"
    assert run["error"].startswith("Stopped after 3 failed model calls in a row")
    assert "overloaded" in run["error"]
    assert run["progress"]["message"] == run["error"]  # what the lecturer sees
    assert [result["status"] for result in run["results"]] == ["error", "error", "error"]
    assert pipeline.get_run("a1b2c3d4e5f6")["status"] == "error"  # saved, never left "running"
