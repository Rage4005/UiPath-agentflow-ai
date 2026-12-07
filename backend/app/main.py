from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import admin, auth, health, tickets
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.repositories.base import Repository
from app.repositories.sqlite_repo import SqliteRepository
from app.repositories.supabase_repo import SupabaseRepository
from app.services.ai.engine import AISupportEngine
from app.services.integrations.execution import ExternalExecutionProvider, build_execution_provider
from app.services.integrations.messaging import MessagingProvider, build_messaging_provider
from app.services.integrations.uipath_provider import UiPathOrchestratorProvider


def build_repository(settings: Settings) -> Repository:
    if settings.storage_mode == "supabase":
        return SupabaseRepository(settings)
    return SqliteRepository(settings.local_sqlite_path)


def create_app(
    settings_override: Settings | None = None,
    repo_override: Repository | None = None,
    messaging_provider_override: MessagingProvider | None = None,
    execution_provider_override: ExternalExecutionProvider | None = None,
    uipath_provider_override: UiPathOrchestratorProvider | None = None,
) -> FastAPI:
    settings = settings_override or get_settings()
    repo = repo_override or build_repository(settings)
    ai_engine = AISupportEngine(settings=settings)
    messaging_provider = messaging_provider_override or build_messaging_provider(settings)
    execution_provider = execution_provider_override or build_execution_provider(settings)
    if uipath_provider_override is not None:
        uipath_provider = uipath_provider_override
    elif isinstance(execution_provider, UiPathOrchestratorProvider):
        uipath_provider = execution_provider
    else:
        uipath_provider = UiPathOrchestratorProvider(settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.repo.initialize()
        yield

    app = FastAPI(
        title=settings.app_name,
        version="0.3.0",
        description="Enterprise customer support automation platform with AI safety, governance audit trail, and UiPath Orchestrator integration.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.repo = repo
    app.state.ai_engine = ai_engine
    app.state.messaging_provider = messaging_provider
    app.state.execution_provider = execution_provider
    app.state.uipath_provider = uipath_provider

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    app.include_router(health.router, prefix="/api")
    app.include_router(auth.router, prefix="/api")
    app.include_router(tickets.router, prefix="/api")
    app.include_router(admin.router, prefix="/api")

    return app


app = create_app()
