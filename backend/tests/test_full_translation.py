import json
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.routes.full_translation import get_full_translation_service
from app.api.routes.selection_actions import get_active_translation_provider
from app.db.database import Base, get_db
from app.db.models import Document, Page
from app.main import app
from app.providers.llm.base import LLMProvider
from app.providers.types import ChatMessage, ProviderHealth
from app.services.full_translation import FullTranslationService

PAGE_TEXTS = {
    1: "This paper presents a road damage detector. It is trained on RDD2022.",
    2: "The ablation study shows that the proposed loss improves the recall. More detail follows here.",
}


class FakeTranslationProvider(LLMProvider):
    provider_name = "fake_translation"
    model = "fake-4b"

    def __init__(self) -> None:
        self.calls = 0

    async def chat(self, _messages: list[ChatMessage]) -> str:
        return "译文"

    async def stream_chat(
        self, _messages: list[ChatMessage]
    ) -> AsyncIterator[str]:
        self.calls += 1
        for token in ("译", "文", "。"):
            yield token

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(True, "ready")


@pytest.fixture
def provider() -> FakeTranslationProvider:
    return FakeTranslationProvider()


@pytest_asyncio.fixture
async def translation_client(
    tmp_path: Path, provider: FakeTranslationProvider
) -> AsyncIterator[httpx.AsyncClient]:
    test_engine = create_engine(f"sqlite:///{(tmp_path / 'translation.db').as_posix()}")
    testing_session = sessionmaker(
        bind=test_engine, autoflush=False, expire_on_commit=False
    )
    Base.metadata.create_all(test_engine)
    with testing_session() as seed:
        seed.add(
            Document(
                id="doc-1",
                filename="doc-1.pdf",
                original_filename="paper.pdf",
                title="Road damage detection",
                file_path="papers/doc-1.pdf",
                file_size_bytes=1024,
                sha256="0" * 64,
                page_count=len(PAGE_TEXTS),
                text_page_count=len(PAGE_TEXTS),
                parse_status="parsed",
            )
        )
        seed.flush()
        for number, text in PAGE_TEXTS.items():
            seed.add(
                Page(
                    document_id="doc-1",
                    pdf_page_number=number,
                    text=text,
                    has_text=True,
                    char_count=len(text),
                )
            )
        seed.commit()

    def override_db() -> Iterator[Session]:
        with testing_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_active_translation_provider] = lambda: provider
    app.dependency_overrides[get_full_translation_service] = lambda: FullTranslationService()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client

    app.dependency_overrides.clear()
    test_engine.dispose()


def parse_events(body: str) -> list[dict]:
    return [
        json.loads(frame.removeprefix("data: ").strip())
        for frame in body.split("\n\n")
        if frame.strip()
    ]


def test_blocks_follow_reading_order_and_skip_empty_pages() -> None:
    pages = [
        Page(document_id="doc-1", pdf_page_number=1, text=PAGE_TEXTS[1], has_text=True, char_count=1),
        Page(document_id="doc-1", pdf_page_number=2, text="  ", has_text=False, char_count=0),
        Page(document_id="doc-1", pdf_page_number=3, text=PAGE_TEXTS[2], has_text=True, char_count=1),
    ]

    blocks = FullTranslationService().blocks(pages)

    assert [block.pdf_page_number for block in blocks] == [1, 3]
    assert blocks[0].text == PAGE_TEXTS[1]


def test_long_pages_are_split_without_losing_text() -> None:
    sentence = "The detector generalises across illumination conditions. "
    text = sentence * 120
    page = Page(document_id="doc-1", pdf_page_number=1, text=text, has_text=True, char_count=len(text))

    blocks = FullTranslationService(max_block_chars=600).blocks([page])

    assert len(blocks) > 1
    assert all(len(block.text) <= 600 for block in blocks)
    joined = " ".join(block.text for block in blocks)
    for word in sentence.split():
        assert word in joined


@pytest.mark.asyncio
async def test_stream_reports_every_page_in_order(
    translation_client: httpx.AsyncClient, provider: FakeTranslationProvider
) -> None:
    response = await translation_client.post(
        "/api/documents/doc-1/full-translation/stream", json={}
    )

    assert response.status_code == 200
    events = parse_events(response.text)
    types = [event["type"] for event in events]

    assert types[0] == "plan"
    assert events[0]["total_pages"] == 2
    assert events[0]["provider"] == "fake_translation"
    assert types[-1] == "done"
    assert events[-1]["translated_pages"] == 2

    page_events = [event for event in events if event["type"] == "page_done"]
    assert [event["pdf_page_number"] for event in page_events] == [1, 2]
    assert page_events[0]["text"] == "译文。"
    assert provider.calls == 2


@pytest.mark.asyncio
async def test_stream_can_be_limited_to_a_page_window(
    translation_client: httpx.AsyncClient,
) -> None:
    response = await translation_client.post(
        "/api/documents/doc-1/full-translation/stream", json={"start_page": 2, "end_page": 2}
    )

    events = parse_events(response.text)
    page_events = [event for event in events if event["type"] == "page_done"]

    assert [event["pdf_page_number"] for event in page_events] == [2]
    assert events[0]["total_pages"] == 1
