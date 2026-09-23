from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db.models import NOTE_DEFAULT_COLOR

NoteColor = Literal["amber", "rose", "sky", "mint", "violet"]


class NoteInput(BaseModel):
    content: str = Field(min_length=1, max_length=10000)
    pdf_page_number: int | None = Field(default=None, ge=1)
    #: Selected PDF text the note is anchored to; kept so the reader can jump
    #: back and highlight the exact passage.
    quote: str | None = Field(default=None, max_length=12000)
    color: NoteColor = NOTE_DEFAULT_COLOR
    pinned: bool = False


class NoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: str
    pdf_page_number: int | None
    content: str
    quote: str | None = None
    color: str = NOTE_DEFAULT_COLOR
    pinned: bool = False
    created_at: datetime
    updated_at: datetime


class NoteListResponse(BaseModel):
    items: list[NoteResponse]
    total: int
