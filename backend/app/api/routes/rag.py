from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.routes.retrieval import (
    get_active_embedding_provider,
    get_retrieval_service,
)
from app.config import settings
from app.db.database import get_db
from app.providers.embedding.base import EmbeddingProvider
from app.providers.factory import get_llm_provider
from app.providers.llm.base import LLMProvider
from app.repositories import documents as document_repository
from app.repositories import history as history_repository
from app.schemas.rag import (
    RAGAnswerRequest,
    RAGAnswerResponse,
    RAGCitationResponse,
)
from app.services.keyword_retrieval import KeywordRetrievalService
from app.services.rag import RAGPriorTurn, RAGService


router = APIRouter(prefix="/documents", tags=["rag"])


def get_active_llm_provider() -> LLMProvider:
    return get_llm_provider()


@lru_cache
def get_rag_service() -> RAGService:
    return RAGService(
        get_retrieval_service(),
        max_context_chars=settings.rag_max_context_chars,
        # Lets a reader without a local embedding model still ask questions.
        fallback_service=KeywordRetrievalService(),
    )


@router.post("/{document_id}/ask", response_model=RAGAnswerResponse)
async def ask_document(
    document_id: str,
    request: RAGAnswerRequest,
    session: Session = Depends(get_db),
    embedding_provider: EmbeddingProvider = Depends(get_active_embedding_provider),
    llm_provider: LLMProvider = Depends(get_active_llm_provider),
    service: RAGService = Depends(get_rag_service),
) -> RAGAnswerResponse:
    document_repository.get_document(session, document_id)
    prior_entries = history_repository.get_rag_context_entries(
        session, document_id=document_id, ids=request.context_history_ids
    )
    if prior_entries is None:
        raise HTTPException(status_code=422, detail="A prior answer is missing or belongs to another paper.")
    prior_turns = [
        RAGPriorTurn(
            query=response.query,
            answer=response.answer,
        )
        for response in (
            RAGAnswerResponse.model_validate_json(entry.payload_json)
            for entry in prior_entries
        )
    ]
    result = await service.answer(
        session,
        document_id=document_id,
        query=request.query,
        top_k=request.top_k,
        min_score=request.min_score,
        embedding_provider=embedding_provider,
        llm_provider=llm_provider,
        prior_turns=prior_turns,
    )
    response = RAGAnswerResponse(
        document_id=document_id,
        query=request.query,
        answer=result.answer,
        refused=result.refused,
        llm_provider=llm_provider.provider_name,
        llm_model=llm_provider.model,
        embedding_provider=embedding_provider.provider_name,
        embedding_model=embedding_provider.model,
        retrieved_evidence_count=len(result.evidence),
        citations=[
            RAGCitationResponse(
                evidence_id=item.evidence_id,
                chunk_id=item.hit.chunk.id,
                chunk_index=item.hit.chunk.chunk_index,
                pdf_page_number=item.hit.chunk.pdf_page_number,
                text=item.context_text,
                char_start=item.hit.chunk.char_start,
                char_end=min(
                    item.hit.chunk.char_start + len(item.context_text),
                    item.hit.chunk.char_end,
                ),
                score=item.hit.score,
            )
            for item in result.citations
        ],
        retrieval_mode=result.retrieval_mode,
    )
    entry = history_repository.save_response(
        session, document_id=document_id, kind="rag", response=response
    )
    response.history_id = entry.id
    return response
