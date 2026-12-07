from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _build_test_client(tmp_path: Path) -> TestClient:
    db_file = tmp_path / "test_agentflow.db"
    settings = Settings(
        storage_mode="local",
        auth_mode="local",
        ai_provider="heuristic",
        local_sqlite_path=str(db_file),
        local_jwt_secret="test-secret-key-for-pytest-only-32bytes",
    )
    app = create_app(settings_override=settings)
    return TestClient(app)


def test_health_and_registration_flow(tmp_path: Path) -> None:
    with _build_test_client(tmp_path) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["database_connected"] is True

        reg = client.post(
            "/api/auth/register",
            json={
                "email": "alex@enterprise.test",
                "password": "StrongPassword123!",
                "full_name": "Alex Rivera",
                "company": "Enterprise Corp",
            },
        )
        assert reg.status_code == 201
        body = reg.json()
        assert body["user"]["email"] == "alex@enterprise.test"
        assert body["user"]["role"] == "customer"
        token = body["access_token"]

        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["full_name"] == "Alex Rivera"


def test_ticket_creation_duplicate_prevention_and_admin_approval(tmp_path: Path) -> None:
    with _build_test_client(tmp_path) as client:
        # Register new customer
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "taylor@buyer.test",
                "password": "StrongPassword123!",
                "full_name": "Taylor Morgan",
                "company": "Buyer LLC",
            },
        )
        customer_token = reg.json()["access_token"]
        customer_headers = {"Authorization": f"Bearer {customer_token}"}

        # Create sensitive refund ticket -> should be flagged PENDING_APPROVAL
        t1 = client.post(
            "/api/tickets",
            headers=customer_headers,
            json={
                "subject": "Duplicate billing refund request",
                "description": "We were double charged $900 on invoice ORD-4401 and need a refund immediately.",
                "order_reference": "ORD-4401",
            },
        )
        assert t1.status_code == 201
        ticket = t1.json()
        assert ticket["ticket_number"].startswith("AF-")
        assert ticket["category"] == "REFUND_REQUEST"
        assert ticket["priority"] == "HIGH"
        assert ticket["status"] == "PENDING_APPROVAL"
        assert ticket["requires_human_approval"] is True
        assert len(ticket["history"]) >= 3

        # Customer should NOT see unapproved AI draft message yet
        visible_roles = [m["sender_role"] for m in ticket["messages"]]
        assert "ai" not in visible_roles

        # Duplicate ticket attempt -> 409 Conflict with existing ticket reference
        dup = client.post(
            "/api/tickets",
            headers=customer_headers,
            json={
                "subject": "Duplicate billing refund request",
                "description": "We were double charged $900 on invoice ORD-4401 and need a refund immediately.",
                "order_reference": "ORD-4401",
            },
        )
        assert dup.status_code == 409
        assert dup.json()["error"]["code"] == "DUPLICATE_TICKET"
        assert dup.json()["error"]["details"]["existing_ticket_number"] == ticket["ticket_number"]

        # Customer cannot access admin endpoints
        forbidden = client.get("/api/admin/metrics", headers=customer_headers)
        assert forbidden.status_code == 403

        # Admin logs in and approves the ticket response
        admin_login = client.post(
            "/api/auth/login",
            json={"email": "admin@agentflow.local", "password": "AdminPass123!"},
        )
        assert admin_login.status_code == 200
        admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

        metrics = client.get("/api/admin/metrics", headers=admin_headers)
        assert metrics.status_code == 200
        assert metrics.json()["approval_queue_count"] >= 1

        # Resolving without explicit resolution_confirmed must be rejected
        unconfirmed = client.post(
            f"/api/admin/tickets/{ticket['id']}/approve",
            headers=admin_headers,
            json={
                "response_text": "We have reviewed your duplicate billing report for ORD-4401.",
                "resolve_ticket": True,
            },
        )
        assert unconfirmed.status_code == 400
        assert unconfirmed.json()["error"]["code"] == "RESOLUTION_CONFIRMATION_REQUIRED"

        # With explicit resolution confirmation, approval succeeds, execution remains APPROVED (not SUCCEEDED),
        # and messaging_status honestly reports APPROVED_NOT_SENT when no messaging integration is configured
        approved = client.post(
            f"/api/admin/tickets/{ticket['id']}/approve",
            headers=admin_headers,
            json={
                "response_text": "We have reviewed your duplicate billing report for ORD-4401 and verified resolution.",
                "resolve_ticket": True,
                "resolution_confirmed": True,
                "resolution_note": "Customer confirmed billing adjustment was completed manually.",
            },
        )
        assert approved.status_code == 200
        approved_data = approved.json()
        assert approved_data["approval_status"] == "APPROVED"
        assert approved_data["status"] == "RESOLVED"
        assert approved_data["execution_status"] == "APPROVED"
        assert approved_data["messaging_status"] == "APPROVED_NOT_SENT"
        assert len(approved_data["approval_audits"]) == 1


def test_chat_assist_creates_and_deduplicates_ticket(tmp_path: Path) -> None:
    with _build_test_client(tmp_path) as client:
        login = client.post(
            "/api/auth/login",
            json={"email": "customer@acme.example", "password": "CustomerPass123!"},
        )
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        chat1 = client.post(
            "/api/chat/assist",
            headers=headers,
            json={"message": "Our webhook integration has an intermittent timeout error on endpoint v2."},
        )
        assert chat1.status_code == 200
        data1 = chat1.json()
        assert data1["ticket"] is not None
        assert data1["duplicate_detected"] is False
        assert data1["analysis"]["category"] == "TECHNICAL_ISSUE"

        chat2 = client.post(
            "/api/chat/assist",
            headers=headers,
            json={"message": "Our webhook integration has an intermittent timeout error on endpoint v2."},
        )
        assert chat2.status_code == 200
        data2 = chat2.json()
        assert data2["duplicate_detected"] is True
        assert data2["existing_ticket_number"] == data1["ticket"]["ticket_number"]
