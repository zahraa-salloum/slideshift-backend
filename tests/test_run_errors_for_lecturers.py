"""Failure case 6, run live on 4 December 2026 (row 470): with the model key missing, the run
failed at once and nothing was charged, but the lecturer read an admin's instruction naming the
provider, the key and the .env file. Lecturers never see the model or its keys (THREAT_MODEL.md)."""

from app.services.run_service import for_lecturer

SETUP = (
    "Provider 'gemini' is not set up. Add GEMINI_API_KEY to the .env file, then press Reload "
    "providers."
)


def test_a_missing_key_is_told_to_the_lecturer_without_naming_the_model_or_the_key() -> None:
    shown = for_lecturer(SETUP)
    for secret in ("gemini", "GEMINI_API_KEY", ".env", "Reload providers"):
        assert secret.lower() not in shown.lower()
    assert "administrator" in shown
    assert "Nothing was charged" in shown


def test_other_errors_reach_the_lecturer_unchanged() -> None:
    message = "The worker stopped before this run finished. Start it again."
    assert for_lecturer(message) == message
    assert for_lecturer("") == ""
