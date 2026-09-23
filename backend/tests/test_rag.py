from collections.abc import AsyncIterator

import pytest

from app.db.models import Chunk
from app.errors import RAGResponseError
from app.providers.types import ChatMessage, ProviderHealth
from app.services.rag import REFUSAL_ANSWER, RAGPriorTurn, RAGService
from app.services.retrieval import RetrievalHit


class FakeRetrievalService:
    def __init__(self, hits: list[RetrievalHit]) -> None:
        self.hits = hits
        self.last_query = ""

    async def search(self, *_args, **_kwargs) -> list[RetrievalHit]:
        self.last_query = _kwargs["query"]
        return self.hits


class FakeLLMProvider:
    provider_name = "fake_llm"
    model = "fake-chat"

    def __init__(self, response: str) -> None:
        self.response = response
        self.messages: list[ChatMessage] = []
        self.calls = 0

    async def chat(self, messages: list[ChatMessage]) -> str:
        self.calls += 1
        self.messages = messages
        return self.response

    async def stream_chat(
        self, _messages: list[ChatMessage]
    ) -> AsyncIterator[str]:
        if False:
            yield ""

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(True, "ready")


class FakeEmbeddingProvider:
    provider_name = "fake_embedding"
    model = "fake-embedding"


def make_hit(*, chunk_id: int, page: int, score: float, text: str) -> RetrievalHit:
    chunk = Chunk(
        id=chunk_id,
        document_id="doc-1",
        page_id=page,
        chunk_index=chunk_id - 1,
        pdf_page_number=page,
        text=text,
        char_start=0,
        char_end=len(text),
        char_count=len(text),
    )
    return RetrievalHit(chunk=chunk, score=score)


@pytest.mark.asyncio
async def test_grounded_answer_maps_evidence_ids_to_retrieval_hits() -> None:
    hits = [
        make_hit(chunk_id=1, page=2, score=0.91, text="Dataset evidence."),
        make_hit(chunk_id=2, page=7, score=0.83, text="Limitation evidence."),
    ]
    llm = FakeLLMProvider(
        '{"answer":"The limitation is documented.","citations":["C2"],'
        '"insufficient_evidence":false}'
    )
    service = RAGService(FakeRetrievalService(hits))  # type: ignore[arg-type]

    result = await service.answer(
        None,  # type: ignore[arg-type]
        document_id="doc-1",
        query="What is the limitation?",
        top_k=5,
        min_score=0.0,
        embedding_provider=FakeEmbeddingProvider(),  # type: ignore[arg-type]
        llm_provider=llm,  # type: ignore[arg-type]
    )

    assert result.refused is False
    assert result.answer == "The limitation is documented."
    assert [item.evidence_id for item in result.citations] == ["C2"]
    assert result.citations[0].hit.chunk.pdf_page_number == 7
    assert "[C1] PDF page 2" in llm.messages[1].content
    assert "[C2] PDF page 7" in llm.messages[1].content


@pytest.mark.asyncio
async def test_follow_up_uses_prior_turn_only_to_resolve_context() -> None:
    retrieval = FakeRetrievalService([
        make_hit(chunk_id=1, page=4, score=0.9, text="The dataset has 100 examples.")
    ])
    llm = FakeLLMProvider(
        '{"answer":"It has 100 examples.","citations":["C1"],'
        '"insufficient_evidence":false}'
    )
    result = await RAGService(retrieval).answer(  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        document_id="doc-1",
        query="How many examples does it have?",
        top_k=5,
        min_score=0.0,
        embedding_provider=FakeEmbeddingProvider(),  # type: ignore[arg-type]
        llm_provider=llm,  # type: ignore[arg-type]
        prior_turns=[RAGPriorTurn(query="Which dataset is used?", answer="Dataset A is used.")],
    )

    assert "Which dataset is used?" in retrieval.last_query
    assert "How many examples does it have?" in retrieval.last_query
    assert "Conversation history (not evidence)" in llm.messages[1].content
    assert "Dataset A is used." in llm.messages[1].content
    assert [item.evidence_id for item in result.citations] == ["C1"]


@pytest.mark.asyncio
async def test_unknown_or_missing_citations_are_rejected() -> None:
    hits = [make_hit(chunk_id=1, page=2, score=0.91, text="Evidence.")]
    service = RAGService(FakeRetrievalService(hits))  # type: ignore[arg-type]

    for response in (
        '{"answer":"Unsupported.","citations":["C9"],'
        '"insufficient_evidence":false}',
        '{"answer":"Uncited.","citations":[],"insufficient_evidence":false}',
    ):
        with pytest.raises(RAGResponseError):
            await service.answer(
                None,  # type: ignore[arg-type]
                document_id="doc-1",
                query="Question",
                top_k=5,
                min_score=0.0,
                embedding_provider=FakeEmbeddingProvider(),  # type: ignore[arg-type]
                llm_provider=FakeLLMProvider(response),  # type: ignore[arg-type]
            )


@pytest.mark.asyncio
async def test_no_retrieval_hits_refuses_without_calling_llm() -> None:
    llm = FakeLLMProvider("should not be used")
    service = RAGService(FakeRetrievalService([]))  # type: ignore[arg-type]

    result = await service.answer(
        None,  # type: ignore[arg-type]
        document_id="doc-1",
        query="Question",
        top_k=5,
        min_score=0.0,
        embedding_provider=FakeEmbeddingProvider(),  # type: ignore[arg-type]
        llm_provider=llm,  # type: ignore[arg-type]
    )

    assert result.refused is True
    assert result.answer == REFUSAL_ANSWER
    assert result.citations == []
    assert llm.calls == 0


def test_markdown_wrapped_json_is_accepted() -> None:
    evidence = RAGService(FakeRetrievalService([]))._build_evidence(  # type: ignore[arg-type]
        [make_hit(chunk_id=1, page=3, score=0.9, text="Evidence")]
    )

    answer, refused, citations = RAGService._parse_response(
        '```json\n{"answer":"Grounded","citations":["C1"],'
        '"insufficient_evidence":false}\n```',
        evidence,
    )

    assert answer == "Grounded"
    assert refused is False
    assert citations == ["C1"]


def test_inline_evidence_ids_are_validated_and_added_to_citations() -> None:
    evidence = RAGService(FakeRetrievalService([]))._build_evidence(  # type: ignore[arg-type]
        [make_hit(chunk_id=1, page=3, score=0.9, text="Evidence")]
    )

    answer, refused, citations = RAGService._parse_response(
        '{"answer":"The available detail is limited (C1).","citations":[],'
        '"insufficient_evidence":true}',
        evidence,
    )

    assert answer == "The available detail is limited (C1)."
    assert refused is True
    assert citations == ["C1"]
