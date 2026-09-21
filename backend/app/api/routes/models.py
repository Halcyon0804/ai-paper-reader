import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.config import settings
from app.providers.errors import ProviderError
from app.providers.factory import get_embedding_provider, get_llm_provider
from app.providers.types import ChatMessage
from app.schemas.models import (
    ChatTestRequest,
    ChatTestResponse,
    EmbeddingTestRequest,
    EmbeddingTestResponse,
    ModelComponentStatus,
    ModelsStatusResponse,
)


router = APIRouter(prefix="/models", tags=["models"])


@router.post("/chat/test", response_model=ChatTestResponse)
async def test_chat(request: ChatTestRequest) -> ChatTestResponse:
    provider = get_llm_provider()
    response = await provider.chat([ChatMessage(role="user", content=request.message)])
    return ChatTestResponse(
        provider=provider.provider_name,
        model=provider.model,
        response=response,
    )


@router.post("/embedding/test", response_model=EmbeddingTestResponse)
async def test_embedding(request: EmbeddingTestRequest) -> EmbeddingTestResponse:
    provider = get_embedding_provider()
    embedding = await provider.embed_text(request.text)
    return EmbeddingTestResponse(
        provider=provider.provider_name,
        model=provider.model,
        dimensions=len(embedding),
        success=True,
    )


@router.get("/status", response_model=ModelsStatusResponse)
async def model_status() -> ModelsStatusResponse:
    llm_status, embedding_status = await asyncio.gather(
        _get_llm_status(), _get_embedding_status()
    )
    return ModelsStatusResponse(llm=llm_status, embedding=embedding_status)


@router.post("/chat/stream")
async def stream_chat(request: ChatTestRequest) -> StreamingResponse:
    provider = get_llm_provider()

    async def events() -> AsyncIterator[str]:
        try:
            async for chunk in provider.stream_chat(
                [ChatMessage(role="user", content=request.message)]
            ):
                yield _ndjson({"type": "chunk", "content": chunk})
            yield _ndjson({"type": "done"})
        except ProviderError as exc:
            yield _ndjson(
                {"type": "error", "code": exc.code, "message": str(exc)}
            )

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _get_llm_status() -> ModelComponentStatus:
    provider_name = settings.llm_provider.strip().lower().replace("-", "_")
    try:
        provider = get_llm_provider()
        health = await provider.health_check()
        return ModelComponentStatus(
            provider=provider.provider_name,
            model=provider.model,
            available=health.available,
            detail=health.detail,
        )
    except ProviderError as exc:
        return ModelComponentStatus(
            provider=provider_name,
            model=settings.llm_model,
            available=False,
            detail=str(exc),
        )


async def _get_embedding_status() -> ModelComponentStatus:
    provider_name = settings.embedding_provider.strip().lower().replace("-", "_")
    try:
        provider = get_embedding_provider()
        health = await provider.health_check()
        return ModelComponentStatus(
            provider=provider.provider_name,
            model=provider.model,
            available=health.available,
            detail=health.detail,
        )
    except ProviderError as exc:
        return ModelComponentStatus(
            provider=provider_name,
            model=settings.embedding_model,
            available=False,
            detail=str(exc),
        )


def _ndjson(payload: dict[str, str]) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"

