import json

import httpx
import pytest

from app.api.routes import models as models_routes
from app.main import app
from app.providers.types import ProviderHealth


class FakeLLMProvider:
    provider_name = "fake_llm"
    model = "fake-chat-model"

    async def chat(self, _messages: object) -> str:
        return "mock answer"

    async def stream_chat(self, _messages: object):
        yield "mock "
        yield "stream"

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(True, "mock LLM ready")


class FakeEmbeddingProvider:
    provider_name = "fake_embedding"
    model = "fake-embedding-model"

    async def embed_text(self, _text: str) -> list[float]:
        return [0.1, 0.2, 0.3]

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(True, "mock embedding ready")


@pytest.mark.asyncio
async def test_model_test_endpoints_and_status_do_not_expose_secrets(
    monkeypatch,
) -> None:
    monkeypatch.setattr(models_routes, "get_llm_provider", lambda: FakeLLMProvider())
    monkeypatch.setattr(
        models_routes, "get_translation_provider", lambda: FakeLLMProvider()
    )
    monkeypatch.setattr(
        models_routes, "get_embedding_provider", lambda: FakeEmbeddingProvider()
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        chat = await client.post("/api/models/chat/test", json={"message": "hello"})
        embedding = await client.post(
            "/api/models/embedding/test", json={"text": "retrieval"}
        )
        status = await client.get("/api/models/status")

    assert chat.status_code == 200
    assert chat.json()["response"] == "mock answer"
    assert embedding.status_code == 200
    assert embedding.json()["dimensions"] == 3
    assert status.status_code == 200
    assert status.json()["llm"]["available"] is True
    assert status.json()["translation"]["available"] is True
    assert "api_key" not in status.text.lower()


@pytest.mark.asyncio
async def test_streaming_endpoint_returns_incremental_ndjson(monkeypatch) -> None:
    monkeypatch.setattr(models_routes, "get_llm_provider", lambda: FakeLLMProvider())

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        async with client.stream(
            "POST", "/api/models/chat/stream", json={"message": "hello"}
        ) as response:
            events = [json.loads(line) async for line in response.aiter_lines()]

    assert response.status_code == 200
    assert events == [
        {"type": "chunk", "content": "mock "},
        {"type": "chunk", "content": "stream"},
        {"type": "done"},
    ]
