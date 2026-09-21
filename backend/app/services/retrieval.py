import hashlib
import math
import struct
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import Chunk, ChunkEmbedding
from app.errors import (
    DocumentHasNoChunksError,
    VectorIndexError,
    VectorIndexNotReadyError,
)
from app.providers.embedding.base import EmbeddingProvider
from app.providers.errors import ProviderError, ProviderResponseError


@dataclass(frozen=True)
class RetrievalHit:
    chunk: Chunk
    score: float


@dataclass(frozen=True)
class VectorIndexResult:
    document_id: str
    provider: str
    model: str
    dimensions: int
    indexed_chunks: int


@dataclass(frozen=True)
class VectorIndexStatus:
    document_id: str
    provider: str
    model: str
    dimensions: int | None
    total_chunks: int
    indexed_chunks: int
    ready: bool


class RetrievalService:
    def __init__(
        self,
        *,
        batch_size: int = 16,
        query_instruction: str = "",
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        self.batch_size = batch_size
        self.query_instruction = query_instruction.strip()

    async def index_document(
        self,
        session: Session,
        *,
        document_id: str,
        provider: EmbeddingProvider,
    ) -> VectorIndexResult:
        chunks = self._get_chunks(session, document_id)
        if not chunks:
            raise DocumentHasNoChunksError()

        expected_dimensions: int | None = None
        indexed_chunks = 0
        try:
            session.execute(
                delete(ChunkEmbedding).where(
                    ChunkEmbedding.document_id == document_id
                )
            )
            for start in range(0, len(chunks), self.batch_size):
                batch = chunks[start : start + self.batch_size]
                vectors = await provider.embed_documents(
                    [chunk.text for chunk in batch]
                )
                if len(vectors) != len(batch):
                    raise ProviderResponseError(
                        "The embedding provider returned an unexpected vector count."
                    )

                records: list[ChunkEmbedding] = []
                for chunk, vector in zip(batch, vectors, strict=True):
                    dimensions, vector_norm, packed = self._prepare_vector(vector)
                    if expected_dimensions is None:
                        expected_dimensions = dimensions
                    elif dimensions != expected_dimensions:
                        raise ProviderResponseError(
                            "The embedding provider returned inconsistent dimensions."
                        )
                    records.append(
                        ChunkEmbedding(
                            chunk_id=chunk.id,
                            document_id=document_id,
                            provider=provider.provider_name,
                            model=provider.model,
                            dimensions=dimensions,
                            vector=packed,
                            vector_norm=vector_norm,
                            content_sha256=self._content_hash(chunk.text),
                        )
                    )
                session.add_all(records)
                indexed_chunks += len(records)

            session.commit()
        except ProviderError:
            session.rollback()
            raise
        except (SQLAlchemyError, ValueError, struct.error) as exc:
            session.rollback()
            raise VectorIndexError() from exc

        return VectorIndexResult(
            document_id=document_id,
            provider=provider.provider_name,
            model=provider.model,
            dimensions=expected_dimensions or 0,
            indexed_chunks=indexed_chunks,
        )

    def index_status(
        self,
        session: Session,
        *,
        document_id: str,
        provider: EmbeddingProvider,
    ) -> VectorIndexStatus:
        total_chunks = session.scalar(
            select(func.count())
            .select_from(Chunk)
            .where(Chunk.document_id == document_id)
        ) or 0
        indexed_chunks = session.scalar(
            select(func.count())
            .select_from(ChunkEmbedding)
            .where(ChunkEmbedding.document_id == document_id)
        ) or 0
        metadata = session.execute(
            select(
                ChunkEmbedding.provider,
                ChunkEmbedding.model,
                ChunkEmbedding.dimensions,
            )
            .where(ChunkEmbedding.document_id == document_id)
            .limit(1)
        ).first()
        dimensions = metadata.dimensions if metadata else None
        matches_provider = bool(
            metadata
            and metadata.provider == provider.provider_name
            and metadata.model == provider.model
        )
        ready = total_chunks > 0 and indexed_chunks == total_chunks and matches_provider
        return VectorIndexStatus(
            document_id=document_id,
            provider=provider.provider_name,
            model=provider.model,
            dimensions=dimensions,
            total_chunks=total_chunks,
            indexed_chunks=indexed_chunks,
            ready=ready,
        )

    async def search(
        self,
        session: Session,
        *,
        document_id: str,
        query: str,
        top_k: int,
        min_score: float,
        provider: EmbeddingProvider,
    ) -> list[RetrievalHit]:
        rows = session.execute(
            select(Chunk, ChunkEmbedding)
            .join(ChunkEmbedding, ChunkEmbedding.chunk_id == Chunk.id)
            .where(Chunk.document_id == document_id)
            .order_by(Chunk.chunk_index)
        ).all()
        if not rows:
            raise VectorIndexNotReadyError(
                "Build the document vector index before searching."
            )

        metadata = rows[0][1]
        if metadata.provider != provider.provider_name or metadata.model != provider.model:
            raise VectorIndexNotReadyError(
                "The vector index was built with a different embedding model; rebuild it."
            )
        if any(
            embedding.provider != metadata.provider
            or embedding.model != metadata.model
            or embedding.dimensions != metadata.dimensions
            or embedding.content_sha256 != self._content_hash(chunk.text)
            for chunk, embedding in rows
        ):
            raise VectorIndexNotReadyError("The vector index metadata is inconsistent.")

        query_vector = await provider.embed_text(self.prepare_query(query))
        query_dimensions, query_norm, _packed = self._prepare_vector(query_vector)
        if query_dimensions != metadata.dimensions:
            raise ProviderResponseError(
                "The query embedding dimensions do not match the document index."
            )

        hits: list[RetrievalHit] = []
        for chunk, embedding in rows:
            vector = self._unpack_vector(embedding.vector, embedding.dimensions)
            score = self._cosine_similarity(
                query_vector,
                vector,
                query_norm=query_norm,
                document_norm=embedding.vector_norm,
            )
            if score >= min_score:
                hits.append(RetrievalHit(chunk=chunk, score=score))
        hits.sort(key=lambda hit: (-hit.score, hit.chunk.chunk_index))
        return hits[:top_k]

    @staticmethod
    def _get_chunks(session: Session, document_id: str) -> list[Chunk]:
        return list(
            session.scalars(
                select(Chunk)
                .where(Chunk.document_id == document_id)
                .order_by(Chunk.chunk_index)
            )
        )

    @staticmethod
    def _prepare_vector(vector: list[float]) -> tuple[int, float, bytes]:
        if not vector or any(
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            for value in vector
        ):
            raise ProviderResponseError(
                "The embedding provider returned an invalid vector."
            )
        normalized = [float(value) for value in vector]
        vector_norm = math.sqrt(sum(value * value for value in normalized))
        if vector_norm == 0:
            raise ProviderResponseError(
                "The embedding provider returned a zero-length vector."
            )
        return (
            len(normalized),
            vector_norm,
            struct.pack(f"<{len(normalized)}f", *normalized),
        )

    @staticmethod
    def _unpack_vector(value: bytes, dimensions: int) -> list[float]:
        expected_size = dimensions * 4
        if dimensions < 1 or len(value) != expected_size:
            raise VectorIndexNotReadyError("The stored vector index is corrupted.")
        return list(struct.unpack(f"<{dimensions}f", value))

    @staticmethod
    def _cosine_similarity(
        query: list[float],
        document: list[float],
        *,
        query_norm: float,
        document_norm: float,
    ) -> float:
        if len(query) != len(document) or document_norm <= 0:
            raise VectorIndexNotReadyError("The stored vector index is inconsistent.")
        dot_product = sum(
            float(query_value) * document_value
            for query_value, document_value in zip(query, document, strict=True)
        )
        return max(-1.0, min(1.0, dot_product / (query_norm * document_norm)))

    @staticmethod
    def _content_hash(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def prepare_query(self, query: str) -> str:
        normalized_query = query.strip()
        if not self.query_instruction or normalized_query.startswith("Instruct:"):
            return normalized_query
        return f"Instruct: {self.query_instruction}\nQuery: {normalized_query}"
