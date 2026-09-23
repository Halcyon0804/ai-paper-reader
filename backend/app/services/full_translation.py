"""Whole-paper translation, streamed page by page.

Translating a full paper is a long job — minutes, not seconds — so it is driven
by a streaming endpoint rather than a single request: the reader sees each page
appear as it is finished and can close the window without losing what is already
translated. Pages are the unit of work because a page is also the unit a reader
recognises, which keeps progress reporting honest.
"""

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass

from app.db.models import Page
from app.providers.llm.base import LLMProvider
from app.providers.types import ChatMessage

# A full page of prose is a few thousand characters; longer blocks make a local
# model slow and more likely to drop the tail of the passage.
MAX_BLOCK_CHARS = 2600

# Pages that failed to extract any text are skipped instead of being sent empty.
MIN_PAGE_CHARS = 40

_SENTENCE_END = re.compile(r"(?<=[.!?。！？；;])\s+|\n{2,}")

SYSTEM_PROMPT = (
    "You are a professional academic translator working into Simplified "
    "Chinese. Translate the supplied paper text faithfully and readably. "
    "Requirements: keep paragraphs in the same order; translate formulae "
    "explanations but keep the formulae symbols, numbers, units, citation "
    "markers such as [12], figure and table references, and author names "
    "unchanged; do not add explanations, notes, headings or commentary; do not "
    "summarise or omit anything. Return only the translation of the text you "
    "were given."
)


@dataclass(frozen=True)
class TranslationBlock:
    """One model call: a slice of a page that fits comfortably in one request."""

    pdf_page_number: int
    text: str


class FullTranslationService:
    def __init__(self, *, max_block_chars: int = MAX_BLOCK_CHARS) -> None:
        if max_block_chars < 200:
            raise ValueError("max_block_chars must be at least 200")
        self.max_block_chars = max_block_chars

    def blocks(self, pages: list[Page]) -> list[TranslationBlock]:
        """Split the paper into page-sized blocks, in reading order."""
        blocks: list[TranslationBlock] = []
        for page in sorted(pages, key=lambda item: item.pdf_page_number):
            text = page.text.strip()
            if len(text) < MIN_PAGE_CHARS:
                continue
            for part in self._split(text):
                blocks.append(
                    TranslationBlock(pdf_page_number=page.pdf_page_number, text=part)
                )
        return blocks

    def _split(self, text: str) -> list[str]:
        if len(text) <= self.max_block_chars:
            return [text]

        parts: list[str] = []
        current = ""
        for piece in _SENTENCE_END.split(text):
            candidate = piece.strip()
            if not candidate:
                continue
            if current and len(current) + len(candidate) + 1 > self.max_block_chars:
                parts.append(current)
                current = candidate
            else:
                current = f"{current} {candidate}".strip()
        if current:
            parts.append(current)

        # A single sentence longer than the limit (a wall of maths, say) is cut
        # on character boundaries so no text is silently dropped.
        bounded: list[str] = []
        for part in parts:
            if len(part) <= self.max_block_chars:
                bounded.append(part)
                continue
            for start in range(0, len(part), self.max_block_chars):
                bounded.append(part[start : start + self.max_block_chars])
        return bounded

    async def stream_block(
        self,
        block: TranslationBlock,
        *,
        provider: LLMProvider,
    ) -> AsyncIterator[str]:
        messages = [
            ChatMessage(role="system", content=SYSTEM_PROMPT),
            ChatMessage(
                role="user",
                content=(
                    f"PDF page {block.pdf_page_number}. "
                    f"Translate into Simplified Chinese:\n\n{block.text}"
                ),
            ),
        ]
        async for chunk in provider.stream_chat(messages):
            if chunk:
                yield chunk
