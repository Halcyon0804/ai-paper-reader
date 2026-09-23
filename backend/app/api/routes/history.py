import json
from datetime import timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.repositories import documents as document_repository
from app.repositories import history as history_repository
from app.schemas.history import HistoryEntryResponse, HistoryListResponse


router = APIRouter(prefix="/documents", tags=["history"])


@router.get("/{document_id}/history", response_model=HistoryListResponse)
def get_history(
    document_id: str,
    limit: int = Query(default=30, ge=1, le=100),
    session: Session = Depends(get_db),
) -> HistoryListResponse:
    document_repository.get_document(session, document_id)
    entries, total = history_repository.list_entries(
        session, document_id=document_id, limit=limit
    )
    return HistoryListResponse(
        total=total,
        items=[
            HistoryEntryResponse(
                id=entry.id,
                document_id=entry.document_id,
                kind=entry.kind,
                created_at=(
                    entry.created_at.replace(tzinfo=timezone.utc)
                    if entry.created_at.tzinfo is None
                    else entry.created_at
                ),
                response=json.loads(entry.payload_json),
            )
            for entry in entries
        ],
    )
