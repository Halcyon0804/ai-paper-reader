from functools import lru_cache

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import settings
from app.db.database import get_db
from app.providers.embedding.base import EmbeddingProvider
from app.providers.factory import get_embedding_provider
from app.repositories import documents as document_repository
from app.schemas.retrieval import (
    RetrievalBenchmarkAtKResult,
    RetrievalBenchmarkCaseResult,
    RetrievalBenchmarkMetric,
    RetrievalBenchmarkRequest,
    RetrievalBenchmarkResponse,
    RetrievalEvaluationCaseResult,
    RetrievalEvaluationRequest,
    RetrievalEvaluationResponse,
    RetrievalHitResponse,
    RetrievalSearchRequest,
    RetrievalSearchResponse,
    VectorIndexResponse,
    VectorIndexStatusResponse,
)
from app.services.retrieval import RetrievalService
from app.services.retrieval_evaluation import (
    aggregate_retrieval_scores,
    score_retrieval_case,
)


router = APIRouter(prefix="/documents", tags=["retrieval"])


def get_active_embedding_provider() -> EmbeddingProvider:
    return get_embedding_provider()


@lru_cache
def get_retrieval_service() -> RetrievalService:
    return RetrievalService(
        batch_size=settings.embedding_batch_size,
        query_instruction=settings.retrieval_query_instruction,
    )


@router.post("/{document_id}/index", response_model=VectorIndexResponse)
async def build_vector_index(
    document_id: str,
    session: Session = Depends(get_db),
    provider: EmbeddingProvider = Depends(get_active_embedding_provider),
    service: RetrievalService = Depends(get_retrieval_service),
) -> VectorIndexResponse:
    document_repository.get_document(session, document_id)
    result = await service.index_document(
        session, document_id=document_id, provider=provider
    )
    return VectorIndexResponse(**result.__dict__)


@router.get("/{document_id}/index/status", response_model=VectorIndexStatusResponse)
def get_vector_index_status(
    document_id: str,
    session: Session = Depends(get_db),
    provider: EmbeddingProvider = Depends(get_active_embedding_provider),
    service: RetrievalService = Depends(get_retrieval_service),
) -> VectorIndexStatusResponse:
    document_repository.get_document(session, document_id)
    result = service.index_status(
        session, document_id=document_id, provider=provider
    )
    return VectorIndexStatusResponse(**result.__dict__)


@router.post("/{document_id}/search", response_model=RetrievalSearchResponse)
async def search_document(
    document_id: str,
    request: RetrievalSearchRequest,
    session: Session = Depends(get_db),
    provider: EmbeddingProvider = Depends(get_active_embedding_provider),
    service: RetrievalService = Depends(get_retrieval_service),
) -> RetrievalSearchResponse:
    document_repository.get_document(session, document_id)
    hits = await service.search(
        session,
        document_id=document_id,
        query=request.query,
        top_k=request.top_k,
        min_score=request.min_score,
        provider=provider,
    )
    return RetrievalSearchResponse(
        document_id=document_id,
        query=request.query,
        provider=provider.provider_name,
        model=provider.model,
        hits=[
            RetrievalHitResponse(
                chunk_id=hit.chunk.id,
                chunk_index=hit.chunk.chunk_index,
                pdf_page_number=hit.chunk.pdf_page_number,
                text=hit.chunk.text,
                char_start=hit.chunk.char_start,
                char_end=hit.chunk.char_end,
                score=hit.score,
            )
            for hit in hits
        ],
    )


@router.post(
    "/{document_id}/retrieval/evaluate",
    response_model=RetrievalEvaluationResponse,
)
async def evaluate_document_retrieval(
    document_id: str,
    request: RetrievalEvaluationRequest,
    session: Session = Depends(get_db),
    provider: EmbeddingProvider = Depends(get_active_embedding_provider),
    service: RetrievalService = Depends(get_retrieval_service),
) -> RetrievalEvaluationResponse:
    document_repository.get_document(session, document_id)
    case_results: list[RetrievalEvaluationCaseResult] = []
    hit_count = 0
    for case in request.cases:
        hits = await service.search(
            session,
            document_id=document_id,
            query=case.query,
            top_k=request.top_k,
            min_score=-1.0,
            provider=provider,
        )
        pages = list(dict.fromkeys(hit.chunk.pdf_page_number for hit in hits))
        is_hit = case.expected_page in pages
        hit_count += int(is_hit)
        case_results.append(
            RetrievalEvaluationCaseResult(
                query=case.query,
                expected_page=case.expected_page,
                retrieved_pages=pages,
                hit=is_hit,
            )
        )

    total = len(case_results)
    return RetrievalEvaluationResponse(
        document_id=document_id,
        top_k=request.top_k,
        total=total,
        hits=hit_count,
        recall_at_k=hit_count / total,
        cases=case_results,
    )


@router.post(
    "/{document_id}/retrieval/benchmark",
    response_model=RetrievalBenchmarkResponse,
)
async def benchmark_document_retrieval(
    document_id: str,
    request: RetrievalBenchmarkRequest,
    session: Session = Depends(get_db),
    provider: EmbeddingProvider = Depends(get_active_embedding_provider),
    service: RetrievalService = Depends(get_retrieval_service),
) -> RetrievalBenchmarkResponse:
    document_repository.get_document(session, document_id)
    max_k = max(request.k_values)
    scored_cases = []
    case_results: list[RetrievalBenchmarkCaseResult] = []

    for case in request.cases:
        hits = await service.search(
            session,
            document_id=document_id,
            query=case.query,
            top_k=max_k,
            min_score=-1.0,
            provider=provider,
        )
        ranked_pages = [hit.chunk.pdf_page_number for hit in hits]
        score = score_retrieval_case(
            expected_pages=case.expected_pages,
            retrieved_pages=ranked_pages,
            k_values=request.k_values,
        )
        scored_cases.append(score)
        case_results.append(
            RetrievalBenchmarkCaseResult(
                query=case.query,
                expected_pages=score.expected_pages,
                retrieved_pages=score.retrieved_pages,
                first_relevant_rank=score.first_relevant_rank,
                reciprocal_rank=score.reciprocal_rank,
                metrics=[
                    RetrievalBenchmarkAtKResult(
                        k=metric.k,
                        hit=metric.hit,
                        recall=metric.recall,
                    )
                    for metric in score.metrics
                ],
            )
        )

    aggregate = aggregate_retrieval_scores(scored_cases)
    return RetrievalBenchmarkResponse(
        document_id=document_id,
        total=aggregate.total,
        max_k=max_k,
        query_instruction=service.query_instruction or None,
        mean_reciprocal_rank=aggregate.mean_reciprocal_rank,
        metrics=[
            RetrievalBenchmarkMetric(
                k=metric.k,
                hits=metric.hits,
                hit_rate=metric.hit_rate,
                macro_recall=metric.macro_recall,
            )
            for metric in aggregate.metrics
        ],
        cases=case_results,
    )
