from fastapi import APIRouter

from app.api.routes.documents import router as documents_router
from app.api.routes.full_translation import router as full_translation_router
from app.api.routes.health import router as health_router
from app.api.routes.history import router as history_router
from app.api.routes.models import router as models_router
from app.api.routes.notes import router as notes_router
from app.api.routes.rag import router as rag_router
from app.api.routes.retrieval import router as retrieval_router
from app.api.routes.selection_actions import router as selection_actions_router


api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(models_router)
api_router.include_router(documents_router)
api_router.include_router(history_router)
api_router.include_router(notes_router)
api_router.include_router(retrieval_router)
api_router.include_router(rag_router)
api_router.include_router(selection_actions_router)
api_router.include_router(full_translation_router)
