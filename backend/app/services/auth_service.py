import httpx

from app.core.config import Settings
from app.core.exceptions import ConflictError, ExternalServiceError, UnauthorizedError
from app.core.security import (
    create_local_jwt,
    decode_local_jwt,
    decode_supabase_jwt,
    hash_password,
    verify_password,
)
from app.models.schemas import AuthResponse, LoginRequest, RegisterRequest, UserProfile, UserRole
from app.repositories.base import Repository


class AuthService:
    """Handles customer/admin registration, login, and token verification."""

    def __init__(self, settings: Settings, repo: Repository) -> None:
        self.settings = settings
        self.repo = repo

    async def register(self, payload: RegisterRequest) -> AuthResponse:
        if self.settings.auth_mode == "supabase":
            return await self._register_supabase(payload)

        existing = self.repo.get_user_by_email(payload.email)
        if existing:
            raise ConflictError("An account with this email already exists.", code="EMAIL_EXISTS")

        user = self.repo.create_user(
            email=payload.email,
            full_name=payload.full_name,
            company=payload.company,
            role=UserRole.CUSTOMER,
            password_hash=hash_password(payload.password),
        )
        token = create_local_jwt(user.id, user.email, user.role.value, self.settings)
        return AuthResponse(access_token=token, auth_mode="local", user=user)

    async def login(self, payload: LoginRequest) -> AuthResponse:
        if self.settings.auth_mode == "supabase":
            return await self._login_supabase(payload)

        row = self.repo.get_user_by_email(payload.email)
        if not row or not row.get("password_hash") or not verify_password(payload.password, row["password_hash"]):
            raise UnauthorizedError("Invalid email or password.")

        user = self.repo.get_user_by_id(row["id"])
        if not user:
            raise UnauthorizedError("User profile not found.")
        token = create_local_jwt(user.id, user.email, user.role.value, self.settings)
        return AuthResponse(access_token=token, auth_mode="local", user=user)

    async def authenticate_token(self, token: str) -> UserProfile:
        if self.settings.auth_mode == "supabase":
            return await self._authenticate_supabase_token(token)

        claims = decode_local_jwt(token, self.settings)
        user_id = claims.get("sub")
        if not user_id:
            raise UnauthorizedError("Token missing subject.")
        user = self.repo.get_user_by_id(user_id)
        if not user:
            raise UnauthorizedError("Authenticated user no longer exists.")
        return user

    async def _register_supabase(self, payload: RegisterRequest) -> AuthResponse:
        if not self.settings.is_supabase_auth_configured:
            raise ExternalServiceError("Supabase Auth is not configured in environment variables.")

        url = self.settings.supabase_url.rstrip("/") + "/auth/v1/signup"
        headers = {
            "apikey": self.settings.supabase_anon_key,
            "Content-Type": "application/json",
        }
        body = {
            "email": payload.email,
            "password": payload.password,
            "data": {
                "full_name": payload.full_name,
                "company": payload.company,
                "role": UserRole.CUSTOMER.value,
            },
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, headers=headers, json=body)
                data = resp.json()
                if resp.status_code >= 400:
                    msg = data.get("msg") or data.get("error_description") or "Registration failed."
                    raise ConflictError(msg, code="SUPABASE_SIGNUP_ERROR")
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"Supabase Auth error: {exc}") from exc

        supa_user = data.get("user") or {}
        access_token = data.get("access_token") or ""
        uid = supa_user.get("id")
        profile = self.repo.get_user_by_id(uid) if uid else None
        if not profile and uid:
            profile = self.repo.create_user(
                user_id=uid,
                email=payload.email,
                full_name=payload.full_name,
                company=payload.company,
                role=UserRole.CUSTOMER,
            )
        if not profile:
            raise ExternalServiceError("User created in Supabase Auth, but profile could not be loaded.")

        return AuthResponse(access_token=access_token, auth_mode="supabase", user=profile)

    async def _login_supabase(self, payload: LoginRequest) -> AuthResponse:
        if not self.settings.is_supabase_auth_configured:
            raise ExternalServiceError("Supabase Auth is not configured in environment variables.")

        url = self.settings.supabase_url.rstrip("/") + "/auth/v1/token?grant_type=password"
        headers = {
            "apikey": self.settings.supabase_anon_key,
            "Content-Type": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    url,
                    headers=headers,
                    json={"email": payload.email, "password": payload.password},
                )
                data = resp.json()
                if resp.status_code >= 400:
                    raise UnauthorizedError(data.get("error_description") or "Invalid email or password.")
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"Supabase Auth error: {exc}") from exc

        supa_user = data.get("user") or {}
        uid = supa_user.get("id")
        profile = self.repo.get_user_by_id(uid) if uid else None
        if not profile:
            raise UnauthorizedError("Supabase user profile not found.")
        return AuthResponse(access_token=data["access_token"], auth_mode="supabase", user=profile)

    async def _authenticate_supabase_token(self, token: str) -> UserProfile:
        if self.settings.supabase_jwt_secret:
            claims = decode_supabase_jwt(token, self.settings)
            uid = claims.get("sub")
        else:
            if not self.settings.is_supabase_auth_configured:
                raise UnauthorizedError("Supabase Auth is not configured.")
            url = self.settings.supabase_url.rstrip("/") + "/auth/v1/user"
            headers = {
                "apikey": self.settings.supabase_anon_key,
                "Authorization": f"Bearer {token}",
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(url, headers=headers)
                if resp.status_code >= 400:
                    raise UnauthorizedError("Invalid or expired Supabase token.")
                uid = resp.json().get("id")

        if not uid:
            raise UnauthorizedError("Token missing subject.")
        profile = self.repo.get_user_by_id(uid)
        if not profile:
            raise UnauthorizedError("User profile not found.")
        return profile
