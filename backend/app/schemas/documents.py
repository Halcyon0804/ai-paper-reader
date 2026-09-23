from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    original_filename: str
    title: str
    file_size_bytes: int
    page_count: int
    text_page_count: int
    parse_status: str
    created_at: datetime


class DocumentUploadResponse(BaseModel):
    document: DocumentResponse
    warning: str | None = None


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int


class DocumentRenameInput(BaseModel):
    title: str = Field(min_length=1, max_length=500)


class PageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: str
    pdf_page_number: int
    page_label: str | None
    text: str
    has_text: bool
    char_count: int
    created_at: datetime


class PageListResponse(BaseModel):
    items: list[PageResponse]
    total: int


class ChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: str
    page_id: int
    chunk_index: int
    pdf_page_number: int
    text: str
    char_start: int
    char_end: int
    char_count: int
    created_at: datetime


class ChunkListResponse(BaseModel):
    items: list[ChunkResponse]
    total: int


class ChunkBuildResponse(BaseModel):
    document_id: str
    total: int
