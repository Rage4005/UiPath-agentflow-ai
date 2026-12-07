from fastapi import APIRouter, Depends

from app.api.deps import get_repo, get_settings_dep
from app.core.config import Settings
from app.repositories.base import Repository

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check(
    settings: Settings = Depends(get_settings_dep),
    repo: Repository = Depends(get_repo),
) -> dict[str, object]:
    db_ok = repo.health_check()
    return {
        "status": "ok" if db_ok else "degraded",
        "app": settings.app_name,
        "environment": settings.app_env,
        "storage_mode": settings.storage_mode,
        "auth_mode": settings.auth_mode,
        "ai_provider": settings.ai_provider,
        "messaging_provider": settings.messaging_provider,
        "execution_provider": settings.execution_provider,
        "database_connected": db_ok,
        "uipath_integration": "configured" if settings.is_uipath_configured else "not_configured",
    }
