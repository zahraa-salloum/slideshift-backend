"""End-to-end backend tests for Academic Verification & Scientific Equation Intelligence.

Tests:
1. `source_only` mode strictly performs 0 external evidence queries (`skipped_source_only`).
2. `smart_academic` mode detects deliberate scientific, constant, outdated, and mathematical
   errors (water boiling point, Pluto planet status, malformed Nernst ln ratio, wrong gravity,
   arithmetic contradiction) and computes accurate dynamic summary counts.
3. Persistence (`save_verification` / `load_verification`), Revision History, and
   `AcademicReviewService` actions (`accept`, `reject`, `keep_original`, `edit`, `restore`,
   `undo`, `redo`) update `run.json`, re-render ONLY the affected slide HTML, and enforce
   cross-user ownership isolation.
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from pipeline.academic_verify import (
    compute_summary,
    load_verification,
    run_academic_verification,
    save_verification,
)
from pipeline.generation_config import ProposedPlan, resolve_config


def _dummy_plan() -> ProposedPlan:
    return ProposedPlan(
        detected_subject="physics",
        subject_label="Physics & Biophysics",
        document_archetype="lecture",
        recommended_mode="academic_lecture",
        recommended_mode_label="Academic Lecture",
        suggested_audience="undergraduate",
        suggested_detail="balanced",
        estimated_slide_count=2,
        proposed_teaching_sequence=["Thermal Properties", "Nernst Equilibrium"],
        visualization_opportunities=[],
        recommended_visual_types=[],
    )


def _sample_deck() -> SimpleNamespace:
    s1 = SimpleNamespace(
        number=1,
        source_texts=lambda _flag=False: [
            "Thermal Properties & Planetary Facts",
            "At 1 atm, water boils at 85 °C under standard conditions.",
            "Pluto is the ninth planet in our solar system.",
        ],
    )
    s2 = SimpleNamespace(
        number=2,
        source_texts=lambda _flag=False: [
            "Nernst Equilibrium & Gravity",
            "Sodium equilibrium: E_Na = 26 ln([Na^+]_o) / [Na^+]_i mV",
            "Standard gravitational acceleration is g = 15.2 m/s^2.",
            "Simple check: 2 + 2 = 5",
        ],
    )
    return SimpleNamespace(slides=[s1, s2])


def _sample_results() -> list[dict]:
    return [
        {
            "slide": 1,
            "spec": {
                "title": "Thermal Properties & Planetary Facts",
                "layout": "bullet_list",
                "items": [
                    {"text": "At 1 atm, water boils at 85 °C under standard conditions."},
                    {"text": "Pluto is the ninth planet in our solar system."},
                ],
            },
        },
        {
            "slide": 2,
            "spec": {
                "title": "Nernst Equilibrium & Gravity",
                "layout": "bullet_list",
                "items": [
                    {"text": "Sodium equilibrium: E_Na = 26 ln([Na^+]_o) / [Na^+]_i mV"},
                    {"text": "Standard gravitational acceleration is g = 15.2 m/s^2."},
                    {"text": "Simple check: 2 + 2 = 5"},
                ],
            },
        },
    ]


def test_source_only_mode_blocks_external_search():
    """source_only must force external_evidence_retrieval=False and never call OpenAlex/Crossref."""
    resolved = resolve_config(
        {
            "academic": {
                "verification_level": "source_only",
                "external_evidence_retrieval": True,  # user tried to turn on, must be overridden
                "research_enrichment": True,
            }
        },
        _dummy_plan(),
    )
    eff_acad = resolved.effective_config.academic
    assert eff_acad.verification_level == "source_only"
    assert eff_acad.external_evidence_retrieval is False
    assert eff_acad.research_enrichment is False

    with patch("pipeline.academic_verify.retrieve_external_evidence") as mock_ext:
        report = run_academic_verification(
            _sample_deck(),
            _sample_results(),
            eff_acad.model_dump(),
        )
        mock_ext.assert_not_called()

    assert report["config"]["verification_level"] == "source_only"
    assert report["evidence_retrieval_status"] == "skipped_source_only"
    assert report["external_queries_executed"] == 0
    # Source only brings no built-in knowledge: the boiling point and Pluto rules are outside checks.
    assert not any(item["verification_status"] == "outdated" for item in report["items"])
    assert report["summary"]["equations_evaluated"] >= 2


def test_smart_academic_detects_scientific_and_equation_errors():
    """smart_academic flags wrong water boiling point, outdated Pluto, broken ln ratio, wrong g, and 2+2=5."""
    resolved = resolve_config(
        {"academic": {"verification_level": "smart_academic"}},
        _dummy_plan(),
    )
    fake_refs = [
        {
            "title": "Thermodynamics and Biopotential Reference",
            "authors": "A. Researcher",
            "year": 2023,
            "venue": "Journal of Applied Physics",
            "url": "https://doi.org/10.1000/test-ref",
            "doi": "10.1000/test-ref",
            "source": "openalex",
            "reliability": "peer_reviewed",
            "snippet": "Verified textbook reference.",
        }
    ]
    with patch("pipeline.academic_verify.retrieve_external_evidence", return_value=(fake_refs, "ok")):
        report = run_academic_verification(
            _sample_deck(),
            _sample_results(),
            resolved.effective_config.academic.model_dump(),
        )

    assert report["config"]["verification_level"] == "smart_academic"
    assert report["evidence_retrieval_status"] == "completed"
    assert report["external_queries_executed"] >= 1
    items = report["items"]
    assert len(items) >= 4

    item_types = {it["item_type"] for it in items}
    assert "claim" in item_types
    assert "equation" in item_types
    assert "outdated" in item_types
    assert "constant_unit" in item_types

    # Check dynamic summary consistency
    summary = report["summary"]
    assert summary == compute_summary(items)
    assert summary["potential_scientific_errors"] >= 1
    assert summary["outdated_information"] >= 1
    assert summary["pending_user_decisions"] >= 4
    assert summary["accepted_corrections"] == 0
    assert summary["rejected_corrections"] == 0

    # Check Nernst ln ratio proposal specifically fixes parenthesis placement
    eq_items = [it for it in items if it["item_type"] == "equation"]
    assert any("ln([Na^+]_o / [Na^+]_i)" in (it.get("proposed_correction") or "") for it in eq_items)

    # Check at least one flagged item carries the external reference from mocked OpenAlex
    assert any(it["references"] and it["references"][0]["doi"] == "10.1000/test-ref" for it in items)


async def test_review_service_lifecycle_and_ownership_isolation(tmp_path: Path):
    """Test accept -> slide rerender -> edit -> reject -> restore -> undo -> redo & ownership check."""
    from app.core.errors import NotFoundError
    from app.services.academic_review_service import AcademicDecisionIn, AcademicReviewService

    # Create mock project folder with run.json & academic_verification.json
    run_id = "test_run_acad_001"
    run_dir = tmp_path / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    results = _sample_results()
    results[0]["spec"]["figures"] = ["uploaded_figure", "derived_concept_map"]
    run_data = {
        "edu_visuals": {"visuals": [{"slide": 1, "figure": "derived_concept_map"}]},
        "id": run_id,
        "title": "Biophysics Test",
        "deck_id": "test_deck_001",
        "theme": {"accent": "#2563eb", "font": "Inter"},
        "results": results,
    }
    (run_dir / "run.json").write_text(json.dumps(run_data), encoding="utf-8")
    (run_dir / "s1_r1.html").write_text("<html><body>Slide 1 old</body></html>", encoding="utf-8")
    (run_dir / "s2_r1.html").write_text("<html><body>Slide 2 old</body></html>", encoding="utf-8")

    resolved = resolve_config(
        {"academic": {"verification_level": "smart_academic"}},
        _dummy_plan(),
    )
    with patch("pipeline.academic_verify.retrieve_external_evidence", return_value=([], "unavailable")):
        report = run_academic_verification(
            _sample_deck(),
            results,
            resolved.effective_config.academic.model_dump(),
        )
    save_verification(run_dir, report)

    # Verify reload from disk
    loaded = load_verification(run_dir)
    assert loaded is not None
    assert len(loaded["items"]) == len(report["items"])

    # Fake DB + Users
    owner_id = uuid.uuid4()
    other_id = uuid.uuid4()
    project_id = uuid.uuid4()
    owner_user = SimpleNamespace(id=owner_id, email="owner@example.com")
    other_user = SimpleNamespace(id=other_id, email="other@example.com")
    fake_project = SimpleNamespace(
        id=project_id,
        owner_id=owner_id,
        title="Biophysics Test",
    )
    fake_run = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=project_id,
        pipeline_run_id=run_id,
    )

    class FakeDb:
        async def scalar(self, stmt):
            sql = str(stmt)
            params = stmt.compile().params
            vals = set(params.values())
            if "FROM projects" in sql:
                if project_id in vals and owner_id in vals:
                    return fake_project
                return None
            if "FROM runs" in sql:
                if project_id in vals:
                    return fake_run
                return None
            return None

    db = FakeDb()

    with patch("app.services.academic_review_service.pipe_config.RUNS_DIR", tmp_path):
        # 1. Cross-user access must raise NotFoundError
        other_svc = AcademicReviewService(db, other_user)
        with pytest.raises(NotFoundError):
            await other_svc.get_review(project_id)

        # 2. Owner can fetch review
        svc = AcademicReviewService(db, owner_user)
        rev = await svc.get_review(project_id)
        assert rev["summary"]["pending_user_decisions"] >= 4
        first_item = next(it for it in rev["items"] if it["proposed_correction"])
        second_item = next(it for it in rev["items"] if it["id"] != first_item["id"] and it["approval_status"] == "pending")

        # 3. Accept correction on first item -> updates run.json & rerenders only affected slide
        with patch("app.services.academic_review_service._rerender_single_slide") as mock_rerender:
            after_accept = await svc.decide(project_id, first_item["id"], AcademicDecisionIn(action="accept"))
            mock_rerender.assert_called_once()
            assert after_accept["summary"]["accepted_corrections"] == 1
            assert len(after_accept["revisions"]) >= 1
            assert after_accept["can_undo"] is True

            # Verify persisted on disk
            persisted_run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
            slide_entry = next(r for r in persisted_run["results"] if int(r["slide"]) == int(first_item["slide"]))
            persisted_texts = [it["text"] for it in slide_entry["spec"]["items"]]
            assert any(first_item["proposed_correction"] in t for t in persisted_texts)
            assert slide_entry["spec"]["figures"] == ["uploaded_figure"]

            # 4. Reject second item
            after_reject = await svc.decide(project_id, second_item["id"], AcademicDecisionIn(action="reject"))
            assert after_reject["summary"]["rejected_corrections"] == 1

            # 5. Edit first item manually
            after_edit = await svc.decide(
                project_id,
                first_item["id"],
                AcademicDecisionIn(action="edit", edited_text="Custom verified scientific statement."),
            )
            edited_item = next(it for it in after_edit["items"] if it["id"] == first_item["id"])
            assert edited_item["approval_status"] == "edited"
            assert edited_item["current_generated"] == "Custom verified scientific statement."

            # 6. Restore first item to original
            after_restore = await svc.decide(project_id, first_item["id"], AcademicDecisionIn(action="restore"))
            restored_item = next(it for it in after_restore["items"] if it["id"] == first_item["id"])
            assert restored_item["approval_status"] == "pending"
            assert restored_item["current_generated"] == first_item["original_source"]

            # 7. Undo & Redo
            after_undo = await svc.decide(project_id, first_item["id"], AcademicDecisionIn(action="undo"))
            assert after_undo["can_redo"] is True
            after_redo = await svc.decide(project_id, first_item["id"], AcademicDecisionIn(action="redo"))
            assert after_redo["can_undo"] is True

        # 8. Downloadable Academic Verification Report (.md)
        md_bytes, filename = await svc.build_verification_report_md(project_id)
        md = md_bytes.decode("utf-8")
        assert filename.endswith(".md")
        assert "# Academic & Scientific Verification Report" in md
        assert str(project_id) in md


@pytest.mark.asyncio
@pytest.mark.parametrize("settings", [
    {"verification_level": "source_only", "external_evidence_retrieval": True},
    {"verification_level": "smart_academic", "external_evidence_retrieval": False},
    {},
])
async def test_manual_reverification_respects_the_recorded_external_search_setting(tmp_path, settings):
    from app.core.errors import AppError
    from app.services.academic_review_service import AcademicReviewService

    service = AcademicReviewService(None, None)
    project_id = uuid.uuid4()
    run = {"id": "qa_run", "deck_id": "qa_deck", "results": _sample_results()}
    if settings:
        save_verification(tmp_path, {"config": settings, "items": [{"id": "claim", "original_source": "claim"}]})
    with (
        patch.object(service, "_load_owned_run", return_value=(None, None, tmp_path, run)),
        patch("pipeline.academic_verify.retrieve_external_evidence") as search,
    ):
        review = await service.get_review(project_id)
        item = review["items"][0]
        with pytest.raises(AppError) as error:
            await service.reverify_item(project_id, item["id"])
        assert error.value.code == "external_evidence_disabled"
        assert review["external_queries_executed"] == 0
        search.assert_not_called()


def test_pdf_slide_source_evidence_records_multiple_claims_without_search():
    source_statements = [
        "The original worksheet includes two separate experiments.",
        "The second experiment resets the initial measurement.",
    ]
    source = SimpleNamespace(slides=[SimpleNamespace(
        number=4, source_texts=lambda _: [*source_statements, "The solution contains 10 mM glucose."],
    )])
    generated = [*source_statements, "The solution contains 10 mm glucose."]
    results = [{"slide": 1, "spec": {"items": [{"text": line} for line in generated]}}]
    with patch("pipeline.academic_verify.retrieve_external_evidence") as search:
        report = run_academic_verification(
            _sample_deck(), results, {"verification_level": "source_only"},
            source_deck=source, page_to_slides={4: [1]}, collect_slide_sources=True,
        )
    search.assert_not_called()
    assert [item["source_evidence"] for item in report["items"]] == [
        {"page": 4, "quote": line} for line in source_statements
    ]


@pytest.mark.asyncio
async def test_manual_evidence_adds_a_lead_without_approving_the_claim(tmp_path):
    from app.services.academic_review_service import AcademicReviewService

    service = AcademicReviewService(None, None)
    run = {"id": "qa_run", "deck_id": "qa_deck"}
    item = {
        "id": "claim", "item_type": "claim", "current_generated": "Claim in the output.",
        "verification_status": "ai_explanation", "approval_status": "pending", "references": [],
        "requires_review": True,
    }
    save_verification(tmp_path, {
        "config": {"verification_level": "smart_academic", "external_evidence_retrieval": False,
                   "manual_evidence_retrieval": True},
        "items": [item],
    })
    with (
        patch.object(service, "_load_owned_run", return_value=(None, None, tmp_path, run)),
        patch("pipeline.academic_verify.retrieve_external_evidence", return_value=(
            [{"url": "https://example.org/article", "title": "Related result"}], "ok",
        )) as search,
    ):
        review = await service.reverify_item(uuid.uuid4(), "claim")

    search.assert_called_once_with("Claim in the output.", 3)
    assert review["external_queries_executed"] == 1
    assert review["items"][0]["references"][0]["stance"] == "related"
    assert review["items"][0]["approval_status"] == "pending"
    assert review["summary"]["pending_user_decisions"] == 1


@pytest.mark.asyncio
async def test_accepting_stale_proposal_leaves_the_slide_and_approval_record_intact(tmp_path):
    from app.core.errors import ConflictError
    from app.services.academic_review_service import AcademicDecisionIn, AcademicReviewService

    service = AcademicReviewService(None, None)
    run = {"results": [{"slide": 1, "spec": {"layout": "bullets", "items": [
        {"text": "Water boils at different temperatures depending on pressure."},
    ]}}]}
    item = {"id": "claim", "slide": 1, "approval_status": "pending",
            "current_generated": "Water boils at 85 ?C under standard pressure.",
            "proposed_correction": "Water boils at 100 ?C under standard pressure."}
    save_verification(tmp_path, {"items": [item]})
    with (
        patch.object(service, "_load_owned_run", return_value=(None, None, tmp_path, run)),
        patch("app.services.academic_review_service._rerender_single_slide") as rerender,
        pytest.raises(ConflictError) as error,
    ):
        await service.decide(uuid.uuid4(), "claim", AcademicDecisionIn(action="accept"))
    assert error.value.code == "academic_slide_changed"
    assert run["results"][0]["spec"]["items"][0]["text"] == "Water boils at different temperatures depending on pressure."
    assert load_verification(tmp_path)["items"][0]["approval_status"] == "pending"
    rerender.assert_not_called()


def test_search_metadata_or_shared_words_do_not_verify_generated_content():
    results = [{"slide": 1, "spec": {"title": "Review question", "items": [
        {"text": "Water freezes at 96 degrees under standard pressure."},
        {"text": "y = x^2 + 49"},
    ]}}]
    refs = [{"url": "https://example.com/reference", "title": "Water and physics"}]
    with patch("pipeline.academic_verify.retrieve_external_evidence", return_value=(refs, "ok")):
        report = run_academic_verification(_sample_deck(), results, {"verification_level": "deep_scientific"})
    assert {item["verification_status"] for item in report["items"]} == {"unverified", "ai_explanation"}
    assert all(item["references"] for item in report["items"])
    assert report["summary"]["externally_supported_claims"] == 0
    assert report["summary"]["scientifically_verified_equations"] == 0


def test_equation_parser_accepts_math_and_skips_non_math_syntax():
    from pipeline.math_semantics import verify_equation_equivalence

    assert verify_equation_equivalence("y = x^2", "y = x*x")["equivalent"]
    assert not verify_equation_equivalence("y = x", "y = x.real")["verifiable"]



def test_smart_academic_adds_reviewed_public_papers_without_external_queries():
    results = [{"slide": 1, "spec": {
        "title": "Self-attention",
        "items": [{"text": "Attention calculates a weighted sum of token value vectors."}],
    }}]
    with patch("pipeline.academic_verify.retrieve_external_evidence") as search:
        report = run_academic_verification(_sample_deck(), results, {
            "verification_level": "smart_academic", "external_evidence_retrieval": True,
        })
        search.assert_not_called()
    assert report["evidence_retrieval_status"] == "local_references"
    assert report["external_queries_executed"] == 0
    assert report["items"][0]["references"][0]["url"] == "https://arxiv.org/abs/1706.03762"
    assert report["summary"]["externally_supported_claims"] == 0


def test_academic_review_matches_rewritten_claims_to_the_uploaded_page(monkeypatch):
    from pipeline import claim_evidence

    monkeypatch.setattr(claim_evidence, "cache_get", lambda *_: None)
    monkeypatch.setattr(claim_evidence, "cache_put", lambda *_: None)
    quote = "The controller measures room temperature and adjusts the heat to maintain the target."
    source = SimpleNamespace(slides=[SimpleNamespace(number=3, source_texts=lambda _: [quote])])
    results = [
        {"slide": 5, "spec": {"title": "Feedback", "text": "The controller adjusts the heat based on room temperature to maintain the target."}},
        {"slide": 6, "spec": {"title": "Feedback at 50 C", "text": "The controller always maintains room temperature at exactly 50 degrees Celsius."}},
        {"slide": 7, "spec": {"title": "Other evidence", "text": "The controller measures room temperature without adjusting the heat."}},
    ]

    def ask(_system, prompt):
        assert quote in prompt
        return json.dumps({"issues": [], "source_support": [
            {"slide": 5, "quote": quote}, {"slide": 6, "quote": quote},
            {"slide": 7, "quote": "The controller measures temperature without adjusting the heat."},
        ]})

    report = run_academic_verification(source, results, {"external_evidence_retrieval": False},
                                       source_deck=source, page_to_slides={3: [5, 6, 7]}, ask=ask)
    by_slide = {item["slide"]: item for item in report["items"]}
    assert by_slide[5]["verification_status"] == "source_supported"
    assert by_slide[5]["source_evidence"] == {"page": 3, "quote": quote}
    assert by_slide[6]["verification_status"] == "ai_explanation"
    assert by_slide[7]["verification_status"] == "ai_explanation"
    assert all(item["approval_status"] == "not_needed" for item in by_slide.values())
    assert report["summary"]["pending_user_decisions"] == 0


def test_academic_review_excludes_course_metadata_and_verbal_equations(tmp_path):
    results = [{"slide": 1, "spec": {"layout": "bullets", "title": "Overview",
                "text": "Fall Course 2026, lecturer in electrical engineering at name@example.edu",
                "items": ["5.1 Illustrated introduction to adaptive systems",
                          "agent = LLM + perception, memory, planning, tools, actions, and a feedback loop."]}}]
    report = run_academic_verification(_sample_deck(), results, {"verification_level": "source_only"})
    assert report["summary"]["equations_evaluated"] == 0
    assert report["items"][0]["original_source"].startswith("agent = LLM")
    assert report["items"][0]["approval_status"] == "not_needed"
    legacy = {"items": [{"approval_status": "pending"}, {"approval_status": "pending", "proposed_correction": "A correction"}]}
    (tmp_path / "academic_verification.json").write_text(json.dumps(legacy), encoding="utf-8")
    assert [item["approval_status"] for item in load_verification(tmp_path)["items"]] == ["not_needed", "pending"]


@pytest.mark.parametrize(("verdict", "quoted_evidence_is_real", "expected"), [
    ("supports", True, "externally_supported"),
    ("supports", False, "ai_explanation"),
    ("contradicts", True, "potential_error"),
])
def test_smart_academic_checks_published_excerpts_when_enabled(monkeypatch, verdict, quoted_evidence_is_real, expected):
    from pipeline import claim_evidence

    source = "The controller measures the temperature and adjusts the heater output to match the target temperature."
    paper = {"abstract": source, "source": "index", "title": "Control experiment", "doi": "",
             "year": 2024, "url": "https://example.com/research"}
    monkeypatch.setattr(claim_evidence, "retrieve", lambda _: ([paper], []))
    monkeypatch.setattr(claim_evidence, "cache_get", lambda *_: None)
    monkeypatch.setattr(claim_evidence, "cache_put", lambda *_: None)
    claim = source if verdict == "supports" else source.replace("heater output", "pump output")
    slides = [{"slide": 1, "spec": {"title": "Temperature control", "items": [claim]}}]

    def ask(system, prompt):
        if system != claim_evidence.JUDGE:
            return '{"issues": [], "source_support": []}'
        candidate = json.loads(prompt)["claims"][0]
        return json.dumps({"claims": [{"id": candidate["id"], "papers": [{"n": 1, "verdict": verdict,
                            "quote": source if quoted_evidence_is_real else source.replace("heater", "valve")}]}]})

    report = run_academic_verification(_sample_deck(), slides, {"verification_level": "smart_academic"}, ask=ask)
    item = report["items"][0]
    assert report["external_queries_executed"] == 1
    assert item["verification_status"] == expected
    assert item["approval_status"] == "not_needed"


def test_known_primary_paper_retrieves_its_abstract_and_restricts_host(monkeypatch):
    import io
    from pipeline.academic_verify import _primary_arxiv_abstract

    calls = []

    def open_reference(request, **_):
        calls.append(request.full_url)
        return io.BytesIO(b'<blockquote class="abstract mathjax"><span>Abstract:</span> The paper reports its result here.</blockquote>')

    monkeypatch.setattr("pipeline.academic_verify.urllib.request.urlopen", open_reference)
    original = {"url": "https://arxiv.org/abs/1706.03762", "title": "Original paper", "year": 2017}
    paper = _primary_arxiv_abstract(original)
    assert paper["abstract"] == "The paper reports its result here."
    assert _primary_arxiv_abstract({**original, "url": "https://example.com/abs/1706.03762"}) is None
    assert calls == [original["url"]]


def test_review_keeps_function_arguments_and_excludes_prose_from_equations():
    from pipeline.academic_verify import _equations

    line = "p(x, y) = x^2 + y^2, q(x, y) = x*y, where x and y are lengths."
    assert list(_equations(line)) == ["p(x, y) = x^2 + y^2", "q(x, y) = x*y"]
    assert list(_equations("The result is N = 6 in the original paper.")) == ["N = 6"]
