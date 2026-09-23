import json
from collections.abc import AsyncIterator
from functools import lru_cache

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.routes.rag import get_active_llm_provider
from app.db.database import get_db
from app.errors import ApplicationError, SelectionActionResponseError
from app.providers.errors import ProviderError
from app.providers.factory import get_translation_provider
from app.providers.llm.base import LLMProvider
from app.repositories import documents as document_repository
from app.repositories import history as history_repository
from app.schemas.selection_actions import (
    SelectionActionRequest,
    SelectionActionResponse,
)
from app.services.selection_actions import SelectionActionService


router = APIRouter(prefix="/documents", tags=["selection-actions"])


def _sse(payload: dict[str, object]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@lru_cache
def get_selection_action_service() -> SelectionActionService:
    return SelectionActionService()


def get_active_translation_provider() -> LLMProvider:
    return get_translation_provider()


def select_action_provider(
    action: str,
    *,
    primary_provider: LLMProvider,
    translation_provider: LLMProvider,
) -> LLMProvider:
    return translation_provider if action == "translate" else primary_provider


@router.post(
    "/{document_id}/selection-action",
    response_model=SelectionActionResponse,
)
async def run_selection_action(
    document_id: str,
    request: SelectionActionRequest,
    session: Session = Depends(get_db),
    primary_provider: LLMProvider = Depends(get_active_llm_provider),
    translation_provider: LLMProvider = Depends(get_active_translation_provider),
    service: SelectionActionService = Depends(get_selection_action_service),
) -> SelectionActionResponse:
    llm_provider = select_action_provider(
        request.action,
        primary_provider=primary_provider,
        translation_provider=translation_provider,
    )
    page = document_repository.get_page(
        session,
        document_id,
        request.pdf_page_number,
    )
    result = await service.run(
        page=page,
        action=request.action,
        text=request.text,
        llm_provider=llm_provider,
    )
    response = SelectionActionResponse(
        document_id=document_id,
        action=request.action,
        source_text=service._clean_selection(request.text),
        pdf_page_number=page.pdf_page_number,
        result=result,
        llm_provider=llm_provider.provider_name,
        llm_model=llm_provider.model,
    )
    history_repository.save_response(
        session, document_id=document_id, kind="selection", response=response
    )
    return response


@router.post("/{document_id}/selection-action/stream")
async def stream_selection_action(
    document_id: str,
    request: SelectionActionRequest,
    session: Session = Depends(get_db),
    primary_provider: LLMProvider = Depends(get_active_llm_provider),
    translation_provider: LLMProvider = Depends(get_active_translation_provider),
    service: SelectionActionService = Depends(get_selection_action_service),
) -> StreamingResponse:
    llm_provider = select_action_provider(
        request.action,
        primary_provider=primary_provider,
        translation_provider=translation_provider,
    )
    page = document_repository.get_page(
        session,
        document_id,
        request.pdf_page_number,
    )

    async def events() -> AsyncIterator[str]:
        try:
            source_text, _ = service.prepare(
                page=page,
                action=request.action,
                text=request.text,
            )
            yield _sse({
                "type": "progress",
                "stage": "verified",
                "message": f"已确认选中文字来自第 {page.pdf_page_number} 页。",
            })
            yield _sse({
                "type": "progress",
                "stage": "requesting",
                "message": f"正在请求 {llm_provider.model}…",
            })

            result_parts: list[str] = []
            async for chunk in service.stream(
                page=page,
                action=request.action,
                text=source_text,
                llm_provider=llm_provider,
            ):
                if not result_parts:
                    yield _sse({
                        "type": "progress",
                        "stage": "generating",
                        "message": "正在生成处理结果…",
                    })
                result_parts.append(chunk)
                yield _sse({"type": "token", "text": chunk})

            result = "".join(result_parts).strip()
            if not result:
                raise SelectionActionResponseError()

            response = SelectionActionResponse(
                document_id=document_id,
                action=request.action,
                source_text=source_text,
                pdf_page_number=page.pdf_page_number,
                result=result,
                llm_provider=llm_provider.provider_name,
                llm_model=llm_provider.model,
            )
            history_repository.save_response(
                session, document_id=document_id, kind="selection", response=response
            )
            yield _sse({"type": "done", **response.model_dump()})
        except ApplicationError as exc:
            yield _sse({
                "type": "error",
                "code": exc.code,
                "message": str(exc),
            })
        except ProviderError as exc:
            yield _sse({
                "type": "error",
                "code": exc.code,
                "message": str(exc),
            })
        except Exception:
            yield _sse({
                "type": "error",
                "code": "selection_stream_error",
                "message": "翻译生成失败，请稍后重试。",
            })

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
