"""Keyword retrieval, used when no embedding model is available.

Building the vector index needs a local embedding model (Ollama). A reader who
has not installed one is otherwise left with a dead "Ask" button, which looks
like a broken app. The parsed chunks are already in the database, so a lexical
search over them answers the same questions with less recall but no extra
dependency — and it makes the failure mode visible instead of silent.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Chunk
from app.errors import DocumentHasNoChunksError
from app.services.retrieval import RetrievalHit

_TOKEN_PATTERN = re.compile(r"[\w]+", flags=re.UNICODE)

# Chinese and Japanese have no word spacing, so single characters carry the
# signal; for those queries character bigrams are used instead of words.
_CJK_PATTERN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff]")

# A chunk that merely mentions one common word should not outrank a chunk that
# discusses the topic, so repeated occurrences saturate.
_TF_SATURATION = 4


@dataclass(frozen=True)
class KeywordMatch:
    chunk_id: int
    score: float


class KeywordRetrievalService:
    def __init__(self, *, max_chunks: int = 600) -> None:
        if max_chunks < 1:
            raise ValueError("max_chunks must be at least 1")
        self.max_chunks = max_chunks

    def search(
        self,
        session: Session,
        *,
        document_id: str,
        query: str,
        top_k: int,
    ) -> list[RetrievalHit]:
        chunks = list(
            session.scalars(
                select(Chunk)
                .where(Chunk.document_id == document_id)
                .order_by(Chunk.chunk_index)
                .limit(self.max_chunks)
            )
        )
        if not chunks:
            raise DocumentHasNoChunksError()

        terms = self._query_terms(query)
        if not terms:
            return []

        # Inverse document frequency: a term occurring in every chunk (a generic
        # word like "method") says almost nothing about relevance.
        document_frequencies = Counter()
        chunk_terms: list[Counter[str]] = []
        for chunk in chunks:
            counts = self._count_terms(chunk.text)
            chunk_terms.append(counts)
            document_frequencies.update(counts.keys())

        total = len(chunks)
        idf = {
            term: math.log((total + 1) / (frequency + 0.5))
            for term, frequency in document_frequencies.items()
        }

        hits: list[RetrievalHit] = []
        for chunk, counts in zip(chunks, chunk_terms, strict=True):
            score = 0.0
            for term in terms:
                frequency = counts.get(term, 0)
                if frequency == 0:
                    continue
                score += idf.get(term, 0.0) * min(frequency, _TF_SATURATION)
            if score <= 0:
                continue
            # Longer chunks match more terms by chance, so damp by length.
            hits.append(
                RetrievalHit(
                    chunk=chunk,
                    score=score / math.sqrt(max(1, len(chunk.text)) / 600),
                )
            )

        hits.sort(key=lambda hit: (-hit.score, hit.chunk.chunk_index))
        return hits[:top_k]

    def _query_terms(self, query: str) -> list[str]:
        if _CJK_PATTERN.search(query):
            return self._cjk_terms(query)
        return self._latin_terms(query)

    @staticmethod
    def _latin_terms(query: str) -> list[str]:
        terms = [
            term.lower()
            for term in _TOKEN_PATTERN.findall(query)
            if len(term) > 1
        ]
        return list(dict.fromkeys(terms))

    @staticmethod
    def _cjk_terms(query: str) -> list[str]:
        characters = "".join(_TOKEN_PATTERN.findall(query)).lower()
        if not characters:
            return []
        if len(characters) == 1:
            return [characters]
        # Unigrams keep single-character concepts recallable; bigrams give the
        # two-character words that carry most of the meaning.
        terms = list(characters)
        terms.extend(
            characters[index : index + 2]
            for index in range(len(characters) - 1)
        )
        return list(dict.fromkeys(terms))

    def _count_terms(self, text: str) -> Counter[str]:
        if _CJK_PATTERN.search(text):
            return Counter(self._cjk_terms(text))
        return Counter(self._latin_terms(text))
