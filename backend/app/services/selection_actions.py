import math
import re
import unicodedata
from bisect import bisect_left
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
    # A long browser selection that spans both columns of a two-column page also
    # collects the figure axis labels, because the PDF.js text layer follows the
    # content stream instead of the visual reading order.  Those labels are still on
    # the page, only in a different order, so long selections are also accepted when
    # almost every selected word occurs somewhere on the page.
    vocabulary_min_tokens = 40
    vocabulary_min_ratio = 0.95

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
        if cls._is_dense_subsequence(compact_selection, compact_page):
            return True

        # PDF.js and PyMuPDF do not always expose the same text-item boundaries.
        # In particular, a browser selection can contain a few omitted/duplicated
        # glyphs around a column break even though most of the selected sentence is
        # on this page.  Verify a long ordered token sequence as a page-local
        # fallback; this still rejects short, ambiguous selections and unrelated
        # pages instead of accepting arbitrary text.
        if cls._is_ordered_token_match(normalized_selection, normalized_page):
            return True
        return cls._is_page_vocabulary_match(normalized_selection, normalized_page)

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

    @classmethod
    def _is_ordered_token_match(cls, selection: str, page_text: str) -> bool:
        """Verify a page-local token sequence across PDF parser layout differences.

        PyMuPDF and PDF.js group text items differently. On a two-column page
        PyMuPDF can merge the left column, the right column and figure labels into
        the same visual line, so a clean browser selection of one column is only an
        ordered subsequence of the stored page text: extra page tokens are
        interleaved between the selected tokens. Match the selected tokens in order
        while bounding how far they may span on the page, which still rejects text
        taken from another page.
        """
        selection_tokens = re.findall(r"[\w]+", selection, flags=re.UNICODE)
        page_tokens = re.findall(r"[\w]+", page_text, flags=re.UNICODE)
        if len(selection_tokens) < 6 or sum(len(token) for token in selection_tokens) < 24:
            return False

        page_positions: dict[str, list[int]] = {}
        for index, token in enumerate(page_tokens):
            page_positions.setdefault(token, []).append(index)

        # Try a few interior anchors as well. A selection can start at a PDF.js
        # span whose first glyph is absent from the PyMuPDF text extraction.
        for selection_offset in range(min(4, len(selection_tokens) - 5)):
            remaining = selection_tokens[selection_offset:]
            required_matches = max(6, math.ceil(len(remaining) * 0.78))
            max_span = len(remaining) * 4 + 24
            for start in page_positions.get(remaining[0], [])[:512]:
                page_index = start
                matched = 0
                for token in remaining:
                    positions = page_positions.get(token)
                    if not positions:
                        continue
                    position = bisect_left(positions, page_index)
                    if position >= len(positions):
                        continue
                    matched += 1
                    page_index = positions[position] + 1
                    if page_index - start > max_span:
                        break
                if matched >= required_matches:
                    return True
        return False

    @classmethod
    def _is_page_vocabulary_match(cls, selection: str, page_text: str) -> bool:
        """Accept a long selection whose words all come from this page.

        A browser selection that crosses a column boundary or a figure picks up
        text items that the page stores in a different order, so ordered matching
        cannot confirm it.  Coverage of the selected words is order independent and
        still rejects text taken from another page, because unrelated pages do not
        share almost their entire vocabulary.  The token floor keeps this fallback
        away from short and ambiguous selections.
        """
        selection_tokens = re.findall(r"[\w]+", selection, flags=re.UNICODE)
        if len(selection_tokens) < cls.vocabulary_min_tokens:
            return False
        page_vocabulary = set(re.findall(r"[\w]+", page_text, flags=re.UNICODE))
        matched = sum(token in page_vocabulary for token in selection_tokens)
        return matched / len(selection_tokens) >= cls.vocabulary_min_ratio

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
