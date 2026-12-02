"""One verification vocabulary for slides and video (VIDEO_QUALITY_PLAN phase 3).

The slide side (academic_verify, the Academic Review Center) records items with a verification_status and an
approval_status. The video side (video_plan, scene_model) records claims with four separate statuses. This module
maps a video chapter onto the slide item format, so both report verification the same way, the same summary counts
apply (academic_verify.compute_summary is reused, not copied), and every item carries where it came from.

    record = verification_contract.chapter_record(model)       # model: scene_model.ChapterModel
    verification_contract.verified_label(record)                 # "verified" only with nothing critical open

Nothing here calls a model or the network.
"""
from __future__ import annotations

from typing import Any

from . import academic_verify

# The shared vocabulary. Slide items already use these values; video claims are mapped onto them.
VERIFICATION = ("source_supported", "externally_supported", "potential_error", "outdated", "unclear", "unverified")
APPROVAL = ("pending", "accepted", "edited", "rejected", "kept_original", "not_needed")


def _verification(claim) -> tuple[str, str, str]:
    """(verification_status, severity, reason) for one video claim."""
    if claim.source_fidelity == "withheld":
        reason = (claim.references[0].get("reason") if claim.references else "") or "Withheld by the claim check."
        return "unverified", "warning", reason
    if claim.correction:
        c = claim.correction
        return ("potential_error", "critical",
                f"The source prints {c.get('printed', '?')}; recomputed by code it is {c.get('correct', '?')}.")
    if claim.math_check == "printed_only":
        return "unverified", "info", "The printed value is shown as printed; code could not recompute it."
    if claim.external_evidence == "fail":
        return "potential_error", "critical", "A published abstract contradicts this claim; the lecturer decides."
    if claim.external_evidence == "pass":
        return "externally_supported", "info", "Supported by retrieved references."
    if claim.source_fidelity == "pass":
        reason = "Recomputed by code and found in the source." if claim.math_check == "pass" else "Found in the source."
        return "source_supported", "info", reason
    return "unverified", "warning", "No check confirmed this claim."


def claim_item(claim, scene=None, model=None) -> dict[str, Any]:
    """One video claim as an academic review item, with its provenance."""
    status, severity, reason = _verification(claim)
    correction = claim.correction or {}
    approval = {"approved": "accepted", "rejected": "rejected", "pending": "pending"}.get(claim.user_approval, "not_needed")
    if status == "unverified" and severity == "warning":
        approval = "pending"
    return {
        "id": f"video.{scene.scene_id if scene else (model.run_id + '.c' + str(model.chapter) if model else '')}.{claim.id}",
        "origin": "video",
        "slide": (claim.source_pages or [None])[0],
        "source_page": (claim.source_pages or [None])[0],
        "item_type": "equation" if claim.calculation else "claim",
        "severity": severity,
        "verification_status": status,
        "approval_status": approval,
        "original_source": str(correction.get("printed") or claim.statement),
        "current_generated": claim.statement,
        "proposed_correction": str(correction.get("correct") or ""),
        "reason": reason,
        "math_verification": {"status": claim.math_check, "calculation": claim.calculation},
        "scientific_verification": {"status": claim.external_evidence},
        "references": [r for r in claim.references if r.get("url") or r.get("doi") or r.get("title")],
        "provenance": {
            "run": model.run_id if model else "",
            "chapter": model.chapter if model else None,
            "scene": scene.scene_id if scene else "",
            "claim": claim.id,
            "source_entries": list(claim.source_entries),
            "checks": {"source_fidelity": claim.source_fidelity, "math_check": claim.math_check,
                       "external_evidence": claim.external_evidence, "user_approval": claim.user_approval},
            "lifecycle": dict(scene.verification.lifecycle) if scene else {},
        },
    }


def chapter_record(model) -> dict[str, Any]:
    """A chapter's claims (taught and withheld) in the same record shape the slide review saves."""
    items = [claim_item(c, s, model) for s in model.scenes for c in s.claims]
    seen = {i["id"] for i in items}
    items += [i for c in model.withheld_claims if (i := claim_item(c, None, model))["id"] not in seen]
    return {"version": 1, "origin": "video", "run": model.run_id, "chapter": model.chapter,
            "summary": academic_verify.compute_summary(items), "items": items}


def verified_label(record: dict[str, Any]) -> str:
    """'verified', 'review' or 'unverified'. Never 'verified' while a critical issue waits for a decision or a
    claim is withheld or unchecked (the brief: do not label a video verified with critical issues unresolved)."""
    if not record.get("items"):
        return "unverified"                     # nothing was checked: an empty record is not a verified one
    s = record.get("summary") or academic_verify.compute_summary(record.get("items") or [])
    if s["unresolved_critical_issues"] or s["potential_scientific_errors"] > s["accepted_corrections"]:
        return "review"
    if s["unverified_claims"]:
        return "unverified" if not (s["source_supported_claims"] + s["externally_supported_claims"]
                                     + s["scientifically_verified_equations"]) else "review"
    return "verified"
