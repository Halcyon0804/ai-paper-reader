from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document, Page
from app.errors import ChunkNotFoundError, DocumentNotFoundError


def list_documents(
    session: Session, *, offset: int, limit: int
) -> tuple[list[Document], int]:
    total = session.scalar(select(func.count()).select_from(Document)) or 0
    documents = list(
        session.scalars(
            select(Document)
            .order_by(Document.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
    )
    return documents, total


def get_document(session: Session, document_id: str) -> Document:
    document = session.get(Document, document_id)
    if document is None:
        raise DocumentNotFoundError()
    return document


def list_pages(
    session: Session, document_id: str, *, offset: int, limit: int
) -> tuple[list[Page], int]:
    get_document(session, document_id)
    page_filter = Page.document_id == document_id
    total = session.scalar(
        select(func.count()).select_from(Page).where(page_filter)
    ) or 0
    pages = list(
        session.scalars(
            select(Page)
            .where(page_filter)
            .order_by(Page.pdf_page_number)
            .offset(offset)
            .limit(limit)
        )
    )
    return pages, total


def get_page(session: Session, document_id: str, page_number: int) -> Page:
    get_document(session, document_id)
    page = session.scalar(
        select(Page).where(
            Page.document_id == document_id,
            Page.pdf_page_number == page_number,
        )
    )
    if page is None:
        raise DocumentNotFoundError("The requested document page was not found.")
    return page


def list_chunks(
    session: Session, document_id: str, *, offset: int, limit: int
) -> tuple[list[Chunk], int]:
    get_document(session, document_id)
    chunk_filter = Chunk.document_id == document_id
    total = session.scalar(
        select(func.count()).select_from(Chunk).where(chunk_filter)
    ) or 0
    chunks = list(
        session.scalars(
            select(Chunk)
            .where(chunk_filter)
            .order_by(Chunk.chunk_index)
            .offset(offset)
            .limit(limit)
        )
    )
    return chunks, total


def get_chunk(session: Session, document_id: str, chunk_index: int) -> Chunk:
    get_document(session, document_id)
    chunk = session.scalar(
        select(Chunk).where(
            Chunk.document_id == document_id,
            Chunk.chunk_index == chunk_index,
        )
    )
    if chunk is None:
        raise ChunkNotFoundError()
    return chunk


def get_document_pages_for_chunking(
    session: Session, document_id: str
) -> list[Page]:
    get_document(session, document_id)
    return list(
        session.scalars(
            select(Page)
            .where(Page.document_id == document_id)
            .order_by(Page.pdf_page_number)
        )
    )
