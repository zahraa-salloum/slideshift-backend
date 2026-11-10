"""The model shortlists in providers.json. A shortlisted model needs a price, or cost per passed slide
can not be compared between models (the Gemini runs of 16 October showed no cost at all)."""
import json

from pipeline import config, pipeline

RAW = json.loads(config.PROVIDERS_FILE.read_text(encoding="utf-8"))


def test_every_shortlisted_gemini_model_has_a_price():
    gemini = next(p for p in config.load_providers() if p["id"] == "gemini")
    assert gemini["models"]
    for model in gemini["models"]:
        input_price, output_price = pipeline._price(gemini, model["id"])
        assert input_price > 0 and output_price > 0, model["id"]


def test_models_that_failed_for_us_are_not_shortlisted():
    ids = {m["id"] for p in RAW["providers"] for m in p.get("models", [])}
    assert not ids & {"models/gemini-2.5-flash", "models/gemini-3.5-flash", "models/antigravity-preview-05-2026"}


def test_prices_are_numbers_or_left_empty():
    for provider in RAW["providers"]:
        for model in provider.get("models", []):
            for key in ("input_price", "output_price"):
                assert model.get(key) is None or isinstance(model[key], (int, float)), (provider["id"], model["id"])
