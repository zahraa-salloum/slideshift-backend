"""Phase 3 of VIDEO_QUALITY_PLAN: video claims use the slide review's vocabulary and summary, with provenance."""
from pipeline import academic_verify, scene_model as sm, verification_contract as vc


def _model(*claims, withheld=()):
    scene = sm.Scene(scene_id="r1.c1.s1", number=1, document_id="d1", section=1, claims=list(claims))
    return sm.ChapterModel(run_id="r1", document_id="d1", chapter=1, scenes=[scene], withheld_claims=list(withheld))


SUPPORTED = sm._claim("c1", {"statement": "Z = 0.48", "sources": ["p2e1"]}, "pass")
CORRECTED = sm._claim("c2", {"statement": "w = 0.3 - 0.01 * 0.049241 = 0.299508", "kind": "calculation", "sources": ["p5e1"],
                             "calculation": {"expression": "0.3 - 0.01 * 0.049241", "result": "0.299508"},
                             "correction": {"printed": "0.30049", "correct": "0.299508"}}, "pass")
WITHHELD = sm.ClaimRecord(id="c3", statement="", source_fidelity="withheld", references=[{"reason": "Not in the source."}])


def test_items_use_the_shared_vocabulary_and_carry_provenance():
    record = vc.chapter_record(_model(SUPPORTED, CORRECTED, withheld=[WITHHELD]))
    items = {i["provenance"]["claim"]: i for i in record["items"]}
    assert all(i["verification_status"] in vc.VERIFICATION and i["approval_status"] in vc.APPROVAL for i in items.values())
    assert items["c1"]["verification_status"] == "source_supported" and items["c1"]["source_page"] == 2
    fix = items["c2"]
    assert (fix["verification_status"], fix["severity"], fix["approval_status"]) == ("potential_error", "critical", "pending")
    assert (fix["original_source"], fix["proposed_correction"], fix["item_type"]) == ("0.30049", "0.299508", "equation")
    assert fix["provenance"]["scene"] == "r1.c1.s1" and fix["provenance"]["source_entries"] == ["p5e1"]
    assert items["c3"]["verification_status"] == "unverified" and items["c3"]["reason"] == "Not in the source."
    assert record["summary"] == academic_verify.compute_summary(record["items"])


def test_a_video_is_never_labelled_verified_with_a_critical_issue_open():
    assert vc.verified_label(vc.chapter_record(_model(SUPPORTED))) == "verified"
    assert vc.verified_label(vc.chapter_record(_model())) == "unverified"        # nothing checked
    assert vc.verified_label(vc.chapter_record(_model(SUPPORTED, CORRECTED))) == "review"
    assert vc.verified_label(vc.chapter_record(_model(SUPPORTED, withheld=[WITHHELD]))) == "review"
    approved = CORRECTED.model_copy(update={"user_approval": "approved"})
    assert vc.verified_label(vc.chapter_record(_model(SUPPORTED, approved))) == "verified"
