import httpx

from app.config import Settings, settings as default_settings
from app.providers.embedding.base import EmbeddingProvider
from app.providers.embedding.ollama import OllamaEmbeddingProvider
from app.providers.embedding.openai_compatible import (
    OpenAICompatibleEmbeddingProvider,
)
from app.providers.errors import InvalidProviderError
from app.providers.llm.base import LLMProvider
from app.providers.llm.ollama import OllamaProvider
from app.providers.llm.openai_compatible import OpenAICompatibleProvider
from app.providers.types import ProviderConfig


def _provider_name(value: str) -> str:
    return value.strip().lower().replace("-", "_")


def get_llm_provider(
    app_settings: Settings | None = None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> LLMProvider:
    active_settings = app_settings or default_settings
    provider_name = _provider_name(active_settings.llm_provider)
    return _create_llm_provider(
        provider_name=provider_name,
        model=active_settings.llm_model,
        base_url=active_settings.llm_base_url,
        api_key=active_settings.llm_api_key.get_secret_value(),
        timeout_seconds=active_settings.llm_timeout_seconds,
        think=None,
        transport=transport,
    )


def get_translation_provider(
    app_settings: Settings | None = None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> LLMProvider:
    active_settings = app_settings or default_settings
    return _create_llm_provider(
        provider_name=_provider_name(active_settings.translation_provider),
        model=active_settings.translation_model,
        base_url=active_settings.translation_base_url,
        api_key=active_settings.translation_api_key.get_secret_value(),
        timeout_seconds=active_settings.translation_timeout_seconds,
        think=active_settings.translation_think,
        transport=transport,
    )


def _create_llm_provider(
    *,
    provider_name: str,
    model: str,
    base_url: str,
    api_key: str,
    timeout_seconds: float,
    think: bool | str | None,
    transport: httpx.AsyncBaseTransport | None,
) -> LLMProvider:
    config = ProviderConfig(
        provider=provider_name,
        model=model.strip(),
        base_url=base_url.strip(),
        api_key=api_key,
        timeout_seconds=timeout_seconds,
        think=think,
    )

    if provider_name == "ollama":
        return OllamaProvider(config, transport=transport)
    if provider_name == "openai_compatible":
        return OpenAICompatibleProvider(config, transport=transport)
    raise InvalidProviderError(f"Unsupported LLM provider '{provider_name or '(empty)'}'.")


def get_embedding_provider(
    app_settings: Settings | None = None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> EmbeddingProvider:
    active_settings = app_settings or default_settings
    provider_name = _provider_name(active_settings.embedding_provider)
    config = ProviderConfig(
        provider=provider_name,
        model=active_settings.embedding_model.strip(),
        base_url=active_settings.embedding_base_url.strip(),
        api_key=active_settings.embedding_api_key.get_secret_value(),
        timeout_seconds=active_settings.embedding_timeout_seconds,
    )

    if provider_name == "ollama":
        return OllamaEmbeddingProvider(config, transport=transport)
    if provider_name == "openai_compatible":
        return OpenAICompatibleEmbeddingProvider(config, transport=transport)
    raise InvalidProviderError(
        f"Unsupported embedding provider '{provider_name or '(empty)'}'."
    )
