import json

import httpx
import pytest

from app.providers.embedding.ollama import OllamaEmbeddingProvider
from app.providers.embedding.openai_compatible import (
    OpenAICompatibleEmbeddingProvider,
)
from app.providers.errors import (
    ProviderAuthenticationError,
    ProviderResponseError,
    ProviderUnavailableError,
)
from app.providers.llm.ollama import OllamaProvider
from app.providers.llm.openai_compatible import OpenAICompatibleProvider
from app.providers.types import ChatMessage, ProviderConfig


def config(provider: str, *, model: str = "test-model") -> ProviderConfig:
    return ProviderConfig(
        provider=provider,
        model=model,
        base_url="https://provider.example/v1",
        api_key="test-key" if provider == "openai_compatible" else "",
        timeout_seconds=5,
    )


@pytest.mark.asyncio
async def test_ollama_chat_and_stream_response_parsing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/chat"):
            payload = json.loads(request.content)
            if payload["stream"]:
                body = (
                    '{"message":{"content":"hello "},"done":false}\n'
                    '{"message":{"content":"world"},"done":true}\n'
                )
                return httpx.Response(200, text=body)
            return httpx.Response(200, json={"message": {"content": "hello world"}})
        raise AssertionError(f"Unexpected URL: {request.url}")

    provider = OllamaProvider(
        config("ollama"), transport=httpx.MockTransport(handler)
    )
    messages = [ChatMessage(role="user", content="hello")]

    assert await provider.chat(messages) == "hello world"
    assert [chunk async for chunk in provider.stream_chat(messages)] == [
        "hello ",
        "world",
    ]


@pytest.mark.asyncio
async def test_ollama_can_disable_thinking_for_translation() -> None:
    request_payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        request_payloads.append(payload)
        if payload["stream"]:
            return httpx.Response(
                200,
                text='{"message":{"content":"译文"},"done":true}\n',
            )
        return httpx.Response(200, json={"message": {"content": "译文"}})

    provider = OllamaProvider(
        ProviderConfig(
            provider="ollama",
            model="translation-model",
            base_url="http://127.0.0.1:11434",
            think=False,
        ),
        transport=httpx.MockTransport(handler),
    )
    messages = [ChatMessage(role="user", content="translate")]

    assert await provider.chat(messages) == "译文"
    assert [chunk async for chunk in provider.stream_chat(messages)] == ["译文"]
    assert [payload["think"] for payload in request_payloads] == [False, False]


@pytest.mark.asyncio
async def test_openai_chat_and_stream_response_parsing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        if payload["stream"]:
            body = (
                'data: {"choices":[{"delta":{"content":"deep"}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"seek"}}]}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(200, text=body)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "deepseek"}}]}
        )

    provider = OpenAICompatibleProvider(
        config("openai_compatible"), transport=httpx.MockTransport(handler)
    )
    messages = [ChatMessage(role="user", content="hello")]

    assert await provider.chat(messages) == "deepseek"
    assert [chunk async for chunk in provider.stream_chat(messages)] == [
        "deep",
        "seek",
    ]


@pytest.mark.asyncio
async def test_embedding_response_parsing() -> None:
    def ollama_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2, 0.3]]})

    def openai_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"data": [{"index": 0, "embedding": [0.4, 0.5]}]},
        )

    ollama = OllamaEmbeddingProvider(
        config("ollama"), transport=httpx.MockTransport(ollama_handler)
    )
    openai = OpenAICompatibleEmbeddingProvider(
        config("openai_compatible"), transport=httpx.MockTransport(openai_handler)
    )

    assert await ollama.embed_text("one") == [0.1, 0.2, 0.3]
    assert await openai.embed_text("one") == [0.4, 0.5]


@pytest.mark.asyncio
async def test_connection_error_becomes_safe_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sensitive low-level details", request=request)

    provider = OllamaProvider(
        config("ollama"), transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ProviderUnavailableError, match="Ollama service is unavailable"):
        await provider.chat([ChatMessage(role="user", content="hello")])


@pytest.mark.asyncio
async def test_authentication_error_is_clear_and_safe() -> None:
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(401, json={"error": "do not expose this"})
    )
    provider = OpenAICompatibleProvider(
        config("openai_compatible"), transport=transport
    )

    with pytest.raises(ProviderAuthenticationError, match="rejected its API credentials"):
        await provider.chat([ChatMessage(role="user", content="hello")])


@pytest.mark.asyncio
async def test_malformed_response_is_rejected() -> None:
    provider = OpenAICompatibleProvider(
        config("openai_compatible"),
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, json={"choices": []})
        ),
    )

    with pytest.raises(ProviderResponseError, match="no chat choices"):
        await provider.chat([ChatMessage(role="user", content="hello")])
