from app.core.config import Settings
from app.services.model_service import text_models
from pipeline import config, llm


def test_azure_uses_the_deployment_and_supported_params(monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_BASE_URL", "https://example.openai.azure.com/openai/v1/")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "test-key")
    settings = Settings(pipeline_provider="azure_openai", pipeline_model="gpt-4.1-mini")
    provider = config.get_provider(settings.pipeline_provider)

    assert provider["ready"]
    assert provider["base_url"] == "https://example.openai.azure.com/openai/v1"
    available = {model.id for model in text_models(settings) if model.available}
    assert settings.pipeline_model in available
    assert "api_key" not in config.public_provider(provider)

    schema = {"type": "object", "properties": {}}
    assert llm._openai_params(
        provider,
        {"max_tokens": 200, "top_k": 10, "effort": "low", "video_response_schema": schema,
         "video_schema_name": "scene"},
    ) == {
        "max_completion_tokens": 200,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "scene", "schema": schema},
        },
    }
    assert llm._openai_params(
        config.get_provider("gemini"), {"max_tokens": 200, "effort": "low"}
    ) == {"max_tokens": 200, "reasoning_effort": "low"}
