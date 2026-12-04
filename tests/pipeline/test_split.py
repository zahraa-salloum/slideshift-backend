"""Split dense pages (split.py): a page too full for one slide becomes several slides, planned by the model,
checked by code so no line of the page is lost. No test calls a real model."""
import json

from pipeline import config, edits, pipeline, split
from pipeline.llm import LLMResult
from pipeline.schemas import Deck

from .test_creative import PNG, THEME, _NoBrowser, knobs as creative_knobs, old_slide

ATOM = [f"Point {k} about the nucleus of the atom and the charge of its particles" for k in range(16)]
DECK = Deck(id="0d0d0d0d0d0d", name="Atoms", kind="pdf", slides=[
    old_slide(1, ["Atoms are tiny"]),
    old_slide(2, ATOM, figure=True),
    old_slide(3, ["Ions have a charge"]),
])


def reply(rows) -> LLMResult:
    return LLMResult(text=json.dumps({"slides": rows}), input_tokens=10, output_tokens=5)


def test_only_full_pages_are_dense():
    assert split.is_dense(DECK, 2, 120) and not split.is_dense(DECK, 1, 120) and not split.is_dense(DECK, 2, 0)


def test_the_model_plans_and_code_places_every_line():
    calls = []

    def ask(system, user, context):
        calls.append(user)
        return reply([{"title": "The nucleus", "lines": ["2.1", "2.2", "2.3"], "figures": ["s2f1"]},
                      {"title": "Arad", "lines": ["2.5", "2.4", "2.6"]}])       # lines 2.7 to 2.16 left out
    rows, record = split.plan_page(DECK, DECK.slides[1], 120, ask)
    placed = [i for r in rows for i in r["lines"]]
    assert sorted(placed, key=lambda i: int(i.split(".")[1])) == [f"2.{k}" for k in range(1, 17)]   # none lost
    assert rows[1]["lines"][:3] == ["2.4", "2.5", "2.6"]                     # the page's order
    assert rows[1]["title"] == "Old 2"                                       # not the page's words
    assert len(calls) == 2 and "on no slide" in calls[1]                    # told once, then kept
    assert record["status"] == "kept with findings"


def test_an_unreadable_plan_is_cut_by_code():
    rows, record = split.plan_page(DECK, DECK.slides[1], 120, lambda *a: LLMResult(text="no json"))
    assert record["status"] == "cut by code" and len(rows) > 1
    assert rows[0]["title"].startswith("Old 2 (1 of") and rows[0]["figures"] == ["s2f1"]
    assert [i for r in rows for i in r["lines"]] == [f"2.{k}" for k in range(1, 17)]
    assert all(sum(split.words(l["text"]) for l in split.page_lines(DECK, 2) if l["id"] in r["lines"]) <= split.PART_WORDS for r in rows)


def test_a_run_turns_a_full_page_into_several_slides(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path / "decks")
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(pipeline, "LayoutChecker", lambda: _NoBrowser())
    monkeypatch.setattr(edits, "LayoutChecker", lambda: _NoBrowser())
    folder = tmp_path / "decks" / DECK.id
    (folder / "figures").mkdir(parents=True)
    (folder / "figures" / "s2f1.png").write_bytes(PNG)
    (folder / "deck.json").write_text(DECK.model_dump_json(), encoding="utf-8")
    run = {"id": "d1d2d3d4d5d6", "created": "2026-11-28T10:00:00", "status": "running", "label": "",
           "deck_id": DECK.id, "deck_name": DECK.name, "provider": "mock", "model": "mock", "theme": THEME.colors(),
           "knobs": creative_knobs(creative=False, split_dense_words=150), "slides": [1, 2, 3],
           "progress": {"done": 0, "total": 3, "message": ""}, "results": [], "summary": {}, "error": ""}
    (config.RUNS_DIR / run["id"]).mkdir(parents=True)
    pipeline._execute(run, DECK, config.get_provider("mock"), THEME)
    assert run["status"] == "done", run["error"]
    became = run["split"]["became"]
    assert run["opening_slide"]["number"] == 1 and run["results"][0]["spec"]["layout"] == "title"
    assert became["1"] == [2] and len(became["2"]) >= 2 and became["3"] == [became["2"][-1] + 1]
    assert run["slides"] == list(range(1, became["3"][0] + 1)) and len(run["results"]) == len(run["slides"])
    new = pipeline.load_deck(run["deck_id"])
    texts = " ".join(t for s in new.slides for t in s.source_texts(False))
    assert all(line in texts for line in ATOM)                                    # every line is on a slide


def test_a_deck_of_slides_is_not_touched():
    assert split.split(DECK, [1, 3], 120, lambda *a: reply([]))[0] is None


def test_a_powerpoint_slide_is_never_split():
    pptx = DECK.model_copy(update={"kind": "pptx"})
    assert not split.is_dense(pptx, 2, 120) and split.estimate(pptx, 2, 120) == 1
    # About 75 words a slide since row 479: the dense page is about 3 slides, not 2.
    assert split.estimate(DECK, 2, 120) == 3 and split.estimate(DECK, 1, 120) == 1


def test_the_explanation_of_a_split_slide_sees_only_that_slide():
    from pipeline import explain

    run = {"split": {"became": {"1": [1], "2": [2, 3, 4]}}}
    assert explain.part_of_page(run, 3) and not explain.part_of_page(run, 1) and not explain.part_of_page({}, 3)


def test_slides_mode_never_splits():
    assert pipeline.split_on(creative_knobs(creative=False)) is False             # the default: one slide a page
    assert pipeline.split_on(creative_knobs(creative=False, split_dense_words=150)) is True


def test_a_slide_that_does_not_fit_is_cut_in_two_until_it_fits():
    lines = split.page_lines(DECK, 2)
    whole = [{"title": "Old 2", "lines": [l["id"] for l in lines], "figures": [], "picture": ""}]
    measured = []

    def fits(title, texts, figures):          # the browser says: at most 5 lines fit
        measured.append(len(texts))
        return len(texts) <= 5
    rows, cuts = split.fit(whole, lines, fits, 10**6)
    assert all(len(r["lines"]) <= 5 for r in rows) and cuts >= 3
    assert [i for r in rows for i in r["lines"]] == [l["id"] for l in lines]       # order kept, nothing lost
    assert rows[1]["title"] == "Old 2 (cont.)" and rows[0]["title"] == "Old 2"


def test_a_page_under_the_limit_is_still_cut_when_it_does_not_fit(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    deck = Deck(id="0e0e0e0e0e0e", name="Atoms", kind="pdf", slides=[old_slide(1, ["Atoms are tiny"]),
                                                                    old_slide(2, ATOM[:12])])
    new, record = split.split(deck, [1, 2], 10**6, lambda *a: reply([]), lambda t, texts, f: len(texts) <= 8)
    assert record["pages"][0]["status"] == "did not fit: cut by code" and len(record["became"]["2"]) == 2
    assert record["became"]["1"] == [1] and record["input_tokens"] == 0          # no model call for it


def test_a_pdf_saved_from_powerpoint_keeps_one_slide_a_page(tmp_path, monkeypatch):
    from PIL import Image

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    folder = tmp_path / "0f0f0f0f0f0f"
    folder.mkdir()
    Image.new("RGB", (1600, 900), "white").save(folder / "wide.png")        # a 16:9 slide saved as PDF
    Image.new("RGB", (1131, 1600), "white").save(folder / "tall.png")       # an A4 book page
    deck = Deck(id="0f0f0f0f0f0f", name="Mixed", kind="pdf", slides=[
        old_slide(1, ATOM).model_copy(update={"image": "wide.png"}),
        old_slide(2, ATOM).model_copy(update={"image": "tall.png"})])
    assert split.slide_shaped(deck, 1) and not split.slide_shaped(deck, 2)
    assert not split.is_dense(deck, 1, 150) and split.is_dense(deck, 2, 150)
    assert split.estimate(deck, 1, 150) == 1 and split.estimate(deck, 2, 150) >= 2
    new, record = split.split(deck, [1, 2], 150, lambda *a: reply([]), lambda t, texts, f: len(texts) <= 4)
    assert record["became"]["1"] == [1] and len(record["became"]["2"]) > 1   # the slide is never cut, the page is
