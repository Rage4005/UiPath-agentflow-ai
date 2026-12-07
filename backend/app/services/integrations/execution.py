from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx

from app.core.config import Settings
from app.models.schemas import ExecutionStatus


@dataclass
class ExecutionDispatchResult:
    status: ExecutionStatus
    provider: str
    result_message: str
    external_job_id: str | None = None
    external_job_key: str | None = None
    release_key: str | None = None
    process_name: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    output_arguments: dict[str, Any] | None = None
    error_details: str | None = None


class ExternalExecutionProvider(ABC):
    """
    Provider-independent automation execution contract designed for
    UiPath Orchestrator / Maestro and external webhook execution.
    """

    provider_name: str = "none"

    @abstractmethod
    async def dispatch(
        self,
        ticket_id: str,
        ticket_number: str,
        category: str,
        action: str,
        approved_response: str | None,
        order_reference: str | None,
        release_key: str | None = None,
        approved_by_email: str | None = None,
    ) -> ExecutionDispatchResult:
        """Dispatch an approved ticket task to an external automation engine."""


class UnconfiguredExecutionProvider(ExternalExecutionProvider):
    """Honest default when UiPath Orchestrator or another execution engine is not connected."""

    provider_name = "none"

    async def dispatch(
        self,
        ticket_id: str,
        ticket_number: str,
        category: str,
        action: str,
        approved_response: str | None,
        order_reference: str | None,
        release_key: str | None = None,
        approved_by_email: str | None = None,
    ) -> ExecutionDispatchResult:
        return ExecutionDispatchResult(
            status=ExecutionStatus.FAILED,
            provider=self.provider_name,
            result_message=(
                "Execution did not run: no external automation provider (e.g., UiPath Orchestrator) "
                "is configured or connected."
            ),
            error_details="External execution provider is not configured.",
        )


class WebhookExecutionProvider(ExternalExecutionProvider):
    """Dispatches approved automation requests to a configured external HTTP execution endpoint."""

    provider_name = "webhook"

    def __init__(self, webhook_url: str, timeout_seconds: int = 15) -> None:
        self.webhook_url = webhook_url
        self.timeout_seconds = timeout_seconds

    async def dispatch(
        self,
        ticket_id: str,
        ticket_number: str,
        category: str,
        action: str,
        approved_response: str | None,
        order_reference: str | None,
        release_key: str | None = None,
        approved_by_email: str | None = None,
    ) -> ExecutionDispatchResult:
        if not self.webhook_url:
            return ExecutionDispatchResult(
                status=ExecutionStatus.FAILED,
                provider=self.provider_name,
                result_message="Execution webhook URL is not configured.",
            )

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    self.webhook_url,
                    json={
                        "ticket_id": ticket_id,
                        "ticket_number": ticket_number,
                        "category": category,
                        "action": action,
                        "approved_response": approved_response,
                        "order_reference": order_reference,
                    },
                )
                resp.raise_for_status()
                body = resp.json() if resp.content else {}
                raw_status = str(body.get("status", "QUEUED")).upper()
                try:
                    mapped_status = ExecutionStatus(raw_status)
                except ValueError:
                    mapped_status = ExecutionStatus.QUEUED
                return ExecutionDispatchResult(
                    status=mapped_status,
                    provider=self.provider_name,
                    result_message=str(body.get("message") or f"Dispatched to external execution endpoint ({resp.status_code})."),
                )
        except httpx.HTTPError as exc:
            return ExecutionDispatchResult(
                status=ExecutionStatus.FAILED,
                provider=self.provider_name,
                result_message=f"External execution dispatch failed: {exc}",
            )


def build_execution_provider(settings: Settings) -> ExternalExecutionProvider:
    if settings.execution_provider == "uipath":
        from app.services.integrations.uipath_provider import UiPathOrchestratorProvider

        return UiPathOrchestratorProvider(settings)
    if settings.execution_provider == "webhook":
        return WebhookExecutionProvider(settings.execution_webhook_url)
    return UnconfiguredExecutionProvider()
