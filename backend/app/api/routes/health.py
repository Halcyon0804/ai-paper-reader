from fastapi import APIRouter

from app.config import settings


router = APIRouter(prefix="/health", tags=["system"])


@router.get("")
async def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.app_env,
    }

