import re
import unicodedata
from collections.abc import AsyncIterator

from app.db.models import Page
from app.errors import SelectionActionResponseError, SelectionSourceMismatchError
from app.providers.llm.base import LLMProvider
from app.providers.types import ChatMessage
from app.schemas.selection_actions import SelectionAction


ACTION_INSTRUCTIONS: dict[SelectionAction, str] = {
    "translate": (
        "Translate the selected academic text into accurate, natural Simplified "
        "Chinese. Preserve technical terms, formulas, citation markers, numbers, "
        "and qualifiers. Return only the translation."
    ),
    "explain": (
        "Explain the selected academic text in clear Simplified Chinese for a "
        "university or research reader. Use only the selected text, and explicitly "
        "note any ambiguity instead of inventing missing context."
    ),
    "summarize": (
        "Summarize the selected academic text concisely in Simplified Chinese. "
        "Keep the central claim, method, and limitations that are actually present. "
        "Do not add outside facts."
    ),
}


class SelectionActionService:
    async def run(
        self,
        *,
        page: Page,
        action: SelectionAction,
        text: str,
        llm_provider: LLMProvider,
    ) -> str:
        source_text, messages = self.prepare(
            page=page,
            action=action,
            text=text,
        )

        result = (await llm_provider.chat(messages)).strip()
        if not result:
            raise SelectionActionResponseError()
        return result

    async def stream(
        self,
        *,
        page: Page,
        action: SelectionAction,
        text: str,
        llm_provider: LLMProvider,
    ) -> AsyncIterator[str]:
        _, messages = self.prepare(page=page, action=action, text=text)
        has_content = False
        async for chunk in llm_provider.stream_chat(messages):
            if chunk:
                has_content = True
                yield chunk
        if not has_content:
            raise SelectionActionResponseError()

    def prepare(
        self,
        *,
        page: Page,
        action: SelectionAction,
        text: str,
    ) -> tuple[str, list[ChatMessage]]:
        source_text = self._clean_selection(text)
        if not self._is_verified_source(source_text, page.text):
            raise SelectionSourceMismatchError()
        return source_text, self._messages(
            action=action,
            source_text=source_text,
            pdf_page_number=page.pdf_page_number,
        )

    @staticmethod
    def _clean_selection(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()

    @classmethod
    def _is_verified_source(cls, selection: str, page_text: str) -> bool:
        if not selection:
            return False
        normalized_selection = cls._normalize_for_match(selection)
        normalized_page = cls._normalize_for_match(page_text)
        if normalized_selection in normalized_page:
            return True
        if cls._dehyphenate(normalized_selection) in cls._dehyphenate(normalized_page):
            return True

        compact_selection = cls._compact_for_match(normalized_selection)
        compact_page = cls._compact_for_match(normalized_page)
        if len(compact_selection) < 12:
            return False
        if compact_selection in compact_page:
            return True
        return cls._is_dense_subsequence(compact_selection, compact_page)

    @staticmethod
    def _normalize_for_match(text: str) -> str:
        normalized = unicodedata.normalize("NFKC", text).replace("\u00ad", "")
        return re.sub(r"\s+", " ", normalized).strip().casefold()

    @staticmethod
    def _dehyphenate(text: str) -> str:
        return re.sub(r"(?<=\w)-\s+(?=\w)", "", text)

    @staticmethod
    def _compact_for_match(text: str) -> str:
        return "".join(character for character in text if character.isalnum())

    @staticmethod
    def _is_dense_subsequence(selection: str, page_text: str) -> bool:
        """Allow sparse page-layout artifacts while preserving ordered source text."""
        anchor_length = min(12, len(selection))
        anchor = selection[:anchor_length]
        max_noise = min(32, max(4, len(selection) // 12))
        start = page_text.find(anchor)

        while start >= 0:
            selection_index = 0
            page_index = start
            noise = 0
            while selection_index < len(selection) and page_index < len(page_text):
                if selection[selection_index] == page_text[page_index]:
                    selection_index += 1
                else:
                    noise += 1
                    if noise > max_noise:
                        break
                page_index += 1
            if selection_index == len(selection):
                return True
            start = page_text.find(anchor, start + 1)
        return False

    @staticmethod
    def _messages(
        *,
        action: SelectionAction,
        source_text: str,
        pdf_page_number: int,
    ) -> list[ChatMessage]:
        system_prompt = (
            "You are a careful academic paper assistant. Follow the requested "
            "selection action using only the supplied source text. Never claim the "
            "source says something that is not present. "
            + ACTION_INSTRUCTIONS[action]
        )
        user_prompt = (
            f"Selection action: {action}\n"
            f"Verified PDF page: {pdf_page_number}\n\n"
            f"Selected source text:\n{source_text}"
        )
        return [
            ChatMessage(role="system", content=system_prompt),
            ChatMessage(role="user", content=user_prompt),
        ]
