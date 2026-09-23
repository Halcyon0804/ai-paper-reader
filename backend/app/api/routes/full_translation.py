"""Whole-paper translation endpoint.

The translation runs as an SSE stream of per-page events so the reader window
can fill in page by page instead of waiting minutes for a single response.
"""

import json
from collections.abc import AsyncIterator
from functools import lru_cache

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.routes.selection_actions import get_active_translation_provider
from app.db.database import get_db
from app.errors import ApplicationError
from app.providers.errors import ProviderError
from app.providers.llm.base import LLMProvider
from app.repositories import documents as document_repository
from app.schemas.full_translation import FullTranslationRequest
from app.services.full_translation import FullTranslationService


router = APIRouter(prefix="/documents", tags=["full-translation"])

# A page that fails twice in a row more likely means the model or the network is
# gone than that the page is unlucky, so stop instead of burning through the
# rest of the paper producing error events.
MAX_BLOCK_FAILURES = 3


def _sse(payload: dict[str, object]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@lru_cache
def get_full_translation_service() -> FullTranslationService:
    return FullTranslationService()


@router.post("/{document_id}/full-translation/stream")
async def stream_full_translation(
    document_id: str,
    request: FullTranslationRequest,
    session: Session = Depends(get_db),
    translation_provider: LLMProvider = Depends(get_active_translation_provider),
    service: FullTranslationService = Depends(get_full_translation_service),
) -> StreamingResponse:
    document_repository.get_document(session, document_id)
    pages, _total = document_repository.list_pages(
        session, document_id, offset=0, limit=500
    )
    selected = [
        page
        for page in pages
        if (request.start_page is None or page.pdf_page_number >= request.start_page)
        and (request.end_page is None or page.pdf_page_number <= request.end_page)
    ]
    blocks = service.blocks(selected)
    page_numbers = sorted({block.pdf_page_number for block in blocks})

    async def events() -> AsyncIterator[str]:
        yield _sse({
            "type": "plan",
            "total_blocks": len(blocks),
            "total_pages": len(page_numbers),
            "pages": page_numbers,
            "provider": translation_provider.provider_name,
            "model": translation_provider.model,
        })
        if not blocks:
            yield _sse({"type": "done", "translated_pages": 0})
            return

        failures = 0
        translated_pages = 0
        pending_page: int | None = None
        pending_parts: list[str] = []

        for index, block in enumerate(blocks):
            if block.pdf_page_number != pending_page:
                if pending_page is not None:
                    yield _sse({
                        "type": "page_done",
                        "pdf_page_number": pending_page,
                        "text": "\n\n".join(pending_parts).strip(),
                    })
                    translated_pages += 1
                pending_page = block.pdf_page_number
                pending_parts = []

            yield _sse({
                "type": "block_start",
                "index": index,
                "pdf_page_number": block.pdf_page_number,
            })

            parts: list[str] = []
            try:
                async for chunk in service.stream_block(
                    block, provider=translation_provider
                ):
                    parts.append(chunk)
                    yield _sse({
                        "type": "token",
                        "index": index,
                        "pdf_page_number": block.pdf_page_number,
                        "text": chunk,
                    })
            except ProviderError as exc:
                failures += 1
                yield _sse({
                    "type": "block_error",
                    "index": index,
                    "pdf_page_number": block.pdf_page_number,
                    "code": exc.code,
                    "message": str(exc),
                })
                if failures >= MAX_BLOCK_FAILURES:
                    yield _sse({
                        "type": "error",
                        "code": exc.code,
                        "message": f"连续 {failures} 次翻译失败，已停止：{exc}",
                    })
                    return
                continue
            except ApplicationError as exc:
                yield _sse({
                    "type": "error",
                    "code": exc.code,
                    "message": str(exc),
                })
                return
            except Exception:
                failures += 1
                yield _sse({
                    "type": "block_error",
                    "index": index,
                    "pdf_page_number": block.pdf_page_number,
                    "code": "translation_stream_error",
                    "message": "这一页翻译失败。",
                })
                if failures >= MAX_BLOCK_FAILURES:
                    yield _sse({
                        "type": "error",
                        "code": "translation_stream_error",
                        "message": "连续多次翻译失败，已停止。",
                    })
                    return
                continue

            text = "".join(parts).strip()
            if not text:
                failures += 1
                yield _sse({
                    "type": "block_error",
                    "index": index,
                    "pdf_page_number": block.pdf_page_number,
                    "code": "empty_translation",
                    "message": "模型没有返回内容。",
                })
                if failures >= MAX_BLOCK_FAILURES:
                    yield _sse({
                        "type": "error",
                        "code": "empty_translation",
                        "message": "连续多次没有返回内容，已停止。",
                    })
                    return
                continue

            pending_parts.append(text)
            yield _sse({
                "type": "block_done",
                "index": index,
                "pdf_page_number": block.pdf_page_number,
                "text": text,
            })

        if pending_page is not None:
            yield _sse({
                "type": "page_done",
                "pdf_page_number": pending_page,
                "text": "\n\n".join(pending_parts).strip(),
            })
            translated_pages += 1

        yield _sse({"type": "done", "translated_pages": translated_pages})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
