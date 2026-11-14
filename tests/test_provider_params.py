"""Regression (failure matrix row 140): the first real Gemini run failed on every slide.

Each request carried "seed", and Gemini's endpoint answered HTTP 400 "Unknown name seed",
so no slide was made. The mock model accepts a seed, so no earlier test saw it.
"""

from pipeline import config, llm

KNOBS = {
    "max_tokens": 1000,
    "temperature": 0.2,
    "seed": 42,
    "extra_params": '{"seed": 7, "top_p": 0.9}',
}


def gemini() -> dict:
    return next(p for p in config.load_providers() if p["id"] == "gemini")


def test_gemini_is_never_sent_a_seed() -> None:
    params = llm._openai_params(gemini(), KNOBS)
    assert "seed" not in params
    # Everything else still goes out.
    assert params["temperature"] == 0.2
    assert params["top_p"] == 0.9
    assert params[gemini().get("max_tokens_param") or "max_tokens"] == 1000


def test_other_providers_still_get_a_seed() -> None:
    other = {"id": "other", "type": "openai", "max_tokens_param": "max_tokens"}
    assert llm._openai_params(other, KNOBS)["seed"] == 7  # extra_params wins, as before


def test_product_runs_set_no_seed() -> None:
    from app.services.run_settings import FIXED_KNOBS

    assert "seed" not in FIXED_KNOBS
