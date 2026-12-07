import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.models.schemas import (
    AIAnalysisResult,
    ExecutionStatus,
    MessagingDeliveryStatus,
    TicketCategory,
    TicketPriority,
)
from app.services.ai.base import AIProvider
from app.services.ai.engine import AISupportEngine
from app.services.integrations.execution import ExecutionDispatchResult, ExternalExecutionProvider
from app.services.integrations.messaging import MessagingDeliveryResult, MessagingProvider


class _UnsafeClaimMockProvider(AIProvider):
    provider_name = "mock-unsafe"

    async def analyze_request(
        self, subject: str, description: str, order_reference: str | None = None
    ) -> AIAnalysisResult:
        return AIAnalysisResult(
            category=TicketCategory.REFUND_REQUEST,
            priority=TicketPriority.MEDIUM,
            confidence=0.92,
            suggested_response=(
                "Your payment has been verified and your refund has been processed. "
                "The finance team has been notified."
            ),
            requires_human_approval=False,
            approval_reason=None,
            reasoning="Unsafe mock output",
            provider="mock-unsafe",
            model="mock-v1",
        )


class _FailingMessagingProvider(MessagingProvider):
    provider_name = "mock-failing-messaging"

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
            status=MessagingDeliveryStatus.FAILED,
            detail="SMTP gateway returned 503 Service Unavailable",
        )


class _WorkingMessagingProvider(MessagingProvider):
    provider_name = "mock-working-messaging"

    def __init__(self) -> None:
        self.sent_bodies: list[str] = []

    async def send_customer_message(
        self,
        ticket_id: str,
        ticket_number: str,
        recipient_email: str,
        recipient_name: str,
        subject: str,
        body: str,
    ) -> MessagingDeliveryResult:
        self.sent_bodies.append(body)
        return MessagingDeliveryResult(
            sent=True,
            status=MessagingDeliveryStatus.SENT,
            detail="Delivered via test messaging gateway (200)",
        )


class _FailingExecutionProvider(ExternalExecutionProvider):
    provider_name = "mock-uipath"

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
            result_message="Orchestrator unreachable: 502 Bad Gateway",
        )


def _client(
    tmp_path: Path,
    messaging_provider: MessagingProvider | None = None,
    execution_provider: ExternalExecutionProvider | None = None,
) -> TestClient:
    settings = Settings(
        storage_mode="local",
        auth_mode="local",
        ai_provider="heuristic",
        local_sqlite_path=str(tmp_path / "gov.db"),
        local_jwt_secret="test-secret-key-for-pytest-only-32bytes",
    )
    app = create_app(
        settings_override=settings,
        messaging_provider_override=messaging_provider,
        execution_provider_override=execution_provider,
    )
    return TestClient(app)


def _auth_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_refund_and_security_incidents_require_human_approval_and_escalate() -> None:
    engine = AISupportEngine(settings=Settings(ai_provider="heuristic"))

    refund = asyncio.run(
        engine.analyze(
            "Double charge on annual enterprise invoice",
            "We were billed twice for order ORD-88412 ($1,250) and need an immediate refund.",
            "ORD-88412",
        )
    )
    assert refund.category == TicketCategory.REFUND_REQUEST
    assert refund.requires_human_approval is True
    assert refund.priority == TicketPriority.HIGH
    # Must use safe non-claiming wording
    assert "refund has been processed" not in refund.suggested_response.lower()
    assert "payment has been verified" not in refund.suggested_response.lower()
    assert "submitted for review" in refund.suggested_response.lower()

    security = asyncio.run(
        engine.analyze(
            "Suspicious login and potential account breach",
            "We detected unauthorized access and possible API key leak on our account.",
            None,
        )
    )
    assert security.requires_human_approval is True
    assert security.priority == TicketPriority.HIGH
    assert "security" in (security.approval_reason or "").lower()


def test_ai_cannot_claim_refund_processed_without_external_confirmation() -> None:
    engine = AISupportEngine(settings=Settings(), provider=_UnsafeClaimMockProvider())
    res = asyncio.run(
        engine.analyze(
            "Duplicate charge on order ORD-88412",
            "I was double charged $1,250 on ORD-88412",
            "ORD-88412",
        )
    )
    assert res.requires_human_approval is True
    lowered = res.suggested_response.lower()
    assert "refund has been processed" not in lowered
    assert "payment has been verified" not in lowered
    assert "team has been notified" not in lowered
    assert "submitted for review" in lowered


def test_rejecting_draft_does_not_send_and_preserves_audit_history(tmp_path: Path) -> None:
    working_msg = _WorkingMessagingProvider()
    with _client(tmp_path, messaging_provider=working_msg) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        created = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Billing dispute on invoice",
                "description": "Please issue a $750 refund for an unauthorized charge.",
                "order_reference": "ORD-77001",
            },
        )
        assert created.status_code == 201
        ticket = created.json()
        original_draft = ticket["suggested_response"]
        assert ticket["execution_status"] == "AWAITING_APPROVAL"

        # 1. Admin rejects the AI draft
        rejected = client.post(
            f"/api/admin/tickets/{ticket['id']}/reject",
            headers=admin_headers,
            json={"reason": "Need invoice verification first"},
        )
        assert rejected.status_code == 200
        rej_data = rejected.json()
        assert rej_data["approval_status"] == "REJECTED"
        assert rej_data["execution_status"] == "CANCELLED"
        assert len(working_msg.sent_bodies) == 0

        # Customer must see NO outbound AI/admin response from rejection
        cust_view = client.get(f"/api/tickets/{ticket['id']}", headers=cust_headers).json()
        assert len(cust_view["messages"]) == 1  # only the customer's initial message

        # 2. Later, admin edits the draft and approves it -> previous rejection audit must be preserved
        edited_text = "Thank you for your patience. Our team has logged your billing dispute for ORD-77001."
        approved = client.post(
            f"/api/admin/tickets/{ticket['id']}/approve",
            headers=admin_headers,
            json={"response_text": edited_text, "reason": "Edited for clarity"},
        )
        assert approved.status_code == 200
        app_data = approved.json()

        # Original AI draft preserved separately from approved_response
        assert app_data["suggested_response"] == original_draft
        assert app_data["approved_response"] == edited_text
        # Approving draft does NOT automatically execute transaction (stays APPROVED, not SUCCEEDED)
        assert app_data["execution_status"] == "APPROVED"
        # Approving without resolution_confirmed does NOT resolve the ticket
        assert app_data["status"] == "IN_PROGRESS"

        # Immutable audit records: both REJECTED and EDITED_AND_APPROVED are preserved
        audits = app_data["approval_audits"]
        assert len(audits) == 2
        decisions = {a["decision"] for a in audits}
        assert decisions == {"REJECTED", "EDITED_AND_APPROVED"}
        edited_audit = next(a for a in audits if a["decision"] == "EDITED_AND_APPROVED")
        assert edited_audit["admin_email"] == "admin@agentflow.local"
        assert edited_audit["original_ai_response"] == original_draft
        assert edited_audit["edited_response"] == edited_text


def test_approve_without_messaging_integration_does_not_claim_sent(tmp_path: Path) -> None:
    with _client(tmp_path) as client:  # default UnconfiguredMessagingProvider
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        created = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "GDPR data deletion compliance request",
                "description": "Under GDPR compliance rules, please delete my account PII.",
            },
        ).json()

        approved = client.post(
            f"/api/admin/tickets/{created['id']}/approve",
            headers=admin_headers,
            json={"response_text": "Your GDPR compliance request has been approved for processing."},
        )
        assert approved.status_code == 200
        data = approved.json()
        assert data["approval_status"] == "APPROVED"
        assert data["messaging_status"] == "APPROVED_NOT_SENT"
        assert "not sent" in (data["execution_result"] or "").lower()
        # No fake sent message added to customer thread
        cust_view = client.get(f"/api/tickets/{created['id']}", headers=cust_headers).json()
        assert len(cust_view["messages"]) == 1


def test_failed_messaging_and_execution_integrations_report_failure(tmp_path: Path) -> None:
    with _client(
        tmp_path,
        messaging_provider=_FailingMessagingProvider(),
        execution_provider=_FailingExecutionProvider(),
    ) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        created = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Refund request for order ORD-55512",
                "description": "Please refund $600 for order ORD-55512.",
                "order_reference": "ORD-55512",
            },
        ).json()

        approved = client.post(
            f"/api/admin/tickets/{created['id']}/approve",
            headers=admin_headers,
            json={"response_text": "Refund request reviewed for ORD-55512."},
        )
        assert approved.status_code == 200
        app_data = approved.json()
        assert app_data["messaging_status"] == "FAILED"
        assert "503" in (app_data["execution_result"] or "")
        # Customer thread must not have a fake delivered message
        cust_view = client.get(f"/api/tickets/{created['id']}", headers=cust_headers).json()
        assert len(cust_view["messages"]) == 1

        # Dispatch external execution -> must report FAILED honestly
        executed = client.post(
            f"/api/admin/tickets/{created['id']}/execute",
            headers=admin_headers,
            json={"action": "process_refund"},
        )
        assert executed.status_code == 200
        exec_data = executed.json()
        assert exec_data["execution_status"] == "FAILED"
        assert "502" in (exec_data["execution_result"] or "")


def test_ticket_cannot_be_resolved_without_explicit_confirmation(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        created = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "SSO login issue on portal",
                "description": "Login failed with HTTP 500 error today.",
            },
        ).json()

        # PATCH status=RESOLVED without resolution_confirmed -> 400
        patch_fail = client.patch(
            f"/api/admin/tickets/{created['id']}",
            headers=admin_headers,
            json={"status": "RESOLVED"},
        )
        assert patch_fail.status_code == 400
        assert patch_fail.json()["error"]["code"] == "RESOLUTION_CONFIRMATION_REQUIRED"

        # PATCH status=RESOLVED with resolution_confirmed=True -> 200
        patch_ok = client.patch(
            f"/api/admin/tickets/{created['id']}",
            headers=admin_headers,
            json={
                "status": "RESOLVED",
                "resolution_confirmed": True,
                "resolution_note": "Customer confirmed SSO login succeeded.",
            },
        )
        assert patch_ok.status_code == 200
        assert patch_ok.json()["status"] == "RESOLVED"
        assert patch_ok.json()["resolution_confirmed"] is True
