from fastapi import Depends, Header, Request

from app.core.config import Settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.models.schemas import UserProfile, UserRole
from app.repositories.base import Repository
from app.services.ai.engine import AISupportEngine
from app.services.auth_service import AuthService
from app.services.integrations.uipath_provider import UiPathOrchestratorProvider
from app.services.ticket_service import TicketService


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_repo(request: Request) -> Repository:
    return request.app.state.repo


def get_ai_engine(request: Request) -> AISupportEngine:
    return request.app.state.ai_engine


def get_uipath_provider(request: Request) -> UiPathOrchestratorProvider:
    return request.app.state.uipath_provider


def get_auth_service(
    settings: Settings = Depends(get_settings_dep),
    repo: Repository = Depends(get_repo),
) -> AuthService:
    return AuthService(settings=settings, repo=repo)


def get_ticket_service(
    request: Request,
    repo: Repository = Depends(get_repo),
    ai_engine: AISupportEngine = Depends(get_ai_engine),
) -> TicketService:
    return TicketService(
        repo=repo,
        ai_engine=ai_engine,
        messaging_provider=request.app.state.messaging_provider,
        execution_provider=request.app.state.execution_provider,
    )


async def get_current_user(
    authorization: str | None = Header(default=None),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserProfile:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthorizedError("Missing Bearer token.")
    token = authorization.split(" ", 1)[1].strip()
    return await auth_service.authenticate_token(token)


async def require_staff(current_user: UserProfile = Depends(get_current_user)) -> UserProfile:
    if current_user.role not in (UserRole.ADMIN, UserRole.AGENT):
        raise ForbiddenError("Admin or agent role required.")
    return current_user
