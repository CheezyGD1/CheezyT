import pytest

from backend.app import image_provider_settings

def test_openrouter_image_settings_reuse_chat_key(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "test-chat-key")
    monkeypatch.setenv("AI_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.delenv("IMAGE_API_KEY", raising=False)
    monkeypatch.delenv("IMAGE_API_BASE_URL", raising=False)
    monkeypatch.delenv("IMAGE_API_ENDPOINT", raising=False)
    monkeypatch.delenv("IMAGE_GENERATION_MODEL", raising=False)
    key, endpoint, model, is_openrouter = image_provider_settings()
    assert key == "test-chat-key"
    assert endpoint == "https://openrouter.ai/api/v1/images"
    assert model == "google/gemini-3.1-flash-image"
    assert is_openrouter is True

def test_custom_image_provider_overrides_chat_provider(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "chat-key")
    monkeypatch.setenv("AI_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("IMAGE_API_KEY", "image-key")
    monkeypatch.setenv("IMAGE_API_BASE_URL", "https://images.example/v1")
    monkeypatch.setenv("IMAGE_GENERATION_MODEL", "custom-image-model")
    key, endpoint, model, is_openrouter = image_provider_settings()
    assert key == "image-key"
    assert endpoint == "https://images.example/v1/images/generations"
    assert model == "custom-image-model"
    assert is_openrouter is False

def test_custom_image_endpoint_is_respected(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "test-key")
    monkeypatch.setenv("AI_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("IMAGE_API_ENDPOINT", "https://proxy.example/image-create")
    key, endpoint, model, is_openrouter = image_provider_settings()
    assert endpoint == "https://proxy.example/image-create"

def test_cloudflare_workers_ai_is_preferred_for_generation(monkeypatch):
    monkeypatch.setenv("IMAGE_PROVIDER", "cloudflare")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a" * 32)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "cloudflare-test-token")
    monkeypatch.delenv("CLOUDFLARE_IMAGE_MODEL", raising=False)
    monkeypatch.setenv("AI_API_KEY", "openrouter-chat-key")
    monkeypatch.setenv("AI_BASE_URL", "https://openrouter.ai/api/v1")
    from backend.app import image_generation_provider_settings
    settings = image_generation_provider_settings()
    assert settings["provider"] == "Cloudflare Workers AI"
    assert settings["api_key"] == "cloudflare-test-token"
    assert settings["model"] == "@cf/black-forest-labs/flux-1-schnell"
    assert settings["endpoint"] == (
        "https://api.cloudflare.com/client/v4/accounts/" + "a" * 32
        + "/ai/run/@cf/black-forest-labs/flux-1-schnell"
    )

def test_cloudflare_requires_account_id_and_token(monkeypatch):
    monkeypatch.setenv("IMAGE_PROVIDER", "cloudflare")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a" * 32)
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.setenv("AI_API_KEY", "fallback-key")
    monkeypatch.setenv("AI_BASE_URL", "https://openrouter.ai/api/v1")
    from backend.app import image_generation_provider_settings
    settings = image_generation_provider_settings()
    assert settings["provider"] == "Cloudflare Workers AI"
    assert settings["api_key"] == ""

def test_openrouter_requires_explicit_opt_in(monkeypatch):
    monkeypatch.setenv("IMAGE_PROVIDER", "openrouter")
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.setenv("AI_API_KEY", "fallback-key")
    monkeypatch.setenv("AI_BASE_URL", "https://openrouter.ai/api/v1")
    from backend.app import image_generation_provider_settings
    settings = image_generation_provider_settings()
    assert settings["provider"] == "OpenRouter"
    assert settings["api_key"] == "fallback-key"
