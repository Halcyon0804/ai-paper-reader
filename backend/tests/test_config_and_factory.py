import pytest
from pydantic import SecretStr

from app.config import Settings
from app.providers.embedding.ollama import OllamaEmbeddingProvider
from app.providers.embedding.openai_compatible import (
    OpenAICompatibleEmbeddingProvider,
)
from app.providers.errors import InvalidProviderError, ProviderConfigurationError
from app.providers.factory import (
    get_embedding_provider,
    get_llm_provider,
    get_translation_provider,
)
from app.providers.llm.ollama import OllamaProvider
from app.providers.llm.openai_compatible import OpenAICompatibleProvider


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "llm_provider": "ollama",
        "llm_model": "small-llm",
        "llm_base_url": "http://127.0.0.1:11434",
        "llm_api_key": SecretStr(""),
        "embedding_provider": "ollama",
        "embedding_model": "small-embedding",
        "embedding_base_url": "http://127.0.0.1:11434",
        "embedding_api_key": SecretStr(""),
        "translation_provider": "ollama",
        "translation_model": "translation-model",
        "translation_base_url": "http://127.0.0.1:11434",
        "translation_api_key": SecretStr(""),
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.mark.parametrize(
    ("llm_name", "embedding_name", "llm_type", "embedding_type"),
    [
        ("ollama", "ollama", OllamaProvider, OllamaEmbeddingProvider),
        (
            "openai_compatible",
            "ollama",
            OpenAICompatibleProvider,
            OllamaEmbeddingProvider,
        ),
        (
            "ollama",
            "openai_compatible",
            OllamaProvider,
            OpenAICompatibleEmbeddingProvider,
        ),
        (
            "openai_compatible",
            "openai_compatible",
            OpenAICompatibleProvider,
            OpenAICompatibleEmbeddingProvider,
        ),
    ],
)
def test_llm_and_embedding_are_independently_configurable(
    llm_name: str,
    embedding_name: str,
    llm_type: type,
    embedding_type: type,
) -> None:
    settings = make_settings(
        llm_provider=llm_name,
        llm_base_url="https://llm.example/v1",
        llm_api_key=SecretStr("llm-secret"),
        embedding_provider=embedding_name,
        embedding_base_url="https://embedding.example/v1",
        embedding_api_key=SecretStr("embedding-secret"),
    )

    assert isinstance(get_llm_provider(settings), llm_type)
    assert isinstance(get_embedding_provider(settings), embedding_type)


def test_invalid_provider_is_rejected() -> None:
    settings = make_settings(llm_provider="unknown")

    with pytest.raises(InvalidProviderError, match="Unsupported LLM provider"):
        get_llm_provider(settings)


def test_translation_provider_is_configured_independently() -> None:
    settings = make_settings(
        llm_provider="openai_compatible",
        llm_base_url="https://llm.example/v1",
        llm_api_key=SecretStr("llm-secret"),
        translation_provider="ollama",
        translation_model="qwen3.5:4b",
    )

    translation = get_translation_provider(settings)

    assert isinstance(translation, OllamaProvider)
    assert translation.model == "qwen3.5:4b"
    assert translation.config.think is False


def test_openai_compatible_provider_requires_api_key() -> None:
    settings = make_settings(
        llm_provider="openai_compatible",
        llm_base_url="https://api.example/v1",
        llm_api_key=SecretStr(""),
    )

    with pytest.raises(ProviderConfigurationError, match="API key"):
        get_llm_provider(settings)


def test_secret_values_are_masked_in_settings_repr() -> None:
    secret = "never-print-this-key"
    settings = make_settings(llm_api_key=SecretStr(secret))

    assert secret not in repr(settings)
