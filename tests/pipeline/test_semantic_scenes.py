import math

from pipeline import semantic_scenes


RC = {
    "p1e1": {"text": "A resistor and a capacitor are connected in series to a DC source."},
    "p1e2": {"text": "The capacitor is initially uncharged: V_C(0) = 0. Closing the switch lets current flow."},
    "p2e1": {"text": "V_C(t) = V_s (1 - exp(-t / (R C))). The time constant is tau = R C."},
}


def review(entries):
    return {"approved": {key: {"section": 1, "sources": [key]} for key in entries}}


def beat(text, entries):
    return {"section": 1, "say": text, "scene": {"claim_ids": list(entries)}}


def media(text):
    return {"voice": 12, "words": [(word, index * .4, index * .4 + .35)
                                    for index, word in enumerate(text.split())]}


def test_series_circuit_uses_source_equation_and_spoken_switch_cue():
    system = semantic_scenes.source_system(RC, review(RC))
    text = "The capacitor is initially uncharged. Closing the switch lets current flow."
    scene = semantic_scenes.plan(system, beat(text, RC), media(text), review(RC))
    assert scene["version"] == 1
    assert scene["system"] == "series_charge"
    assert scene["step"] == "switch"
    assert scene["at"] == 5 * .4
    assert scene["timing"] == "word timings"
    assert math.isclose(scene["reference"]["voltage"], 1 - math.exp(-1))
    assert math.isclose(scene["reference"]["current"], math.exp(-1))
    assert set(scene["source_refs"]) == set(RC)
    end = semantic_scenes.plan(system, beat("The voltage approaches V_s.", RC),
                               media("The voltage approaches V s"), review(RC), scene)
    assert end["step"] == "approach" and end["at"] == .8
    assert end["from"] == scene["until"]

    assert not semantic_scenes.source_system(
        {**RC, "p1e1": {"text": "A resistor and capacitor are connected in parallel to a DC source."}},
        review(RC),
    )
    assert not semantic_scenes.source_system(RC, review({"p1e1": RC["p1e1"]}))
    qualitative = review({ref: value for ref, value in RC.items() if ref != "p2e1"})
    circuit = semantic_scenes.source_system(RC, qualitative)
    switch = semantic_scenes.plan(circuit, beat(text, RC), media(text), qualitative)
    assert switch["step"] == "switch" and switch["equation"] == "" and switch["samples"] == []
    assert not semantic_scenes.plan(circuit, beat("At one time constant", RC), media(text), qualitative)
    estimated = {**media(text), "estimated_timing": True}
    assert semantic_scenes.plan(system, beat(text, RC), estimated, review(RC))["at"] is None


def test_fifo_checks_capacity_and_emits_ordered_state_changes():
    entries = {
        "p1e1": {"text": "A producer puts a message at the tail of the queue. The consumer removes a message at the head."},
        "p1e2": {"text": "First in, first out means the message that has waited longest leaves first."},
        "p2e1": {"text": "A queue with three slots can store at most three messages."},
        "p2e2": {"text": "When the queue is full, a producer must wait. When the queue is empty, a consumer must wait."},
    }
    system = semantic_scenes.source_system(entries, review(entries))
    assert system["capacity"] == 3
    text = "The producer puts a message at the tail then the consumer removes it at the head."
    scene = semantic_scenes.plan(system, beat(text, entries), media(text), review(entries))
    assert scene["initial"] == ["A"]
    first, second = scene["events"]
    assert (first["action"], first["message"], first["after"]) == ("enqueue", "B", ["A", "B"])
    assert (second["action"], second["message"], second["after"]) == ("dequeue", "A", ["B"])
    assert first["at"] < second["at"]
    assert semantic_scenes.queue_event(["A", "B", "C"], "enqueue", 3) == ("D", ["A", "B", "C"], False)
    assert semantic_scenes.queue_event([], "dequeue", 3) == ("", [], False)


def test_full_queue_resumes_in_order_and_compares_the_empty_case():
    entries = {
        "p1e1": {"text": "A producer puts a message at the tail. A consumer removes a message at the head."},
        "p1e2": {"text": "First in, first out means the oldest message leaves first."},
        "p2e1": {"text": "A queue with three slots can store at most three messages."},
        "p2e2": {"text": "When the queue is full, a producer must wait until the consumer removes a message."},
        "p2e3": {"text": "When the queue is empty, a consumer must wait for a new message."},
    }
    text = ("When the queue is full the producer waits until the consumer removes a message. "
            "The producer can then resume. When empty the consumer waits.")
    scene = semantic_scenes.plan(semantic_scenes.source_system(entries, review(entries)),
                                 beat(text, entries), {**media(text), "voice": 23}, review(entries))
    assert [(e["action"], e["accepted"], e["after"]) for e in scene["events"]] == [
        ("enqueue", False, ["A", "B", "C"]), ("dequeue", True, ["B", "C"]),
        ("enqueue", True, ["B", "C", "D"]), ("example", True, []), ("dequeue", False, []),
    ]
    assert scene["events"][2]["message"] == scene["events"][0]["message"]


def test_browser_changes_only_the_switch_and_head_on_their_cues():
    import pytest

    from pipeline import video, video_render
    from pipeline.checks import LayoutChecker
    from pipeline.checks.animation import PROBE_JS
    from pipeline.schemas import Theme

    circuit = semantic_scenes.source_system(RC, review(RC))
    switch = "Closing the switch lets current flow."
    first = semantic_scenes.plan(circuit, beat(switch, RC), {**media(switch), "words": [("Closing", 2, 2.3), ("the switch", 2.3, 2.5)]}, review(RC))
    second = semantic_scenes.plan(circuit, beat("At one time constant", RC),
                                  {**media("At one time constant"), "words": [("At one time constant", 5, 6)]}, review(RC))
    queue = {"version": 1, "system": "bounded_fifo", "capacity": 3, "initial": ["A", "B"],
             "events": [{"action": "dequeue", "message": "A", "at": 4,
                         "accepted": True, "before": ["A", "B"], "after": ["B"]}]}
    clip = {"audio": b"", "extension": "mp3", "voice": 12, "marks": {}, "cues": []}
    theme = Theme()
    titles = ["Circuit setup", "Time constant", "FIFO ordering"]
    codes = {n: semantic_scenes.render(title, plan) for n, (title, plan) in
             enumerate(zip(titles, (first, second, queue)), 1)}
    html = video_render.page("Mechanisms", theme, [clip] * 3, {}, codes, {}, [], capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        probe = browser.probe_page(html, PROBE_JS, [3])
        states = browser.probe_page(html, """() => [[0, 1.9], [0, 2.8], [1, 5.5], [2, 3.9], [2, 5]].map(([i, t]) => {
            seek(i, false);
            evalTo(t);
            return Object.assign({}, document.querySelector('#scene [data-switch], #scene [data-queue]').dataset);
        })""", None)
    assert states[0]["switch"] == "open" and float(states[0]["voltage"]) == 0
    assert states[1]["switch"] == "closed" and float(states[1]["voltage"]) > 0
    assert math.isclose(float(states[2]["voltage"]), 1 - math.exp(-1))
    assert states[2]["reference"] == "true"
    assert [s["queue"] for s in states[3:]] == ["A,B", "B"]
    stage = video.stage_check(probe, 3, titles + [entry["text"] for entry in RC.values()], .8, theme, "")
    assert stage["status"] == "pass", stage["findings"]
