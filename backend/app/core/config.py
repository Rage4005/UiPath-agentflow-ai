from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings loaded strictly from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AgentFlow AI"
    app_env: str = "development"
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Storage & Auth Modes
    storage_mode: Literal["local", "supabase"] = "local"
    auth_mode: Literal["local", "supabase"] = "local"

    # Local SQLite & Dev JWT (only used in local mode)
    local_sqlite_path: str = str(BACKEND_DIR / "data" / "agentflow_dev.db")
    local_jwt_secret: str = Field(default="dev-only-ephemeral-secret-override-in-env")
    local_jwt_expires_minutes: int = 480

    # Supabase Configuration
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""

    # Provider-Independent AI Engine
    ai_provider: Literal["heuristic", "openai_compatible"] = "heuristic"
    ai_api_key: str = ""
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = "gpt-4o-mini"
    ai_timeout_seconds: int = 20

    # Messaging & External Execution Integrations (explicitly unconfigured by default)
    messaging_provider: Literal["none", "webhook"] = "none"
    messaging_webhook_url: str = ""
    execution_provider: Literal["none", "webhook", "uipath"] = "none"
    execution_webhook_url: str = ""

    # UiPath Automation Cloud Orchestrator (backend-only secrets)
    uipath_base_url: str = "https://cloud.uipath.com"
    uipath_organization_name: str = ""
    uipath_tenant_name: str = ""
    uipath_client_id: str = ""
    uipath_client_secret: str = ""
    uipath_folder_key: str = ""
    uipath_scope: str = "OR.Execution OR.Jobs"
    uipath_runtime_type: str = "Serverless"
    uipath_default_process_name: str = "AgentFlow_TicketProcessor"
    uipath_order_lookup_process_name: str = "AgentFlow_OrderStatusLookup.process.RPA.Workflow"
    uipath_timeout_seconds: int = 15

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_supabase_storage_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def is_supabase_auth_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_anon_key)

    @property
    def missing_uipath_fields(self) -> list[str]:
        required = {
            "UIPATH_BASE_URL": self.uipath_base_url,
            "UIPATH_ORGANIZATION_NAME": self.uipath_organization_name,
            "UIPATH_TENANT_NAME": self.uipath_tenant_name,
            "UIPATH_CLIENT_ID": self.uipath_client_id,
            "UIPATH_CLIENT_SECRET": self.uipath_client_secret,
            "UIPATH_FOLDER_KEY": self.uipath_folder_key,
        }
        return [key for key, value in required.items() if not str(value).strip()]

    @property
    def is_uipath_configured(self) -> bool:
        return len(self.missing_uipath_fields) == 0


@lru_cache
def get_settings() -> Settings:
    return Settings()
