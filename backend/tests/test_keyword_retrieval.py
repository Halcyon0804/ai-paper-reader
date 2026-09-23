from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import Base
from app.db.models import Chunk, Document, Page
from app.errors import DocumentHasNoChunksError, VectorIndexNotReadyError
from app.providers.errors import ProviderUnavailableError
from app.services.keyword_retrieval import KeywordRetrievalService

CHUNKS = [
    "We evaluate the detector on the RDD2022 road damage dataset and report mAP.",
    "The training schedule uses AdamW with a cosine learning rate decay.",
    "Limitations: the model is sensitive to night-time illumination changes.",
]


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    engine = create_engine(f"sqlite:///{(tmp_path / 'keyword.db').as_posix()}")
    testing_session = sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    Base.metadata.create_all(engine)
    with testing_session() as active:
        active.add(
            Document(
                id="doc-1",
                filename="doc-1.pdf",
                original_filename="paper.pdf",
                title="Road damage detection",
                file_path="papers/doc-1.pdf",
                file_size_bytes=1024,
                sha256="0" * 64,
                page_count=len(CHUNKS),
                text_page_count=len(CHUNKS),
                parse_status="parsed",
            )
        )
        active.flush()
        for index, text in enumerate(CHUNKS):
            page = Page(
                document_id="doc-1",
                pdf_page_number=index + 1,
                text=text,
                has_text=True,
                char_count=len(text),
            )
            active.add(page)
            active.flush()
            active.add(
                Chunk(
                    document_id="doc-1",
                    page_id=page.id,
                    chunk_index=index,
                    pdf_page_number=index + 1,
                    text=text,
                    char_start=0,
                    char_end=len(text),
                    char_count=len(text),
                )
            )
        active.commit()
        yield active
    engine.dispose()


def test_keyword_search_ranks_the_matching_chunk_first(session: Session) -> None:
    service = KeywordRetrievalService()

    hits = service.search(session, document_id="doc-1", query="road damage dataset", top_k=2)

    assert len(hits) == 1
    assert hits[0].chunk.chunk_index == 0
    assert hits[0].score > 0


def test_keyword_search_handles_chinese_queries(session: Session) -> None:
    page = Page(
        document_id="doc-1",
        pdf_page_number=9,
        text="本文在道路缺陷数据集上评估了检测器的夜间鲁棒性。",
        has_text=True,
        char_count=24,
    )
    session.add(page)
    session.flush()
    session.add(
        Chunk(
            document_id="doc-1",
            page_id=page.id,
            chunk_index=9,
            pdf_page_number=9,
            text="本文在道路缺陷数据集上评估了检测器的夜间鲁棒性。",
            char_start=0,
            char_end=24,
            char_count=24,
        )
    )
    session.commit()

    hits = KeywordRetrievalService().search(session, document_id="doc-1", query="夜间鲁棒性", top_k=1)

    assert hits and hits[0].chunk.chunk_index == 9


def test_keyword_search_requires_chunks(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{(tmp_path / 'empty.db').as_posix()}")
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    with testing_session() as empty_session:
        with pytest.raises(DocumentHasNoChunksError):
            KeywordRetrievalService().search(
                empty_session, document_id="missing", query="anything", top_k=3
            )
    engine.dispose()


class FailingRetrievalService:
    """Stands in for a vector index that cannot be used at all."""

    async def search(self, *_args, **_kwargs):
        raise ProviderUnavailableError("Ollama service is unavailable.")


@pytest.mark.asyncio
async def test_rag_falls_back_to_keywords_and_reports_the_mode() -> None:
    from app.services.rag import RAGService

    class KeywordStub:
        def search(self, *_args, **_kwargs):
            return []

    service = RAGService(
        FailingRetrievalService(),  # type: ignore[arg-type]
        fallback_service=KeywordStub(),  # type: ignore[arg-type]
    )

    result = await service.answer(
        None,  # type: ignore[arg-type]
        document_id="doc-1",
        query="What dataset is used?",
        top_k=5,
        min_score=0.0,
        embedding_provider=None,  # type: ignore[arg-type]
        llm_provider=None,  # type: ignore[arg-type]
    )

    assert result.retrieval_mode == "keyword"
    assert result.refused is True


@pytest.mark.asyncio
async def test_rag_raises_when_no_fallback_is_configured() -> None:
    from app.services.rag import RAGService

    class StaleIndexService:
        async def search(self, *_args, **_kwargs):
            raise VectorIndexNotReadyError("Build the index first.")

    service = RAGService(StaleIndexService())  # type: ignore[arg-type]

    with pytest.raises(VectorIndexNotReadyError):
        await service.answer(
            None,  # type: ignore[arg-type]
            document_id="doc-1",
            query="What dataset is used?",
            top_k=5,
            min_score=0.0,
            embedding_provider=None,  # type: ignore[arg-type]
            llm_provider=None,  # type: ignore[arg-type]
        )
