from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import Note
from app.repositories import documents as document_repository
from app.schemas.notes import NoteInput, NoteListResponse, NoteResponse


router = APIRouter(prefix="/documents", tags=["notes"])


def _validated_content(value: str) -> str:
    content = value.strip()
    if not content:
        raise HTTPException(status_code=422, detail="Note content must not be blank.")
    return content


def _validated_quote(value: str | None) -> str | None:
    if value is None:
        return None
    quote = value.strip()
    return quote or None


def _validated_page(document_id: str, page_number: int | None, session: Session) -> None:
    if page_number is not None:
        document_repository.get_page(session, document_id, page_number)


def _get_note(session: Session, document_id: str, note_id: int) -> Note:
    note = session.scalar(select(Note).where(Note.id == note_id, Note.document_id == document_id))
    if note is None:
        raise HTTPException(status_code=404, detail="The requested note was not found.")
    return note


@router.get("/{document_id}/notes", response_model=NoteListResponse)
def list_notes(
    document_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_db),
) -> NoteListResponse:
    document_repository.get_document(session, document_id)
    where = Note.document_id == document_id
    total = session.scalar(select(func.count()).select_from(Note).where(where)) or 0
    # Pinned notes float to the top of the reader's note list.
    items = list(session.scalars(
        select(Note)
        .where(where)
        .order_by(Note.pinned.desc(), Note.created_at.desc(), Note.id.desc())
        .limit(limit)
    ))
    return NoteListResponse(items=items, total=total)


@router.post("/{document_id}/notes", response_model=NoteResponse, status_code=status.HTTP_201_CREATED)
def create_note(
    document_id: str,
    payload: NoteInput,
    session: Session = Depends(get_db),
) -> Note:
    document_repository.get_document(session, document_id)
    _validated_page(document_id, payload.pdf_page_number, session)
    note = Note(
        document_id=document_id,
        pdf_page_number=payload.pdf_page_number,
        content=_validated_content(payload.content),
        quote=_validated_quote(payload.quote),
        color=payload.color,
        pinned=payload.pinned,
    )
    session.add(note)
    session.commit()
    session.refresh(note)
    return note


@router.put("/{document_id}/notes/{note_id}", response_model=NoteResponse)
def update_note(
    document_id: str,
    note_id: int,
    payload: NoteInput,
    session: Session = Depends(get_db),
) -> Note:
    document_repository.get_document(session, document_id)
    note = _get_note(session, document_id, note_id)
    _validated_page(document_id, payload.pdf_page_number, session)
    note.content = _validated_content(payload.content)
    note.pdf_page_number = payload.pdf_page_number
    note.quote = _validated_quote(payload.quote)
    note.color = payload.color
    note.pinned = payload.pinned
    session.commit()
    session.refresh(note)
    return note


@router.delete("/{document_id}/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(
    document_id: str,
    note_id: int,
    session: Session = Depends(get_db),
) -> Response:
    document_repository.get_document(session, document_id)
    session.delete(_get_note(session, document_id, note_id))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
