"""Phase 4 of VIDEO_QUALITY_PLAN: facts are looked up in published papers; only quotes found in an abstract count."""
import json

from pipeline import claim_evidence as ce, scene_model as sm, verification_contract as vc

ABSTRACT = ("We study convolutional networks. Max pooling reduces the spatial size of the representation and "
            "makes features robust to small translations. Results are reported on ImageNet.")


class Result:
    input_tokens = output_tokens = 10
    latency = 0.1

    def __init__(self, text):
        self.text = text
        self.model, self.prompt_version, self.request_id, self.retries, self.truncated = "m", "p", "r", 0, False


def _get(abstract=ABSTRACT):
    def get(url, params):
        assert "Book" not in json.dumps(params) and len(params.get("search", params.get("query", "")).split()) <= 10
        if "openalex" in url:
            words = {}
            for i, w in enumerate(abstract.split()):
                words.setdefault(w, []).append(i)          # OpenAlex: word -> every position it is at
            return {"results": [{"title": "Pooling in CNNs", "doi": "https://doi.org/10.1/x", "publication_year": 2014,
                                 "abstract_inverted_index": words or None}]}
        raise ConnectionError("down")
    return get


def _content():
    return {"approved": {
        "c1": {"statement": "Max pooling reduces the spatial size of the representation.", "kind": "fact", "sources": ["p2e1"]},
        "c2": {"statement": "Z = 0.3 * 0.5 + 0.33 = 0.48", "kind": "calculation", "sources": ["p3e1"]}}, "findings": []}


def _ask(verdict, quote):
    def ask(system, user, knobs):
        assert knobs["mode"] == "video_evidence" and "Z = 0.3" not in user     # calculations are not sent
        return Result(json.dumps({"claims": [{"id": "c1", "papers": [{"n": 1, "verdict": verdict, "quote": quote}]}]}))
    return ask


def test_the_query_is_short_and_carries_nothing_but_the_claims_words():
    q = ce.query_for("See https://x.edu and mail a@b.edu: [[a]]Max pooling (2x2) reduces the spatial size by 75%.")
    assert q == "See mail Max pooling 2x2 reduces spatial size"
    assert "http" not in q and "@" not in q and "75" not in q


def test_a_supporting_abstract_with_a_real_quote_passes_and_reaches_the_review_record():
    content = _content()
    summary = ce.attach(content, _ask("supports", "Max pooling reduces the spatial size of the representation"), _get())
    ev = content["approved"]["c1"]["evidence"]
    assert summary["pass"] == 1 and ev["status"] == "pass" and ev["references"][0]["doi"] == "10.1/x"
    assert "evidence" not in content["approved"]["c2"]
    claim = sm._claim("c1", content["approved"]["c1"], "pass")
    item = vc.claim_item(claim)
    assert claim.external_evidence == "pass" and item["verification_status"] == "externally_supported"
    content["approved"]["c3"] = {"statement": "The output is a = sigmoid(Z) for the hidden unit.", "kind": "relationship"}
    ce.attach(content, _ask("supports", "x"), _get())
    assert "evidence" not in content["approved"]["c3"]                     # formulas are checked by code


def test_an_invented_quote_does_not_count():
    content = _content()
    ce.attach(content, _ask("supports", "Max pooling always doubles the accuracy of every network"), _get())
    ev = content["approved"]["c1"]["evidence"]
    assert ev["status"] == "warn" and ev["references"][0]["stance"] == "related" and ev["references"][0]["rejected_quote"]


def test_a_contradiction_goes_to_the_lecturer_and_is_not_deleted():
    content = _content()
    ce.attach(content, _ask("contradicts", "Max pooling reduces the spatial size of the representation"), _get())
    assert "c1" in content["approved"] and content["approved"]["c1"]["evidence"]["status"] == "fail"
    assert content["findings"][-1]["kind"] == "evidence"
    item = vc.claim_item(sm._claim("c1", content["approved"]["c1"], "pass"))
    assert (item["verification_status"], item["severity"]) == ("potential_error", "critical")


def test_a_paper_without_an_abstract_never_supports_and_no_network_is_unchecked(tmp_path, monkeypatch):
    content = _content()
    ce.attach(content, _ask("supports", "Max pooling reduces the spatial size"), _get(abstract=""))
    assert content["approved"]["c1"]["evidence"]["status"] == "unchecked"
    monkeypatch.setattr(ce, "CACHE_PATH", tmp_path / "empty.sqlite")     # the search above was cached
    content = _content()
    ce.attach(content, _ask("supports", "x"))          # the autouse fixture refuses every search
    ev = content["approved"]["c1"]["evidence"]
    assert ev["status"] == "unchecked" and ev["failed_indexes"] == [name for name, _ in ce.INDEXES]


def test_papers_about_something_else_are_not_judged():
    """The first real run judged 2026 clinical papers for a dropout claim."""
    clinical = {"source": "Europe PMC", "title": "Surface EMG classification for hand prostheses",
                "abstract": "We classify muscle signals with a small network.", "year": 2026, "doi": "", "url": ""}
    assert ce.overlap(clinical, ce.query_for("Dropout sets unit activations to zero during training.")) < ce.MIN_OVERLAP


def test_arxiv_replies_are_read():
    feed = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/1207.0580</id>'
            '<published>2012-07-03</published><title>Improving neural networks by preventing co-adaptation</title>'
            '<summary>Randomly omitting half of the feature detectors on each training case reduces overfitting.</summary>'
            '</entry></feed>')
    papers = ce._arxiv("dropout overfitting training", lambda url, params: {"_text": feed})
    assert papers[0]["year"] == 2012 and "overfitting" in papers[0]["abstract"]


def test_course_codes_and_people_never_leave_and_claims_about_the_document_are_not_searched():
    """Row R110: the first real run sent 'course EECE693 ... taught Dr Mariette Awad' to OpenAlex."""
    q = ce.query_for("The course EECE693 covering CNN Architectures is taught by Dr. Mariette Awad.")
    assert "EECE693" not in q and "Mariette" not in q and "Awad" not in q
    for statement in ("The course EECE693 is taught by Dr. Mariette Awad.", "The lecture materials are credited to X.",
                      "Consider the given feedforward network.", "The comparison figure illustrates the layers.",
                      "The problem asks for new values of Θ22 and Θ21 at the same epoch."):
        assert not ce.searchable(statement), statement
    assert ce.searchable("Pooling layers have no learnable parameters.")
    assert ce.searchable("The vanishing gradient problem makes early layers learn slowly.")


def test_a_quote_that_only_names_the_topic_is_not_support():
    claim = "Batch normalization is another normalization technique used for convolutional networks."
    assert not ce.about_the_claim("As one of the energy-efficient alternatives of conventional neural networks (CNNs), "
                                  "spiking neural networks (SNNs) have gained more attention.", claim)
    assert ce.about_the_claim("Batch Normalization allows us to use much higher learning rates and be less careful "
                              "about initialization.", "Batch normalization makes deep networks easier to train and "
                              "allows higher learning rates.")


def test_a_second_lecturer_with_the_same_fact_costs_no_search_and_no_model_call():
    """One server cache for every user: the same claim is searched and judged once."""
    searches, calls = [], []
    get = _get()

    def counting_get(url, params):
        searches.append(url)
        return get(url, params)
    good = _ask("supports", "Max pooling reduces the spatial size of the representation")

    def counting_ask(system, user, knobs):
        calls.append(1)
        return good(system, user, knobs)
    first = _content()
    ce.attach(first, counting_ask, counting_get)
    used = (len(searches), len(calls))
    second = _content()
    summary = ce.attach(second, counting_ask, counting_get)
    assert used[1] == 1 and (len(searches), len(calls)) == used
    assert second["approved"]["c1"]["evidence"]["status"] == "pass" and summary["verdicts_from_cache"] == 1


def test_a_failed_search_is_not_cached():
    content = _content()
    ce.attach(content, _ask("supports", "x"))              # every index refuses
    assert content["approved"]["c1"]["evidence"]["status"] == "unchecked"
    later = _content()
    ce.attach(later, _ask("supports", "Max pooling reduces the spatial size of the representation"), _get())
    assert later["approved"]["c1"]["evidence"]["status"] == "pass"     # searched again, not a cached failure
