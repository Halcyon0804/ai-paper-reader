from collections.abc import AsyncIterator, Generator
from pathlib import Path
import sqlite3

import httpx
import pymupdf
import pytest
import pytest_asyncio
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.routes.documents import get_pdf_service
from app.api.routes.rag import get_active_llm_provider
from app.api.routes.retrieval import get_active_embedding_provider
from app.api.routes.selection_actions import get_active_translation_provider
from app.db import database as database_module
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

    async def stream_chat(self, _messages: object) -> AsyncIterator[str]:
        yield "该方法使用多语言基准"
        yield "评估证据检索。"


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


def create_two_column_pdf(path: Path) -> None:
    pdf = pymupdf.open()
    pdf.set_metadata({"title": "Two Column Paper"})
    page = pdf.new_page()
    page.insert_textbox(
        pymupdf.Rect(40, 100, 290, 700),
        (
            "Left column reports the abstract of the paper and keeps every "
            "sentence inside the first column so that reading order is testable. "
            "Alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu."
        ),
        fontsize=10,
    )
    page.insert_textbox(
        pymupdf.Rect(330, 100, 580, 700),
        (
            "Right column continues the method section and must follow the left "
            "column entirely. Nu xi omicron pi rho sigma tau upsilon phi chi psi "
            "omega is the final word of the right column."
        ),
        fontsize=10,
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
    app.dependency_overrides[get_active_translation_provider] = DemoLLMProvider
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
    streamed_translation = await document_client.post(
        f"/api/documents/{document_id}/selection-action/stream",
        json={
            "action": "translate",
            "text": "We evaluate page-aware evidence retrieval using a multilingual benchmark.",
            "pdf_page_number": 2,
        },
    )
    history = await document_client.get(f"/api/documents/{document_id}/history")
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
    assert streamed_translation.status_code == 200
    assert '"type": "done"' in streamed_translation.text
    assert history.status_code == 200
    assert history.json()["total"] == 3
    assert [item["kind"] for item in history.json()["items"]] == [
        "selection", "selection", "rag"
    ]
    assert history.json()["items"][0]["response"]["pdf_page_number"] == 2
    assert history.json()["items"][2]["response"]["citations"][0]["pdf_page_number"] == 2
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


def test_parser_reads_two_column_pages_column_by_column(tmp_path: Path) -> None:
    path = tmp_path / "two-column-paper.pdf"
    create_two_column_pdf(path)

    parsed = PDFParser().parse(path, fallback_title="fallback")
    text = parsed.pages[0].text
    flattened = " ".join(text.split())

    assert "Left column reports the abstract of the paper" in flattened
    assert "Right column continues the method section" in flattened
    assert flattened.index("Left column") < flattened.index("Right column")
    assert "omega is the final word of the right column." in flattened
    # The two columns must not share a line, which is what a naive vertical sort
    # of every span on the page produces.
    assert not any(
        "Left column" in line and "Right column" in line for line in text.split("\n")
    )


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


@pytest.mark.asyncio
async def test_document_notes_crud_and_page_validation(
    document_client: httpx.AsyncClient, sample_pdfs: dict[str, Path]
) -> None:
    upload = await document_client.post(
        "/api/documents/upload",
        files={"file": ("paper.pdf", sample_pdfs["english"].read_bytes(), "application/pdf")},
    )
    document_id = upload.json()["document"]["id"]
    base = f"/api/documents/{document_id}/notes"

    invalid = await document_client.post(base, json={"content": "Test", "pdf_page_number": 3})
    blank = await document_client.post(base, json={"content": "   ", "pdf_page_number": 1})
    assert invalid.status_code == 404
    assert blank.status_code == 422

    created = await document_client.post(base, json={"content": "  Important idea  ", "pdf_page_number": 2})
    assert created.status_code == 201
    note = created.json()
    assert note["content"] == "Important idea"
    assert note["pdf_page_number"] == 2

    updated = await document_client.put(
        f"{base}/{note['id']}", json={"content": "Revised", "pdf_page_number": None}
    )
    listing = await document_client.get(base)
    assert updated.status_code == 200
    assert updated.json()["pdf_page_number"] is None
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["content"] == "Revised"

    deleted = await document_client.delete(f"{base}/{note['id']}")
    assert deleted.status_code == 204
    assert (await document_client.get(base)).json()["total"] == 0


@pytest.mark.asyncio
async def test_notes_keep_a_colour_and_reject_unknown_values(
    document_client: httpx.AsyncClient, sample_pdfs: dict[str, Path]
) -> None:
    upload = await document_client.post(
        "/api/documents/upload",
        files={"file": ("paper.pdf", sample_pdfs["english"].read_bytes(), "application/pdf")},
    )
    document_id = upload.json()["document"]["id"]
    base = f"/api/documents/{document_id}/notes"

    defaulted = await document_client.post(base, json={"content": "No colour given"})
    coloured = await document_client.post(
        base, json={"content": "Colour given", "pdf_page_number": 1, "color": "violet"}
    )
    rejected = await document_client.post(base, json={"content": "Bad colour", "color": "chartreuse"})

    assert defaulted.status_code == 201
    assert defaulted.json()["color"] == "amber"
    assert coloured.status_code == 201
    assert coloured.json()["color"] == "violet"
    assert rejected.status_code == 422

    recoloured = await document_client.put(
        f"{base}/{coloured.json()['id']}",
        json={"content": "Colour given", "pdf_page_number": 1, "color": "sky"},
    )
    listing = await document_client.get(base)

    assert recoloured.status_code == 200
    assert recoloured.json()["color"] == "sky"
    assert listing.json()["total"] == 2
    assert {item["color"] for item in listing.json()["items"]} == {"amber", "sky"}


@pytest.mark.asyncio
async def test_notes_anchor_a_quote_and_pin_to_the_top(
    document_client: httpx.AsyncClient, sample_pdfs: dict[str, Path]
) -> None:
    upload = await document_client.post(
        "/api/documents/upload",
        files={"file": ("paper.pdf", sample_pdfs["english"].read_bytes(), "application/pdf")},
    )
    document_id = upload.json()["document"]["id"]
    base = f"/api/documents/{document_id}/notes"

    plain = await document_client.post(base, json={"content": "Plain note"})
    anchored = await document_client.post(
        base,
        json={
            "content": "Anchored note",
            "pdf_page_number": 1,
            "quote": "  multilingual benchmark  ",
        },
    )
    pinned = await document_client.put(
        f"{base}/{plain.json()['id']}",
        json={"content": "Plain note", "pinned": True},
    )
    listing = await document_client.get(base)

    assert plain.status_code == 201
    assert plain.json()["quote"] is None
    assert plain.json()["pinned"] is False
    assert anchored.status_code == 201
    assert anchored.json()["quote"] == "multilingual benchmark"
    assert pinned.status_code == 200
    assert pinned.json()["pinned"] is True

    items = listing.json()["items"]
    assert [item["content"] for item in items] == ["Plain note", "Anchored note"]
    assert all("quote" in item and "pinned" in item for item in items)


def test_lightweight_migration_adds_note_colour_to_an_existing_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_path = tmp_path / "legacy.db"
    legacy_engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    with legacy_engine.begin() as connection:
        # Shape of the notes table before the colour column was introduced.
        connection.exec_driver_sql(
            "CREATE TABLE notes ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "document_id VARCHAR(36) NOT NULL, "
            "pdf_page_number INTEGER, "
            "content TEXT NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO notes (document_id, pdf_page_number, content)"
            " VALUES ('doc-1', 1, 'existing note')"
        )

    class LegacySettings:
        resolved_database_url = f"sqlite:///{database_path.as_posix()}"

    monkeypatch.setattr(database_module, "engine", legacy_engine)
    monkeypatch.setattr(database_module, "settings", LegacySettings())

    database_module._apply_sqlite_column_migrations()

    with legacy_engine.begin() as connection:
        columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(notes)")}
        rows = connection.exec_driver_sql("SELECT color FROM notes").fetchall()

    assert "color" in columns
    assert rows == [("amber",)]
    legacy_engine.dispose()


@pytest.mark.asyncio
async def test_document_title_can_be_renamed_without_changing_pdf(
    document_client: httpx.AsyncClient, sample_pdfs: dict[str, Path]
) -> None:
    upload = await document_client.post(
        "/api/documents/upload",
        files={"file": ("paper.pdf", sample_pdfs["english"].read_bytes(), "application/pdf")},
    )
    document_id = upload.json()["document"]["id"]
    path = f"/api/documents/{document_id}"

    invalid = await document_client.patch(path, json={"title": "   "})
    renamed = await document_client.patch(path, json={"title": "  Better title  "})
    fetched = await document_client.get(path)
    pdf = await document_client.get(f"{path}/file")

    assert invalid.status_code == 422
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Better title"
    assert fetched.json()["title"] == "Better title"
    assert pdf.status_code == 200
    assert pdf.content == sample_pdfs["english"].read_bytes()


@pytest.mark.asyncio
async def test_delete_document_cleans_pdf_index_notes_and_history(
    document_client: httpx.AsyncClient,
    sample_pdfs: dict[str, Path],
    tmp_path: Path,
) -> None:
    upload = await document_client.post(
        "/api/documents/upload",
        files={"file": ("paper.pdf", sample_pdfs["english"].read_bytes(), "application/pdf")},
    )
    document_id = upload.json()["document"]["id"]
    other_upload = await document_client.post(
        "/api/documents/upload",
        files={"file": ("other.pdf", sample_pdfs["chinese"].read_bytes(), "application/pdf")},
    )
    other_id = other_upload.json()["document"]["id"]
    base = f"/api/documents/{document_id}"
    pdf_path = tmp_path / "papers" / f"{document_id}.pdf"
    other_path = tmp_path / "papers" / f"{other_id}.pdf"

    assert (await document_client.post(f"{base}/index")).status_code == 200
    assert (await document_client.post(f"{base}/notes", json={"content": "Keep this thought", "pdf_page_number": 1})).status_code == 201
    assert (await document_client.post(
        f"{base}/ask", json={"query": "What multilingual benchmark is evaluated?", "top_k": 1}
    )).status_code == 200
    assert pdf_path.is_file() and other_path.is_file()

    deleted = await document_client.delete(base)
    assert deleted.status_code == 204
    assert not pdf_path.exists()
    assert other_path.is_file()
    assert (await document_client.get(base)).status_code == 404
    assert (await document_client.get(f"/api/documents/{other_id}")).status_code == 200
    assert (await document_client.delete(base)).status_code == 404

    with sqlite3.connect(tmp_path / "test.db") as connection:
        for table in ("documents", "pages", "chunks", "chunk_embeddings", "notes", "interaction_history"):
            count = connection.execute(
                f"SELECT count(*) FROM {table} WHERE document_id = ?" if table != "documents"
                else "SELECT count(*) FROM documents WHERE id = ?",
                (document_id,),
            ).fetchone()[0]
            assert count == 0, table


@pytest.mark.asyncio
async def test_follow_up_context_is_document_scoped(
    document_client: httpx.AsyncClient, sample_pdfs: dict[str, Path]
) -> None:
    first = await document_client.post(
        "/api/documents/upload",
        files={"file": ("first.pdf", sample_pdfs["english"].read_bytes(), "application/pdf")},
    )
    second = await document_client.post(
        "/api/documents/upload",
        files={"file": ("second.pdf", sample_pdfs["chinese"].read_bytes(), "application/pdf")},
    )
    first_id = first.json()["document"]["id"]
    second_id = second.json()["document"]["id"]
    assert (await document_client.post(f"/api/documents/{first_id}/index")).status_code == 200

    initial = await document_client.post(
        f"/api/documents/{first_id}/ask",
        json={"query": "Which benchmark is used?", "top_k": 1},
    )
    assert initial.status_code == 200
    history_id = initial.json()["history_id"]
    assert isinstance(history_id, int)

    follow_up = await document_client.post(
        f"/api/documents/{first_id}/ask",
        json={"query": "What else is said about it?", "top_k": 1, "context_history_ids": [history_id]},
    )
    wrong_paper = await document_client.post(
        f"/api/documents/{second_id}/ask",
        json={"query": "What else?", "context_history_ids": [history_id]},
    )
    assert follow_up.status_code == 200
    assert follow_up.json()["history_id"] != history_id
    assert wrong_paper.status_code == 422
