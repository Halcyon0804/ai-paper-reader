import json
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.errors import RAGResponseError, VectorIndexNotReadyError
from app.providers.embedding.base import EmbeddingProvider
from app.providers.errors import ProviderError
from app.providers.llm.base import LLMProvider
from app.providers.types import ChatMessage
from app.services.keyword_retrieval import KeywordRetrievalService
from app.services.retrieval import RetrievalHit, RetrievalService


REFUSAL_ANSWER = "论文证据不足，无法可靠回答这个问题。"


@dataclass(frozen=True)
class RAGEvidence:
    evidence_id: str
    hit: RetrievalHit
    context_text: str


@dataclass(frozen=True)
class RAGAnswerResult:
    answer: str
    refused: bool
    evidence: list[RAGEvidence]
    citations: list[RAGEvidence]
    # "vector" when the embedding index was used, "keyword" when it was not
    # available and the lexical fallback answered instead.
    retrieval_mode: str = "vector"


@dataclass(frozen=True)
class RAGPriorTurn:
    query: str
    answer: str


class RAGService:
    def __init__(
        self,
        retrieval_service: RetrievalService,
        *,
        max_context_chars: int = 12_000,
        fallback_service: KeywordRetrievalService | None = None,
    ) -> None:
        if max_context_chars < 1:
            raise ValueError("max_context_chars must be at least 1")
        self.retrieval_service = retrieval_service
        self.max_context_chars = max_context_chars
        self.fallback_service = fallback_service

    async def answer(
        self,
        session: Session,
        *,
        document_id: str,
        query: str,
        top_k: int,
        min_score: float,
        embedding_provider: EmbeddingProvider,
        llm_provider: LLMProvider,
        prior_turns: list[RAGPriorTurn] | None = None,
    ) -> RAGAnswerResult:
        prior_turns = (prior_turns or [])[-3:]
        retrieval_query = self._retrieval_query(query, prior_turns)
        hits, retrieval_mode = await self._retrieve(
            session,
            document_id=document_id,
            query=retrieval_query,
            top_k=top_k,
            min_score=min_score,
            embedding_provider=embedding_provider,
        )
        evidence = self._build_evidence(hits)
        if not evidence:
            return RAGAnswerResult(
                answer=REFUSAL_ANSWER,
                refused=True,
                evidence=[],
                citations=[],
                retrieval_mode=retrieval_mode,
            )

        raw_response = await llm_provider.chat(self._messages(query, evidence, prior_turns))
        answer, refused, citation_ids = self._parse_response(raw_response, evidence)
        evidence_by_id = {item.evidence_id: item for item in evidence}
        citations = [evidence_by_id[evidence_id] for evidence_id in citation_ids]
        return RAGAnswerResult(
            answer=answer,
            refused=refused,
            evidence=evidence,
            citations=citations,
            retrieval_mode=retrieval_mode,
        )

    async def _retrieve(
        self,
        session: Session,
        *,
        document_id: str,
        query: str,
        top_k: int,
        min_score: float,
        embedding_provider: EmbeddingProvider,
    ) -> tuple[list[RetrievalHit], str]:
        """Vector search, falling back to keyword search when it cannot run.

        A missing or stale vector index — and an embedding service that is not
        installed at all — are expected states on a reader's first run, not
        errors. Answering from the lexical index keeps the paper usable and the
        response says which path was taken.
        """
        try:
            hits = await self.retrieval_service.search(
                session,
                document_id=document_id,
                query=query,
                top_k=top_k,
                min_score=min_score,
                provider=embedding_provider,
            )
            return hits, "vector"
        except (VectorIndexNotReadyError, ProviderError):
            if self.fallback_service is None:
                raise
            hits = self.fallback_service.search(
                session,
                document_id=document_id,
                query=query,
                top_k=top_k,
            )
            return hits, "keyword"

    def _build_evidence(self, hits: list[RetrievalHit]) -> list[RAGEvidence]:
        evidence: list[RAGEvidence] = []
        used_chars = 0
        for index, hit in enumerate(hits, start=1):
            remaining = self.max_context_chars - used_chars
            if remaining <= 0:
                break
            context_text = hit.chunk.text[:remaining]
            if not context_text:
                continue
            evidence.append(
                RAGEvidence(
                    evidence_id=f"C{index}",
                    hit=hit,
                    context_text=context_text,
                )
            )
            used_chars += len(context_text)
        return evidence

    @staticmethod
    def _retrieval_query(query: str, prior_turns: list[RAGPriorTurn]) -> str:
        if not prior_turns:
            return query
        history = "\n".join(
            f"Previous question: {turn.query[:250]}\nPrevious answer topic: {turn.answer[:350]}"
            for turn in prior_turns
        )
        return f"{history}\nCurrent question: {query}"

    @staticmethod
    def _messages(
        query: str, evidence: list[RAGEvidence], prior_turns: list[RAGPriorTurn] | None = None
    ) -> list[ChatMessage]:
        context = "\n\n".join(
            f"[{item.evidence_id}] PDF page {item.hit.chunk.pdf_page_number}\n"
            f"{item.context_text}"
            for item in evidence
        )
        system_prompt = (
            "You are a careful academic paper assistant. Answer only from the supplied "
            "evidence. Conversation history may clarify references in the current question, "
            "but it is not evidence and must not be cited or treated as a source of facts. "
            "Never invent facts, citations, evidence IDs, or page numbers. "
            "Use the same language as the user's question. If the evidence is insufficient, "
            "say so and set insufficient_evidence to true. Return JSON only with this exact "
            "shape: {\"answer\": \"...\", \"citations\": [\"C1\"], "
            "\"insufficient_evidence\": false}. Citations must contain only evidence IDs "
            "that directly support the answer."
        )
        history = "\n\n".join(
            f"Earlier question: {turn.query[:500]}\nEarlier answer: {turn.answer[:800]}"
            for turn in (prior_turns or [])
        )
        history_section = f"Conversation history (not evidence):\n{history}\n\n" if history else ""
        user_prompt = f"{history_section}Question:\n{query}\n\nEvidence:\n{context}"
        return [
            ChatMessage(role="system", content=system_prompt),
            ChatMessage(role="user", content=user_prompt),
        ]

    @staticmethod
    def _parse_response(
        raw_response: str,
        evidence: list[RAGEvidence],
    ) -> tuple[str, bool, list[str]]:
        payload = RAGService._load_json_object(raw_response)
        answer = payload.get("answer")
        citations = payload.get("citations")
        refused = payload.get("insufficient_evidence")
        if (
            not isinstance(answer, str)
            or not answer.strip()
            or not isinstance(citations, list)
            or any(not isinstance(item, str) for item in citations)
            or not isinstance(refused, bool)
        ):
            raise RAGResponseError()

        inline_citation_ids = re.findall(r"\bC\d+\b", answer)
        citation_ids = list(dict.fromkeys([*citations, *inline_citation_ids]))
        allowed_ids = {item.evidence_id for item in evidence}
        if any(evidence_id not in allowed_ids for evidence_id in citation_ids):
            raise RAGResponseError("The language model referenced unknown evidence.")
        if not refused and not citation_ids:
            raise RAGResponseError("The language model answer did not cite evidence.")
        return answer.strip(), refused, citation_ids

    @staticmethod
    def _load_json_object(raw_response: str) -> dict[str, Any]:
        candidate = raw_response.strip()
        if candidate.startswith("```"):
            lines = candidate.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            candidate = "\n".join(lines).strip()
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError as exc:
            raise RAGResponseError() from exc
        if not isinstance(payload, dict):
            raise RAGResponseError()
        return payload
