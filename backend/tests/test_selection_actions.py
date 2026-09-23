from collections.abc import AsyncIterator

import pytest

from app.api.routes.selection_actions import select_action_provider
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


def test_translate_uses_local_provider_and_other_actions_use_primary() -> None:
    primary = FakeLLMProvider("primary")
    translation = FakeLLMProvider("translation")

    assert select_action_provider(
        "translate",
        primary_provider=primary,
        translation_provider=translation,
    ) is translation
    assert select_action_provider(
        "explain",
        primary_provider=primary,
        translation_provider=translation,
    ) is primary
    assert select_action_provider(
        "summarize",
        primary_provider=primary,
        translation_provider=translation,
    ) is primary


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
async def test_selection_match_tolerates_missing_pdfjs_glyphs() -> None:
    page = make_page(
        "This paper presents a practical visual instruction tuning method for large "
        "language models and evaluates it on several multimodal benchmarks."
    )
    llm = FakeLLMProvider("翻译结果")

    # A browser text layer can occasionally omit a glyph at a span/column boundary.
    result = await SelectionActionService().run(
        page=page,
        action="translate",
        text=(
            "This paper presents a practical visual instruction tuning method for "
            "large language models and evaluates on several multimodal benchmarks."
        ),
        llm_provider=llm,
    )

    assert result == "翻译结果"


@pytest.mark.asyncio
async def test_selection_match_tolerates_two_column_page_text() -> None:
    page = make_page(
        "Abstract figure axis labels 20 20 2015 56-layer error 10 10 20-layer\n"
        "Deeper neural networks are more difficult to train. We train test 0 0 1 2 3 4 5 6\n"
        "present a residual learning framework to ease the training iter. 1e4 error residual\n"
        "of networks that are substantially deeper than those used functions with reference\n"
        "previously. We explicitly reformulate the layers as learn- layer input output depth\n"
        "ing residual functions with reference to the layer inputs."
    )
    llm = FakeLLMProvider("翻译结果")

    # A browser selection of one column stays contiguous while the stored page text
    # interleaves the other column and figure labels between the selected tokens.
    result = await SelectionActionService().run(
        page=page,
        action="translate",
        text=(
            "Deeper neural networks are more difficult to train. We present a "
            "residual learning framework to ease the training of networks that are "
            "substantially deeper than those used previously. We explicitly "
            "reformulate the layers as learning residual functions with reference "
            "to the layer inputs."
        ),
        llm_provider=llm,
    )

    assert result == "翻译结果"


@pytest.mark.asyncio
async def test_selection_across_columns_with_figure_labels_is_accepted() -> None:
    page = make_page(
        "Deeper neural networks are more difficult to train. We present a residual "
        "learning framework to ease the training of networks that are substantially "
        "deeper than those used previously. We explicitly reformulate the layers as "
        "learning residual functions with reference to the layer inputs, instead of "
        "learning unreferenced functions. We provide comprehensive empirical "
        "evidence showing that these residual networks are easier to optimize, and "
        "can gain accuracy from considerably increased depth. On the ImageNet "
        "dataset we evaluate residual nets with a depth of up to 152 layers.\n"
        "Figure 1. Training error and test error on CIFAR-10 with 20-layer and "
        "56-layer networks.\n"
        "20\n20\ntraining error (%)\n56-layer\ntest error (%)\n20-layer\n10\n10\n"
        "56-layer\n20-layer\n0\n1\n2\n3\n4\n5\n6\niter. (1e4)\n"
        "greatly benefited from very deep models. Driven by the significance of "
        "depth, a question arises: Is learning better networks as easy as stacking "
        "more layers? An obstacle to answering this question was the notorious "
        "problem of vanishing/exploding gradients, which hamper convergence from "
        "the beginning."
    )
    llm = FakeLLMProvider("翻译结果")

    # The PDF.js text layer follows the content stream, so a selection that crosses
    # the column boundary also collects figure axis labels and orders them before the
    # caption, while the stored page keeps the visual reading order.
    result = await SelectionActionService().run(
        page=page,
        action="translate",
        text=(
            "Deeper neural networks are more difficult to train. We present a "
            "residual learning framework to ease the training of networks that are "
            "substantially deeper than those used previously. We explicitly "
            "reformulate the layers as learning residual functions with reference "
            "to the layer inputs, instead of learning unreferenced functions. We "
            "provide comprehensive empirical evidence showing that these residual "
            "networks are easier to optimize, and can gain accuracy from "
            "considerably increased depth. On the ImageNet dataset we evaluate "
            "residual nets with a depth of up to 152 layers. "
            "0 1 2 3 4 5 6 0 10 20 iter. (1e4) training error (%) 56-layer "
            "0 1 2 3 4 5 6 0 10 20 iter. (1e4) test error (%) 56-layer 20-layer "
            "20-layer "
            "Figure 1. Training error and test error on CIFAR-10 with 20-layer and "
            "56-layer networks. greatly benefited from very deep models. Driven by "
            "the significance of depth, a question arises: Is learning better "
            "networks as easy as stacking more layers? An obstacle to answering "
            "this question was the notorious problem of vanishing/exploding "
            "gradients, which hamper convergence from the beginning."
        ),
        llm_provider=llm,
    )

    assert result == "翻译结果"


@pytest.mark.asyncio
async def test_long_unrelated_selection_is_still_rejected() -> None:
    page = make_page(
        "Residual networks ease the training of substantially deeper networks and "
        "improve image classification accuracy on the ImageNet benchmark."
    )
    llm = FakeLLMProvider("不应被调用")

    with pytest.raises(SelectionSourceMismatchError):
        await SelectionActionService().run(
            page=page,
            action="translate",
            text=(
                "The committee approved the annual budget after a long debate about "
                "public transport funding, housing subsidies, and the timetable for "
                "the new hospital wing, while residents demanded a second hearing "
                "before construction begins."
            ),
            llm_provider=llm,
        )

    assert llm.messages == []


@pytest.mark.asyncio
async def test_long_selection_from_another_page_is_still_rejected() -> None:
    page = make_page(
        "This page discusses residual networks for image classification on the "
        "ImageNet benchmark and reports the training error of deeper models."
    )
    llm = FakeLLMProvider("不应被调用")

    with pytest.raises(SelectionSourceMismatchError):
        await SelectionActionService().run(
            page=page,
            action="translate",
            text=(
                "Variational empowerment has recently emerged as a powerful "
                "intrinsic motivation to drive exploration in universal agents "
                "and it also stabilizes mixture policies in practice."
            ),
            llm_provider=llm,
        )

    assert llm.messages == []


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
