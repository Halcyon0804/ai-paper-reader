import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.config import settings
from app.providers.errors import ProviderError
from app.providers.factory import (
    get_embedding_provider,
    get_llm_provider,
    get_translation_provider,
)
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
    llm_status, translation_status, embedding_status = await asyncio.gather(
        _get_llm_status(), _get_translation_status(), _get_embedding_status()
    )
    return ModelsStatusResponse(
        llm=llm_status,
        translation=translation_status,
        embedding=embedding_status,
    )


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


def _hint_for(provider_name: str, model: str, detail: str) -> str:
    """An actionable next step for a component that is not ready.

    Packaged installs have no console to look at, so "the button does nothing"
    is the only symptom a reader sees. Naming the exact command turns that into
    something they can fix themselves.
    """
    if provider_name == "ollama":
        if "is not installed" in detail.lower():
            return (
                f"Ollama 已运行，但缺少模型 {model}。在命令行执行：ollama pull {model}"
            )
        return (
            "未检测到 Ollama。安装 https://ollama.com/download 并启动后，"
            f"在命令行执行：ollama pull {model}；之后点「重新检测」。"
        )
    if provider_name == "openai_compatible":
        return "请在程序目录下的 .env 文件填写 LLM_API_KEY，保存后重启程序（并确认可联网）。"
    return "请检查 .env 中的模型配置，保存后重启程序。"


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
            hint="" if health.available else _hint_for(provider.provider_name, provider.model, health.detail),
        )
    except ProviderError as exc:
        return ModelComponentStatus(
            provider=provider_name,
            model=settings.llm_model,
            available=False,
            detail=str(exc),
            hint=_hint_for(provider_name, settings.llm_model, str(exc)),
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
            hint="" if health.available else _hint_for(provider.provider_name, provider.model, health.detail),
        )
    except ProviderError as exc:
        return ModelComponentStatus(
            provider=provider_name,
            model=settings.embedding_model,
            available=False,
            detail=str(exc),
            hint=_hint_for(provider_name, settings.embedding_model, str(exc)),
        )


async def _get_translation_status() -> ModelComponentStatus:
    provider_name = settings.translation_provider.strip().lower().replace("-", "_")
    try:
        provider = get_translation_provider()
        health = await provider.health_check()
        return ModelComponentStatus(
            provider=provider.provider_name,
            model=provider.model,
            available=health.available,
            detail=health.detail,
            hint="" if health.available else _hint_for(provider.provider_name, provider.model, health.detail),
        )
    except ProviderError as exc:
        return ModelComponentStatus(
            provider=provider_name,
            model=settings.translation_model,
            available=False,
            detail=str(exc),
            hint=_hint_for(provider_name, settings.translation_model, str(exc)),
        )


def _ndjson(payload: dict[str, str]) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"
