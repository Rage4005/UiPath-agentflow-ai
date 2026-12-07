from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx

from app.core.config import Settings
from app.models.schemas import MessagingDeliveryStatus


@dataclass
class MessagingDeliveryResult:
    sent: bool
    status: MessagingDeliveryStatus
    detail: str


class MessagingProvider(ABC):
    """Contract for delivering approved customer-facing responses."""

    provider_name: str = "none"

    @abstractmethod
    async def send_customer_message(
        self,
        ticket_id: str,
        ticket_number: str,
        recipient_email: str,
        recipient_name: str,
        subject: str,
        body: str,
    ) -> MessagingDeliveryResult:
        """Attempt outbound delivery and report honest status."""


class UnconfiguredMessagingProvider(MessagingProvider):
    """Explicitly reports that no external messaging integration is configured."""

    provider_name = "none"

    async def send_customer_message(
        self,
        ticket_id: str,
        ticket_number: str,
        recipient_email: str,
        recipient_name: str,
        subject: str,
        body: str,
    ) -> MessagingDeliveryResult:
        return MessagingDeliveryResult(
            sent=False,
            status=MessagingDeliveryStatus.APPROVED_NOT_SENT,
            detail="No external messaging integration is configured. Response approved but not sent.",
        )


class WebhookMessagingProvider(MessagingProvider):
    """Sends approved responses to a configured external messaging webhook."""

    provider_name = "webhook"

    def __init__(self, webhook_url: str, timeout_seconds: int = 10) -> None:
        self.webhook_url = webhook_url
        self.timeout_seconds = timeout_seconds

    async def send_customer_message(
        self,
        ticket_id: str,
        ticket_number: str,
        recipient_email: str,
        recipient_name: str,
        subject: str,
        body: str,
    ) -> MessagingDeliveryResult:
        if not self.webhook_url:
            return MessagingDeliveryResult(
                sent=False,
                status=MessagingDeliveryStatus.FAILED,
                detail="Messaging webhook URL is empty; delivery aborted.",
            )

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    self.webhook_url,
                    json={
                        "ticket_id": ticket_id,
                        "ticket_number": ticket_number,
                        "recipient_email": recipient_email,
                        "recipient_name": recipient_name,
                        "subject": subject,
                        "body": body,
                    },
                )
                resp.raise_for_status()
            return MessagingDeliveryResult(
                sent=True,
                status=MessagingDeliveryStatus.SENT,
                detail=f"Delivered via messaging webhook ({resp.status_code}).",
            )
        except httpx.HTTPError as exc:
            return MessagingDeliveryResult(
                sent=False,
                status=MessagingDeliveryStatus.FAILED,
                detail=f"Messaging integration delivery failed: {exc}",
            )


def build_messaging_provider(settings: Settings) -> MessagingProvider:
    if settings.messaging_provider == "webhook":
        return WebhookMessagingProvider(settings.messaging_webhook_url)
    return UnconfiguredMessagingProvider()
