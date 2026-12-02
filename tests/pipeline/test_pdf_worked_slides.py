from pipeline import split
from pipeline.schemas import Deck, Figure, SlideElement, SlideIR


def test_worked_pdf_page_keeps_the_problem_derivation_and_answer_in_order(tmp_path, monkeypatch):
    from pipeline import config

    monkeypatch.setattr(config, "DECKS_DIR", tmp_path)
    page = SlideIR(number=1, title="Motion", figures=[
        Figure(id="s1f1", file="step.png", width=700, height=140, vision_kind="equation", box=[30, 80, 180, 110]),
        Figure(id="s1f2", file="values.png", width=1000, height=120, vision_kind="equation", box=[30, 120, 300, 155]),
    ], elements=[
        SlideElement(id="topic", kind="text", text="Acceleration"),
        SlideElement(id="problem", kind="text", text="Find the acceleration after three seconds."),
        SlideElement(id="marker", kind="text", text="Solution"),
        SlideElement(id="rule", kind="text", text="The net force equals mass times acceleration."),
        SlideElement(id="answer", kind="text", text="a = 2 m/s²"),
    ])
    deck = Deck(id="abcdef000001", name="Exercises", kind="pdf", slides=[page])

    def unexpected(*args):
        raise AssertionError("The source has enough information to arrange this worked exercise.")

    prepared, record = split.split(deck, [1], 150, unexpected, worked_examples=True)
    assert prepared is not None
    stages = prepared.slides
    assert [slide.worked_stage for slide in stages] == ["problem", "derivation", "substitution", "result"]
    assert [figure.id for slide in stages for figure in slide.figures] == ["s1f1", "s1f2"]
    assert "Find the acceleration" in " ".join(stages[0].source_texts(False))
    assert all("a = 2" not in " ".join(slide.source_texts(False)) for slide in stages[:-1])
    assert "a = 2 m/s²" in stages[-1].source_texts(False)
    assert record["pages"][0]["calls"] == 0
    assert split.worked_spec(stages[-1], ["bullets", "callout"]).layout == "callout"

