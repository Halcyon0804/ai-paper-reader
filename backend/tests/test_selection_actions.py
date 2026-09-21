from collections.abc import AsyncIterator

import pytest

from app.db.models import Page
from app.errors import SelectionActionResponseError, SelectionSourceMismatchError
from app.providers.types import ChatMessage, ProviderHealth
from app.services.selection_actions import SelectionActionService


class FakeLLMProvider:
    provider_name = "fake_llm"
    model = "fake-chat"

    def __init__(self, response: str) -> None:
        self.response = response
        self.messages: list[ChatMessage] = []

    async def chat(self, messages: list[ChatMessage]) -> str:
        self.messages = messages
        return self.response

    async def stream_chat(
        self, _messages: list[ChatMessage]
    ) -> AsyncIterator[str]:
        if False:
            yield ""

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(True, "ready")


class StreamingFakeLLMProvider(FakeLLMProvider):
    def __init__(self, *chunks: str) -> None:
        super().__init__("")
        self.chunks = chunks

    async def stream_chat(
        self, _messages: list[ChatMessage]
    ) -> AsyncIterator[str]:
        for chunk in self.chunks:
            yield chunk


def make_page(text: str) -> Page:
    return Page(
        id=1,
        document_id="doc-1",
        pdf_page_number=4,
        page_label=None,
        text=text,
        has_text=True,
        char_count=len(text),
    )


@pytest.mark.asyncio
async def test_verified_selection_is_sent_to_requested_action() -> None:
    page = make_page(
        "The proposed method improves retrieval accuracy on a multilingual benchmark."
    )
    llm = FakeLLMProvider("该方法在多语言基准上提升了检索准确率。")

    result = await SelectionActionService().run(
        page=page,
        action="translate",
        text="The proposed method improves retrieval accuracy",
        llm_provider=llm,
    )

    assert result == "该方法在多语言基准上提升了检索准确率。"
    assert "Translate" in llm.messages[0].content
    assert "Verified PDF page: 4" in llm.messages[1].content
    assert "The proposed method" in llm.messages[1].content


@pytest.mark.asyncio
async def test_selection_match_normalizes_whitespace_and_line_hyphenation() -> None:
    page = make_page("A multi-\nlingual benchmark is used for evaluation.")
    llm = FakeLLMProvider("解释结果")

    result = await SelectionActionService().run(
        page=page,
        action="explain",
        text="A multilingual benchmark",
        llm_provider=llm,
    )

    assert result == "解释结果"


@pytest.mark.asyncio
async def test_selection_match_tolerates_pdf_text_layer_spacing() -> None:
    page = make_page(
        "Variational Empowerment—as an intrinsic drive for exploration—is evaluated."
    )
    llm = FakeLLMProvider("翻译结果")

    result = await SelectionActionService().run(
        page=page,
        action="translate",
        text="VariationalEmpowerment — as an intrinsic drive for exploration",
        llm_provider=llm,
    )

    assert result == "翻译结果"


@pytest.mark.asyncio
async def test_selection_match_tolerates_sparse_page_layout_artifacts() -> None:
    page = make_page(
        "paper presents a theoretical framework unifying AIXI—a model of univer-2025\n"
        "sal AI—with Variational Empowerment as an intrinsic drive for exploration. "
        "We build on an existing framework whose terms can be in-Mar terpreted."
    )
    llm = FakeLLMProvider("解释结果")

    result = await SelectionActionService().run(
        page=page,
        action="explain",
        text=(
            "paper presents a theoretical framework unifying AIXI—a model of univer-\n"
            "sal AI—with Variational Empowerment as an intrinsic drive for exploration. "
            "We build on an existing framework whose terms can be in-terpreted."
        ),
        llm_provider=llm,
    )

    assert result == "解释结果"


@pytest.mark.asyncio
async def test_compact_match_is_not_used_for_short_ambiguous_text() -> None:
    page = make_page("The page contains AI X I as separate labels.")
    llm = FakeLLMProvider("不应被调用")

    with pytest.raises(SelectionSourceMismatchError):
        await SelectionActionService().run(
            page=page,
            action="translate",
            text="AIXI",
            llm_provider=llm,
        )

    assert llm.messages == []


@pytest.mark.asyncio
async def test_unverified_selection_is_rejected_before_llm_call() -> None:
    page = make_page("This page contains verified source text.")
    llm = FakeLLMProvider("不应被调用")

    with pytest.raises(SelectionSourceMismatchError):
        await SelectionActionService().run(
            page=page,
            action="summarize",
            text="Fabricated text from another page.",
            llm_provider=llm,
        )

    assert llm.messages == []


@pytest.mark.asyncio
async def test_empty_llm_result_is_rejected() -> None:
    page = make_page("Verified source text.")
    llm = FakeLLMProvider("   ")

    with pytest.raises(SelectionActionResponseError):
        await SelectionActionService().run(
            page=page,
            action="summarize",
            text="Verified source text.",
            llm_provider=llm,
        )


@pytest.mark.asyncio
async def test_verified_selection_can_stream_result_chunks() -> None:
    page = make_page("The proposed method improves retrieval accuracy.")
    llm = StreamingFakeLLMProvider("该方法提升", "了检索准确率。")

    chunks = [
        chunk
        async for chunk in SelectionActionService().stream(
            page=page,
            action="translate",
            text="The proposed method improves retrieval accuracy.",
            llm_provider=llm,
        )
    ]

    assert chunks == ["该方法提升", "了检索准确率。"]
