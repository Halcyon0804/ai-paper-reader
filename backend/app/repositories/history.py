from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import InteractionHistory
from app.schemas.rag import RAGAnswerResponse
from app.schemas.selection_actions import SelectionActionResponse


def save_response(
    session: Session,
    *,
    document_id: str,
    kind: str,
    response: RAGAnswerResponse | SelectionActionResponse,
) -> InteractionHistory:
    entry = InteractionHistory(
        document_id=document_id,
        kind=kind,
        payload_json=response.model_dump_json(),
    )
    session.add(entry)
    session.commit()
    session.refresh(entry)
    return entry


def list_entries(
    session: Session, *, document_id: str, limit: int
) -> tuple[list[InteractionHistory], int]:
    where = InteractionHistory.document_id == document_id
    total = session.scalar(
        select(func.count()).select_from(InteractionHistory).where(where)
    ) or 0
    entries = list(
        session.scalars(
            select(InteractionHistory)
            .where(where)
            .order_by(InteractionHistory.created_at.desc(), InteractionHistory.id.desc())
            .limit(limit)
        )
    )
    return entries, total


def get_rag_context_entries(
    session: Session, *, document_id: str, ids: list[int]
) -> list[InteractionHistory] | None:
    unique_ids = list(dict.fromkeys(ids))
    if not unique_ids:
        return []
    entries = list(session.scalars(
        select(InteractionHistory).where(
            InteractionHistory.document_id == document_id,
            InteractionHistory.kind == "rag",
            InteractionHistory.id.in_(unique_ids),
        )
    ))
    by_id = {entry.id: entry for entry in entries}
    if len(by_id) != len(unique_ids):
        return None
    return [by_id[entry_id] for entry_id in unique_ids]
