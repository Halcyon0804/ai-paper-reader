from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.rag import RAGAnswerResponse
from app.schemas.selection_actions import SelectionActionResponse


class HistoryEntryResponse(BaseModel):
    id: int
    document_id: str
    kind: Literal["rag", "selection"]
    created_at: datetime
    response: RAGAnswerResponse | SelectionActionResponse


class HistoryListResponse(BaseModel):
    items: list[HistoryEntryResponse]
    total: int
