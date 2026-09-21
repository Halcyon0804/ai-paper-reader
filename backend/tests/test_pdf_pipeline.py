from collections.abc import AsyncIterator, Generator
from pathlib import Path

import httpx
import pymupdf
import pytest
import pytest_asyncio
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.routes.documents import get_pdf_service
from app.api.routes.rag import get_active_llm_provider
from app.api.routes.retrieval import get_active_embedding_provider
from app.db.database import Base, get_db
from app.db.models import Document
from app.errors import DocumentStorageError
from app.main import app
from app.providers.embedding.base import EmbeddingProvider
from app.providers.types import ProviderHealth
from app.services.pdf_service import PDFDocumentService, PDFParser


class DemoEmbeddingProvider(EmbeddingProvider):
    provider_name = "demo"
    model = "semantic-test-embedding"

    async def embed_text(self, text: str) -> list[float]:
        return self._vector(text)

    async def embed_documents(self, texts) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(True, "Test embedding provider is available.")

    @staticmethod
    def _vector(text: str) -> list[float]:
        normalized = text.lower()
        if "multilingual" in normalized or "page-aware" in normalized:
            return [0.0, 1.0, 0.0]
        if "retrieval" in normalized or "academic" in normalized:
            return [1.0, 0.0, 0.0]
        return [0.0, 0.0, 1.0]


class DemoLLMProvider:
    provider_name = "demo_llm"
    model = "grounded-test-chat"

    async def chat(self, messages: object) -> str:
        if isinstance(messages, list) and any(
            "Selection action:" in getattr(message, "content", "")
            for message in messages
        ):
            return "该方法使用多语言基准评估页码感知的证据检索。"
        return (
            '{"answer":"The paper evaluates a multilingual benchmark.",'
            '"citations":["C1"],"insufficient_evidence":false}'
        )


def create_text_pdf(
    path: Path, *, texts: list[str], title: str, font_name: str = "helv"
) -> None:
    pdf = pymupdf.open()
    pdf.set_metadata({"title": title})
    for text in texts:
        page = pdf.new_page()
        page.insert_textbox(
            pymupdf.Rect(72, 72, 540, 760),
            text,
            fontsize=11,
            fontname=font_name,
        )
    pdf.save(path)
    pdf.close()


def create_image_only_pdf(path: Path) -> None:
    source = pymupdf.open()
    source_page = source.new_page()
    source_page.insert_text(
        (72, 100), "This text is rasterized and must not be extractable."
    )
    image = source_page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5)).tobytes("png")
    source.close()

    scanned = pymupdf.open()
    page = scanned.new_page()
    page.insert_image(page.rect, stream=image)
    scanned.save(path)
    scanned.close()


@pytest.fixture
def sample_pdfs(tmp_path: Path) -> dict[str, Path]:
    english = tmp_path / "english-paper.pdf"
    chinese = tmp_path / "chinese-paper.pdf"
    scanned = tmp_path / "scanned-paper.pdf"
    create_text_pdf(
        english,
        title="English Retrieval Paper",
        texts=[
            "Abstract. This paper studies retrieval augmented generation for academic reading.",
            "Methods. We evaluate page-aware evidence retrieval using a multilingual benchmark.",
        ],
    )
    create_text_pdf(
        chinese,
        title="中文论文测试",
        texts=["摘要：本文研究面向学术阅读的检索增强生成系统，并保存每一页的来源信息。"],
        font_name="china-s",
    )
    create_image_only_pdf(scanned)
    return {"english": english, "chinese": chinese, "scanned": scanned}


def test_parser_extracts_english_pages(sample_pdfs: dict[str, Path]) -> None:
    parsed = PDFParser().parse(sample_pdfs["english"], fallback_title="fallback")

    assert parsed.title == "English Retrieval Paper"
    assert parsed.page_count == 2
    assert parsed.text_page_count == 2
    assert parsed.parse_status == "parsed"
    assert "retrieval augmented generation" in parsed.pages[0].text
    assert parsed.pages[1].pdf_page_number == 2


def test_parser_preserves_chinese_text(sample_pdfs: dict[str, Path]) -> None:
    parsed = PDFParser().parse(sample_pdfs["chinese"], fallback_title="fallback")

    assert parsed.parse_status == "parsed"
    assert "学术阅读" in parsed.pages[0].text
    assert "来源信息" in parsed.pages[0].text


def test_image_only_pdf_is_marked_as_requiring_ocr(
    sample_pdfs: dict[str, Path],
) -> None:
    parsed = PDFParser().parse(sample_pdfs["scanned"], fallback_title="scan")

    assert parsed.page_count == 1
    assert parsed.text_page_count == 0
    assert parsed.parse_status == "requires_ocr"
    assert parsed.pages[0].has_text is False


def test_document_file_path_must_stay_inside_storage(tmp_path: Path) -> None:
    storage_dir = tmp_path / "papers"
    storage_dir.mkdir()
    outside_path = tmp_path / "outside.pdf"
    outside_path.write_bytes(b"%PDF-1.7\n")
    service = PDFDocumentService(
        storage_dir=storage_dir,
        max_size_bytes=1024,
        min_page_text_chars=20,
    )
    document = Document(file_path=str(outside_path))

    with pytest.raises(DocumentStorageError, match="outside the configured"):
        service.resolve_document_path(document)


@pytest_asyncio.fixture
async def document_client(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    test_engine = create_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    testing_session = sessionmaker(
        bind=test_engine, autoflush=False, expire_on_commit=False
    )
    Base.metadata.create_all(test_engine)
    service = PDFDocumentService(
        storage_dir=tmp_path / "papers",
        max_size_bytes=5 * 1024 * 1024,
        min_page_text_chars=20,
    )

    def override_db() -> Generator[Session, None, None]:
        with testing_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_pdf_service] = lambda: service
    app.dependency_overrides[get_active_embedding_provider] = DemoEmbeddingProvider
    app.dependency_overrides[get_active_llm_provider] = DemoLLMProvider
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client

    app.dependency_overrides.clear()
    test_engine.dispose()


@pytest.mark.asyncio
async def test_upload_and_query_document_pages(
    document_client: httpx.AsyncClient, sample_pdfs: dict[str, Path]
) -> None:
    response = await document_client.post(
        "/api/documents/upload",
        files={
            "file": (
                "paper.pdf",
                sample_pdfs["english"].read_bytes(),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 201
    payload = response.json()
    document = payload["document"]
    assert document["parse_status"] == "parsed"
    assert document["page_count"] == 2
    assert payload["warning"] is None

    document_id = document["id"]
    detail = await document_client.get(f"/api/documents/{document_id}")
    pdf_file = await document_client.get(f"/api/documents/{document_id}/file")
    pages = await document_client.get(f"/api/documents/{document_id}/pages")
    second_page = await document_client.get(
        f"/api/documents/{document_id}/pages/2"
    )
    chunks = await document_client.get(f"/api/documents/{document_id}/chunks")
    first_chunk = await document_client.get(
        f"/api/documents/{document_id}/chunks/0"
    )
    rebuilt = await document_client.post(
        f"/api/documents/{document_id}/chunks/rebuild"
    )
    search_before_index = await document_client.post(
        f"/api/documents/{document_id}/search",
        json={"query": "multilingual benchmark", "top_k": 1},
    )
    indexed = await document_client.post(f"/api/documents/{document_id}/index")
    index_status = await document_client.get(
        f"/api/documents/{document_id}/index/status"
    )
    search = await document_client.post(
        f"/api/documents/{document_id}/search",
        json={"query": "multilingual benchmark", "top_k": 1},
    )
    answer = await document_client.post(
        f"/api/documents/{document_id}/ask",
        json={"query": "What multilingual benchmark is evaluated?", "top_k": 1},
    )
    translation = await document_client.post(
        f"/api/documents/{document_id}/selection-action",
        json={
            "action": "translate",
            "text": "We evaluate page-aware evidence retrieval using a multilingual benchmark.",
            "pdf_page_number": 2,
        },
    )
    invalid_selection = await document_client.post(
        f"/api/documents/{document_id}/selection-action",
        json={
            "action": "summarize",
            "text": "This sentence does not occur in the paper.",
            "pdf_page_number": 2,
        },
    )
    evaluation = await document_client.post(
        f"/api/documents/{document_id}/retrieval/evaluate",
        json={
            "top_k": 1,
            "cases": [
                {"query": "retrieval for academic reading", "expected_page": 1},
                {"query": "multilingual benchmark", "expected_page": 2},
            ],
        },
    )
    benchmark = await document_client.post(
        f"/api/documents/{document_id}/retrieval/benchmark",
        json={
            "k_values": [1, 2],
            "cases": [
                {
                    "query": "retrieval for academic reading",
                    "expected_pages": [1],
                },
                {
                    "query": "multilingual benchmark",
                    "expected_pages": [2],
                },
            ],
        },
    )
    listing = await document_client.get("/api/documents")

    assert detail.status_code == 200
    assert pdf_file.status_code == 200
    assert pdf_file.headers["content-type"] == "application/pdf"
    assert pdf_file.headers["content-disposition"].startswith("inline")
    assert pdf_file.content.startswith(b"%PDF-")
    assert pages.status_code == 200
    assert pages.json()["total"] == 2
    assert "multilingual benchmark" in second_page.json()["text"]
    assert chunks.status_code == 200
    assert chunks.json()["total"] == 2
    assert [item["pdf_page_number"] for item in chunks.json()["items"]] == [1, 2]
    assert first_chunk.status_code == 200
    assert first_chunk.json()["chunk_index"] == 0
    assert rebuilt.status_code == 200
    assert rebuilt.json()["total"] == 2
    assert search_before_index.status_code == 409
    assert indexed.status_code == 200
    assert indexed.json()["indexed_chunks"] == 2
    assert indexed.json()["dimensions"] == 3
    assert index_status.status_code == 200
    assert index_status.json()["ready"] is True
    assert search.status_code == 200
    assert search.json()["hits"][0]["pdf_page_number"] == 2
    assert search.json()["hits"][0]["score"] == pytest.approx(1.0)
    assert answer.status_code == 200
    assert answer.json()["refused"] is False
    assert answer.json()["citations"][0]["pdf_page_number"] == 2
    assert answer.json()["citations"][0]["evidence_id"] == "C1"
    assert answer.json()["llm_model"] == "grounded-test-chat"
    assert translation.status_code == 200
    assert translation.json()["action"] == "translate"
    assert translation.json()["pdf_page_number"] == 2
    assert translation.json()["llm_model"] == "grounded-test-chat"
    assert "多语言基准" in translation.json()["result"]
    assert invalid_selection.status_code == 422
    assert invalid_selection.json()["error"]["code"] == "selection_source_mismatch"
    assert evaluation.status_code == 200
    assert evaluation.json()["recall_at_k"] == 1.0
    assert evaluation.json()["hits"] == 2
    assert benchmark.status_code == 200
    assert "query_instruction" in benchmark.json()
    assert benchmark.json()["mean_reciprocal_rank"] == 1.0
    assert benchmark.json()["metrics"] == [
        {"k": 1, "hits": 2, "hit_rate": 1.0, "macro_recall": 1.0},
        {"k": 2, "hits": 2, "hit_rate": 1.0, "macro_recall": 1.0},
    ]
    assert listing.json()["total"] == 1


@pytest.mark.asyncio
async def test_scanned_upload_returns_ocr_warning(
    document_client: httpx.AsyncClient, sample_pdfs: dict[str, Path]
) -> None:
    response = await document_client.post(
        "/api/documents/upload",
        files={
            "file": (
                "scan.pdf",
                sample_pdfs["scanned"].read_bytes(),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 201
    document = response.json()["document"]
    assert document["parse_status"] == "requires_ocr"
    assert "OCR is not supported yet" in response.json()["warning"]
    chunks = await document_client.get(
        f"/api/documents/{document['id']}/chunks"
    )
    assert chunks.status_code == 200
    assert chunks.json()["total"] == 0
    index_response = await document_client.post(
        f"/api/documents/{document['id']}/index"
    )
    assert index_response.status_code == 422
    assert index_response.json()["error"]["code"] == "document_has_no_chunks"


@pytest.mark.asyncio
async def test_invalid_pdf_is_rejected_without_database_record(
    document_client: httpx.AsyncClient,
) -> None:
    response = await document_client.post(
        "/api/documents/upload",
        files={"file": ("fake.pdf", b"not a pdf", "application/pdf")},
    )
    listing = await document_client.get("/api/documents")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_pdf"
    assert listing.json()["total"] == 0
