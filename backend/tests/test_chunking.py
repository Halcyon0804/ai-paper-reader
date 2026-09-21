import pytest

from app.services.chunking import PageAwareChunker


def test_chunker_keeps_offsets_and_overlap() -> None:
    text = (
        "First paragraph explains retrieval augmented generation. "
        "It contains enough detail for a useful chunk.\n\n"
        "Second paragraph describes page-aware citations. "
        "It must remain discoverable after splitting.\n\n"
        "Third paragraph validates the final section of the source page."
    )
    chunker = PageAwareChunker(max_chars=120, overlap_chars=25, min_chars=50)

    chunks = chunker.split(text)

    assert len(chunks) >= 2
    assert all(len(chunk.text) <= 120 for chunk in chunks)
    assert all(text[chunk.char_start : chunk.char_end] == chunk.text for chunk in chunks)
    assert chunks == sorted(chunks, key=lambda chunk: chunk.char_start)
    assert chunks[1].char_start < chunks[0].char_end
    assert chunks[-1].char_end == len(text)


def test_chunker_supports_chinese_sentence_boundaries() -> None:
    text = (
        "摘要：本文研究智能论文阅读系统，并为每个片段保存准确页码。"
        "方法：系统先解析页面，再按照自然句子边界切分文本。"
        "实验：检索结果能够返回对应证据，并避免伪造引用。"
    )
    chunker = PageAwareChunker(max_chars=45, overlap_chars=8, min_chars=20)

    chunks = chunker.split(text)

    assert len(chunks) >= 2
    assert chunks[0].text.endswith("。")
    assert chunks[-1].char_end == len(text)
    assert "准确页码" in "".join(chunk.text for chunk in chunks)


def test_chunker_returns_no_chunks_for_blank_page() -> None:
    chunker = PageAwareChunker()

    assert chunker.split(" \n\n ") == []


@pytest.mark.parametrize(
    ("max_chars", "overlap_chars", "min_chars"),
    [(1, 0, 1), (100, 100, 20), (100, -1, 20), (100, 10, 101)],
)
def test_chunker_rejects_invalid_configuration(
    max_chars: int, overlap_chars: int, min_chars: int
) -> None:
    with pytest.raises(ValueError):
        PageAwareChunker(
            max_chars=max_chars,
            overlap_chars=overlap_chars,
            min_chars=min_chars,
        )
