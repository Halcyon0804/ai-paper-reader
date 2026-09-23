from functools import lru_cache

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.db.database import get_db
from app.repositories import documents as document_repository
from app.schemas.documents import (
    ChunkBuildResponse,
    ChunkListResponse,
    ChunkResponse,
    DocumentListResponse,
    DocumentResponse,
    DocumentRenameInput,
    DocumentUploadResponse,
    PageListResponse,
    PageResponse,
)
from app.services.chunking import ChunkingService, PageAwareChunker
from app.services.pdf_service import PDFDocumentService


router = APIRouter(prefix="/documents", tags=["documents"])
OCR_WARNING = (
    "This PDF appears to contain scanned pages. OCR is not supported yet."
)


@lru_cache
def get_pdf_service() -> PDFDocumentService:
    chunker = PageAwareChunker(
        max_chars=settings.chunk_size_chars,
        overlap_chars=settings.chunk_overlap_chars,
        min_chars=settings.chunk_min_chars,
    )
    return PDFDocumentService(
        storage_dir=settings.paper_storage_path,
        max_size_bytes=settings.max_pdf_size_mb * 1024 * 1024,
        min_page_text_chars=settings.min_page_text_chars,
        chunker=chunker,
    )


@lru_cache
def get_chunking_service() -> ChunkingService:
    return ChunkingService(
        PageAwareChunker(
            max_chars=settings.chunk_size_chars,
            overlap_chars=settings.chunk_overlap_chars,
            min_chars=settings.chunk_min_chars,
        )
    )


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    file: UploadFile = File(description="Academic paper in PDF format"),
    session: Session = Depends(get_db),
    service: PDFDocumentService = Depends(get_pdf_service),
) -> DocumentUploadResponse:
    try:
        document = await service.store_upload(file, session)
    finally:
        await file.close()
    warning = OCR_WARNING if document.parse_status == "requires_ocr" else None
    return DocumentUploadResponse(document=document, warning=warning)


@router.get("", response_model=DocumentListResponse)
def get_documents(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_db),
) -> DocumentListResponse:
    documents, total = document_repository.list_documents(
        session, offset=offset, limit=limit
    )
    return DocumentListResponse(items=documents, total=total)


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: str, session: Session = Depends(get_db)
) -> DocumentResponse:
    return document_repository.get_document(session, document_id)


@router.patch("/{document_id}", response_model=DocumentResponse)
def rename_document(
    document_id: str,
    payload: DocumentRenameInput,
    session: Session = Depends(get_db),
) -> DocumentResponse:
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Document title must not be blank.")
    document = document_repository.get_document(session, document_id)
    document.title = title
    session.commit()
    session.refresh(document)
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: str,
    session: Session = Depends(get_db),
    service: PDFDocumentService = Depends(get_pdf_service),
) -> Response:
    document = document_repository.get_document(session, document_id)
    service.delete_document(document, session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{document_id}/file", response_class=FileResponse)
def get_document_file(
    document_id: str,
    session: Session = Depends(get_db),
    service: PDFDocumentService = Depends(get_pdf_service),
) -> FileResponse:
    document = document_repository.get_document(session, document_id)
    path = service.resolve_document_path(document)
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=document.original_filename,
        content_disposition_type="inline",
    )


@router.get("/{document_id}/pages", response_model=PageListResponse)
def get_document_pages(
    document_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_db),
) -> PageListResponse:
    pages, total = document_repository.list_pages(
        session, document_id, offset=offset, limit=limit
    )
    return PageListResponse(items=pages, total=total)


@router.get("/{document_id}/pages/{page_number}", response_model=PageResponse)
def get_document_page(
    document_id: str,
    page_number: int,
    session: Session = Depends(get_db),
) -> PageResponse:
    return document_repository.get_page(session, document_id, page_number)


@router.post("/{document_id}/chunks/rebuild", response_model=ChunkBuildResponse)
def rebuild_document_chunks(
    document_id: str,
    session: Session = Depends(get_db),
    service: ChunkingService = Depends(get_chunking_service),
) -> ChunkBuildResponse:
    pages = document_repository.get_document_pages_for_chunking(session, document_id)
    chunks = service.rebuild(session, document_id=document_id, pages=pages)
    return ChunkBuildResponse(document_id=document_id, total=len(chunks))


@router.get("/{document_id}/chunks", response_model=ChunkListResponse)
def get_document_chunks(
    document_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_db),
) -> ChunkListResponse:
    chunks, total = document_repository.list_chunks(
        session, document_id, offset=offset, limit=limit
    )
    return ChunkListResponse(items=chunks, total=total)


@router.get("/{document_id}/chunks/{chunk_index}", response_model=ChunkResponse)
def get_document_chunk(
    document_id: str,
    chunk_index: int,
    session: Session = Depends(get_db),
) -> ChunkResponse:
    return document_repository.get_chunk(session, document_id, chunk_index)
