import re
from dataclasses import dataclass

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db.models import Chunk, Page


@dataclass(frozen=True)
class ChunkPiece:
    text: str
    char_start: int
    char_end: int


class PageAwareChunker:
    """Split text inside page boundaries while preferring natural separators."""

    separators = ("\n\n", "\n", "。", "！", "？", ". ", "! ", "? ", "；", "; ")

    def __init__(
        self,
        *,
        max_chars: int = 1200,
        overlap_chars: int = 200,
        min_chars: int = 80,
    ) -> None:
        if max_chars < 2:
            raise ValueError("max_chars must be at least 2")
        if overlap_chars < 0 or overlap_chars >= max_chars:
            raise ValueError("overlap_chars must be between 0 and max_chars - 1")
        if min_chars < 1 or min_chars > max_chars:
            raise ValueError("min_chars must be between 1 and max_chars")
        self.max_chars = max_chars
        self.overlap_chars = overlap_chars
        self.min_chars = min_chars

    def split(self, text: str) -> list[ChunkPiece]:
        if not text or not text.strip():
            return []

        pieces: list[ChunkPiece] = []
        text_length = len(text)
        start = self._skip_whitespace(text, 0)

        while start < text_length:
            hard_end = min(start + self.max_chars, text_length)
            end = self._preferred_end(text, start, hard_end)
            content_end = end
            while content_end > start and text[content_end - 1].isspace():
                content_end -= 1

            if content_end > start:
                pieces.append(
                    ChunkPiece(
                        text=text[start:content_end],
                        char_start=start,
                        char_end=content_end,
                    )
                )

            if end >= text_length:
                break

            next_start = max(end - self.overlap_chars, start + 1)
            start = self._skip_whitespace(text, next_start)

        return pieces

    def _preferred_end(self, text: str, start: int, hard_end: int) -> int:
        if hard_end >= len(text):
            return len(text)

        minimum_end = min(start + self.min_chars, hard_end)
        candidates: list[int] = []
        for separator in self.separators:
            position = text.rfind(separator, minimum_end, hard_end)
            if position >= minimum_end:
                candidates.append(position + len(separator))
        return max(candidates, default=hard_end)

    @staticmethod
    def _skip_whitespace(text: str, position: int) -> int:
        match = re.compile(r"\s*").match(text, position)
        return match.end() if match else position


class ChunkingService:
    def __init__(self, chunker: PageAwareChunker) -> None:
        self.chunker = chunker

    def build_models(self, document_id: str, pages: list[Page]) -> list[Chunk]:
        chunks: list[Chunk] = []
        chunk_index = 0
        for page in sorted(pages, key=lambda item: item.pdf_page_number):
            if not page.has_text:
                continue
            if page.id is None:
                raise ValueError("Page must be persisted before chunks are created")
            for piece in self.chunker.split(page.text):
                chunks.append(
                    Chunk(
                        document_id=document_id,
                        page_id=page.id,
                        chunk_index=chunk_index,
                        pdf_page_number=page.pdf_page_number,
                        text=piece.text,
                        char_start=piece.char_start,
                        char_end=piece.char_end,
                        char_count=len(piece.text),
                    )
                )
                chunk_index += 1
        return chunks

    def rebuild(
        self, session: Session, *, document_id: str, pages: list[Page]
    ) -> list[Chunk]:
        session.execute(delete(Chunk).where(Chunk.document_id == document_id))
        chunks = self.build_models(document_id, pages)
        session.add_all(chunks)
        session.commit()
        return chunks
