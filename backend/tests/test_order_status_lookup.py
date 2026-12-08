import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.integrations.uipath_provider import UiPathOrchestratorProvider
from app.services.mock_orders import list_mock_orders, lookup_mock_order


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        storage_mode="local",
        auth_mode="local",
        ai_provider="heuristic",
        execution_provider="uipath",
        local_sqlite_path=str(tmp_path / "phase32_orders.db"),
        local_jwt_secret="test-secret-key-for-pytest-only-32bytes",
        uipath_base_url="https://cloud.uipath.com",
        uipath_organization_name="acme-org",
        uipath_tenant_name="DefaultTenant",
        uipath_client_id="mock-client-id",
        uipath_client_secret="mock-client-secret",
        uipath_folder_key="11111111-2222-3333-4444-555555555555",
        uipath_scope="OR.Execution OR.Jobs OR.Folders.Read",
        uipath_runtime_type="Serverless",
        uipath_timeout_seconds=10,
    )


def _auth_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_mock_order_catalog_and_contract_lookup(tmp_path: Path) -> None:
    orders = list_mock_orders()
    assert len(orders) >= 5
    for order in orders:
        assert order.order_reference
        assert order.customer_name
        assert order.order_status
        assert order.tracking_number
        assert order.estimated_delivery

    valid = lookup_mock_order("ord-88109", reference_id="AF-2026-10099")
    assert valid.found is True
    assert valid.out_referenceId == "AF-2026-10099"
    assert valid.out_orderStatus == "In Transit"
    assert valid.out_trackingNumber == "1Z999AA10123456784"
    assert valid.out_estimatedDelivery == "2026-12-10"
    assert "ORD-88109" in valid.out_summary

    unknown = lookup_mock_order("ORD-00000", reference_id="AF-2026-10099")
    assert unknown.found is False
    assert unknown.out_orderStatus == "NOT_FOUND"
    assert unknown.out_trackingNumber == ""
    assert unknown.out_estimatedDelivery == ""

    missing = lookup_mock_order("   ", reference_id="AF-2026-10099")
    assert missing.found is False
    assert missing.out_orderStatus == "MISSING_ORDER_REFERENCE"

    # Admin API read-only order catalog endpoints
    settings = _settings(tmp_path)
    app = create_app(settings_override=settings)
    with TestClient(app) as client:
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")
        catalog_resp = client.get("/api/admin/orders", headers=admin_headers)
        assert catalog_resp.status_code == 200
        assert len(catalog_resp.json()) >= 5

        item_resp = client.get(
            "/api/admin/orders/ORD-90215",
            params={"ticket_number": "AF-2026-10100"},
            headers=admin_headers,
        )
        assert item_resp.status_code == 200
        assert item_resp.json()["found"] is True
        assert item_resp.json()["out_orderStatus"] == "Out for Delivery"
        assert item_resp.json()["out_referenceId"] == "AF-2026-10100"


def test_valid_order_lookup_workflow_with_approval_and_structured_result(tmp_path: Path) -> None:
    captured_start_payloads: list[dict] = []
    job_output: dict[str, str | None] = {"raw": None}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-order", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "Id": 2094523,
                            "Key": "69b912bd-1cc1-4fe0-91a8-543bf1af894b",
                            "Name": "AgentFlow_TicketProcessor",
                            "ProcessKey": "Solution.20.process.RPA.Workflow",
                            "ProcessVersion": "1.0.0",
                        },
                        {
                            "Id": 2094600,
                            "Key": "c199126f-bef7-4986-92a7-9cb4cdd618da",
                            "Name": "AgentFlow_OrderStatusLookup",
                            "ProcessKey": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                            "ProcessVersion": "1.0.1",
                        },
                        {
                            "Id": 2094619,
                            "Key": "3d800c3f-85e6-4203-9b13-302463392219",
                            "Name": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                            "ProcessKey": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                            "ProcessVersion": "1.0.2",
                        },
                    ]
                },
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs/UiPath.Server.Configuration.OData.StartJobs":
            captured_start_payloads.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(
                201,
                json={
                    "value": [
                        {
                            "Id": 99100,
                            "Key": "key-99100",
                            "ReleaseName": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                            "State": "Pending",
                        }
                    ]
                },
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs(99100)":
            return httpx.Response(
                200,
                json={
                    "Id": 99100,
                    "Key": "key-99100",
                    "ReleaseKey": "3d800c3f-85e6-4203-9b13-302463392219",
                    "ReleaseName": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                    "State": "Successful",
                    "Info": "Order lookup completed",
                    "OutputArguments": job_output["raw"],
                    "StartTime": "2026-12-07T11:00:00Z",
                    "EndTime": "2026-12-07T11:00:03Z",
                },
            )
        return httpx.Response(404)

    settings = _settings(tmp_path)
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(handler))
    app = create_app(settings_override=settings, execution_provider_override=provider, uipath_provider_override=provider)

    with TestClient(app) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        created = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Where is my order shipment?",
                "description": "Please check tracking status and ETA for order ORD-88109.",
                "order_reference": "ORD-88109",
            },
        )
        assert created.status_code == 201
        ticket = created.json()
        assert ticket["category"] == "ORDER_STATUS"
        assert ticket["requires_human_approval"] is True
        assert ticket["status"] == "PENDING_APPROVAL"
        assert ticket["execution_status"] == "AWAITING_APPROVAL"

        # Must block execution prior to human approval
        pre_approve = client.post(
            f"/api/admin/tickets/{ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup", "release_key": "rel-order-01"},
        )
        assert pre_approve.status_code == 400
        assert pre_approve.json()["error"]["code"] == "APPROVAL_REQUIRED"

        # Approve ticket
        approved = client.post(
            f"/api/admin/tickets/{ticket['id']}/approve",
            headers=admin_headers,
            json={"response_text": "Your order lookup request has been approved for automated check."},
        )
        assert approved.status_code == 200
        assert approved.json()["execution_status"] == "APPROVED"

        # Dispatch UiPath order lookup without explicit release_key -> resolves AgentFlow_OrderStatusLookup v1.0.2 dynamically
        dispatched = client.post(
            f"/api/admin/tickets/{ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup"},
        )
        assert dispatched.status_code == 200
        assert dispatched.json()["execution_status"] == "QUEUED"
        assert len(captured_start_payloads) == 1
        assert captured_start_payloads[0]["startInfo"]["ReleaseKey"] == "3d800c3f-85e6-4203-9b13-302463392219"
        assert captured_start_payloads[0]["startInfo"]["RuntimeType"] == "Serverless"

        in_args = json.loads(captured_start_payloads[0]["startInfo"]["InputArguments"])
        assert in_args["in_ticketId"] == ticket["id"]
        assert in_args["in_ticketNumber"] == ticket["ticket_number"]
        assert in_args["in_category"] == "ORDER_STATUS"
        assert in_args["in_action"] == "order_status_lookup"
        assert in_args["in_orderReference"] == "ORD-88109"
        assert in_args["in_approvedByEmail"] == "admin@agentflow.local"

        # Simulate UiPath completion returning structured mock order output (with quoted strings too)
        contract = lookup_mock_order("ORD-88109", reference_id=ticket["ticket_number"])
        job_output["raw"] = json.dumps(
            {
                "out_referenceId": contract.out_referenceId,
                "out_orderStatus": f'"{contract.out_orderStatus}"',
                "out_trackingNumber": contract.out_trackingNumber,
                "out_estimatedDelivery": contract.out_estimatedDelivery,
                "out_summary": f'"{contract.out_summary}"',
            }
        )

        synced = client.post(f"/api/admin/tickets/{ticket['id']}/execution/sync", headers=admin_headers)
        assert synced.status_code == 200
        body = synced.json()
        assert body["execution_status"] == "SUCCEEDED"
        assert body["status"] == "IN_PROGRESS"  # Never auto-resolves ticket
        assert body["latest_order_lookup"] == {
            "lookup_status": "FOUND",
            "reference_id": ticket["ticket_number"],
            "order_status": "In Transit",
            "tracking_number": "1Z999AA10123456784",
            "estimated_delivery": "2026-12-10",
            "summary": contract.out_summary,
            "error_message": None,
        }
        assert body["execution_jobs"][0]["order_lookup_result"] == body["latest_order_lookup"]


def test_unknown_order_reference_and_missing_order_reference_handling(tmp_path: Path) -> None:
    job_counter = 99200
    next_output: dict[str, str] = {"raw": "{}"}

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal job_counter
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-edge", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(
                200,
                json={"value": [{"Id": 1, "Key": "rel-order-01", "Name": "AgentFlow_TicketProcessor", "ProcessVersion": "2.0.0"}]},
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs/UiPath.Server.Configuration.OData.StartJobs":
            job_counter += 1
            return httpx.Response(
                201,
                json={"value": [{"Id": job_counter, "Key": f"key-{job_counter}", "State": "Pending"}]},
            )
        for jid in (99201, 99202):
            if request.url.path == f"/acme-org/DefaultTenant/orchestrator_/odata/Jobs({jid})":
                return httpx.Response(
                    200,
                    json={
                        "Id": jid,
                        "Key": f"key-{jid}",
                        "ReleaseKey": "rel-order-01",
                        "ReleaseName": "AgentFlow_TicketProcessor",
                        "State": "Successful",
                        "OutputArguments": next_output["raw"],
                    },
                )
        return httpx.Response(404)

    settings = _settings(tmp_path)
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(handler))
    app = create_app(settings_override=settings, execution_provider_override=provider, uipath_provider_override=provider)

    with TestClient(app) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        # 1. Unknown order reference -> lookup_status == NOT_FOUND
        t_unknown = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Order status check for unknown order",
                "description": "Please track shipment for my missing box.",
                "order_reference": "ORD-99999",
            },
        ).json()
        client.post(f"/api/admin/tickets/{t_unknown['id']}/approve", headers=admin_headers, json={})
        client.post(
            f"/api/admin/tickets/{t_unknown['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup", "release_key": "rel-order-01"},
        )
        unknown_contract = lookup_mock_order("ORD-99999", reference_id=t_unknown["ticket_number"])
        next_output["raw"] = json.dumps(
            {
                "out_referenceId": unknown_contract.out_referenceId,
                "out_orderStatus": unknown_contract.out_orderStatus,
                "out_trackingNumber": unknown_contract.out_trackingNumber,
                "out_estimatedDelivery": unknown_contract.out_estimatedDelivery,
                "out_summary": unknown_contract.out_summary,
            }
        )
        synced_unknown = client.post(
            f"/api/admin/tickets/{t_unknown['id']}/execution/sync",
            headers=admin_headers,
        ).json()
        assert synced_unknown["execution_status"] == "SUCCEEDED"
        assert synced_unknown["status"] == "IN_PROGRESS"
        assert synced_unknown["latest_order_lookup"]["lookup_status"] == "NOT_FOUND"
        assert synced_unknown["latest_order_lookup"]["order_status"] == "NOT_FOUND"
        assert synced_unknown["latest_order_lookup"]["tracking_number"] is None

        # 2. Missing order reference -> order_status_lookup blocked cleanly with 400 ORDER_REFERENCE_REQUIRED
        t_missing = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Tracking number question",
                "description": "Where is my order delivery? I forgot my reference number.",
            },
        ).json()
        assert t_missing["category"] == "ORDER_STATUS"
        assert t_missing["order_reference"] is None
        client.post(f"/api/admin/tickets/{t_missing['id']}/approve", headers=admin_headers, json={})

        missing_exec = client.post(
            f"/api/admin/tickets/{t_missing['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup", "release_key": "rel-order-01"},
        )
        assert missing_exec.status_code == 400
        assert missing_exec.json()["error"]["code"] == "ORDER_REFERENCE_REQUIRED"

        # If dispatched with generic action while missing ref and UiPath reports MISSING_ORDER_REFERENCE, it is tracked cleanly
        next_output["raw"] = json.dumps(
            {
                "out_referenceId": t_missing["ticket_number"],
                "out_orderStatus": "MISSING_ORDER_REFERENCE",
                "out_trackingNumber": "",
                "out_estimatedDelivery": "",
                "out_summary": "Order reference was not provided.",
            }
        )
        generic_exec = client.post(
            f"/api/admin/tickets/{t_missing['id']}/execute",
            headers=admin_headers,
            json={"action": "dispatch_automation", "release_key": "rel-order-01"},
        )
        assert generic_exec.status_code == 200
        synced_missing = client.post(
            f"/api/admin/tickets/{t_missing['id']}/execution/sync",
            headers=admin_headers,
        ).json()
        assert synced_missing["latest_order_lookup"]["lookup_status"] == "MISSING_REFERENCE"


def test_malformed_uipath_output_and_general_enquiry_compatibility(tmp_path: Path) -> None:
    job_outputs = {
        "99301": "{not-valid-json",
        "99302": json.dumps({"out_referenceId": "AF-1", "out_orderStatus": {"bad": "object"}}),
        "99303": json.dumps(
            {
                "out_referenceId": "AF-2026-90001",
                "out_status": "COMPLETED",
                "out_summary": "Legacy generic workflow completed.",
            }
        ),
    }
    counter = 99300

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal counter
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-mal", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(
                200,
                json={"value": [{"Id": 1, "Key": "rel-order-01", "Name": "AgentFlow_TicketProcessor", "ProcessVersion": "2.0.0"}]},
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs/UiPath.Server.Configuration.OData.StartJobs":
            counter += 1
            return httpx.Response(
                201,
                json={"value": [{"Id": counter, "Key": f"key-{counter}", "State": "Pending"}]},
            )
        for jid, raw_out in job_outputs.items():
            if request.url.path == f"/acme-org/DefaultTenant/orchestrator_/odata/Jobs({jid})":
                return httpx.Response(
                    200,
                    json={
                        "Id": int(jid),
                        "Key": f"key-{jid}",
                        "ReleaseKey": "rel-order-01",
                        "ReleaseName": "AgentFlow_TicketProcessor",
                        "State": "Successful",
                        "OutputArguments": raw_out,
                    },
                )
        return httpx.Response(404)

    settings = _settings(tmp_path)
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(handler))
    app = create_app(settings_override=settings, execution_provider_override=provider, uipath_provider_override=provider)

    with TestClient(app) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        # 1. Malformed non-JSON OutputArguments string -> safe degradation to MALFORMED
        t1 = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Order status delivery check",
                "description": "Checking shipment status for ORD-90215.",
                "order_reference": "ORD-90215",
            },
        ).json()
        client.post(f"/api/admin/tickets/{t1['id']}/approve", headers=admin_headers, json={})
        client.post(
            f"/api/admin/tickets/{t1['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup", "release_key": "rel-order-01"},
        )
        s1 = client.post(f"/api/admin/tickets/{t1['id']}/execution/sync", headers=admin_headers)
        assert s1.status_code == 200
        d1 = s1.json()
        assert d1["latest_order_lookup"]["lookup_status"] == "MALFORMED"
        assert "Malformed UiPath output" in d1["latest_order_lookup"]["error_message"]
        assert d1["status"] == "IN_PROGRESS"

        # 2. Malformed structured field types in JSON OutputArguments -> MALFORMED
        t2 = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Order status check second package",
                "description": "Checking shipment tracking for ORD-92308.",
                "order_reference": "ORD-92308",
            },
        ).json()
        client.post(f"/api/admin/tickets/{t2['id']}/approve", headers=admin_headers, json={})
        client.post(
            f"/api/admin/tickets/{t2['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup", "release_key": "rel-order-01"},
        )
        s2 = client.post(f"/api/admin/tickets/{t2['id']}/execution/sync", headers=admin_headers).json()
        assert s2["latest_order_lookup"]["lookup_status"] == "MALFORMED"
        assert "out_orderStatus" in s2["latest_order_lookup"]["error_message"]

        # 3. Existing General Enquiry workflow remains unchanged (no forced human approval, legacy output works)
        gen = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "General enquiry about office hours",
                "description": "Hello, what are your customer support hours this week?",
            },
        ).json()
        assert gen["category"] == "GENERAL_ENQUIRY"
        assert gen["requires_human_approval"] is False
        assert gen["status"] == "OPEN"
        assert gen["approval_status"] == "NOT_REQUIRED"
        assert gen["execution_status"] == "NOT_REQUESTED"
        assert gen["latest_order_lookup"] is None


def test_dynamic_process_routing_and_shared_folder_discovery(tmp_path: Path) -> None:
    captured_start_payloads: list[dict] = []
    next_job_id = 99500

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal next_job_id
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-route", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Folders":
            return httpx.Response(
                200,
                json={"value": [{"Id": 1, "Key": "11111111-2222-3333-4444-555555555555", "DisplayName": "Shared"}]},
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "Id": 2094523,
                            "Key": "69b912bd-1cc1-4fe0-91a8-543bf1af894b",
                            "Name": "AgentFlow_TicketProcessor",
                            "ProcessKey": "Solution.20.process.RPA.Workflow",
                            "ProcessVersion": "1.0.0",
                        },
                        {
                            "Id": 2094600,
                            "Key": "c199126f-bef7-4986-92a7-9cb4cdd618da",
                            "Name": "AgentFlow_OrderStatusLookup",
                            "ProcessKey": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                            "ProcessVersion": "1.0.1",
                        },
                        {
                            "Id": 2094619,
                            "Key": "3d800c3f-85e6-4203-9b13-302463392219",
                            "Name": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                            "ProcessKey": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                            "ProcessVersion": "1.0.2",
                        },
                    ]
                },
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs/UiPath.Server.Configuration.OData.StartJobs":
            body = json.loads(request.content.decode("utf-8"))
            captured_start_payloads.append(body)
            next_job_id += 1
            rkey = body["startInfo"]["ReleaseKey"]
            rname = (
                "AgentFlow_OrderStatusLookup.process.RPA.Workflow"
                if rkey == "3d800c3f-85e6-4203-9b13-302463392219"
                else "AgentFlow_TicketProcessor"
            )
            return httpx.Response(
                201,
                json={"value": [{"Id": next_job_id, "Key": f"job-key-{next_job_id}", "ReleaseName": rname, "State": "Pending"}]},
            )
        return httpx.Response(404)

    settings = _settings(tmp_path)
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(handler))
    app = create_app(settings_override=settings, execution_provider_override=provider, uipath_provider_override=provider)

    with TestClient(app) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        # 1. Discover all processes in Shared folder dynamically
        health_resp = client.get("/api/admin/integrations/uipath/health", headers=admin_headers)
        assert health_resp.status_code == 200
        h_json = health_resp.json()
        assert h_json["connected"] is True
        assert h_json["folder_name"] == "Shared"
        assert h_json["releases_count"] == 3
        discovered_names = {r["name"] for r in h_json["releases"]}
        assert discovered_names == {
            "AgentFlow_TicketProcessor",
            "AgentFlow_OrderStatusLookup",
            "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
        }

        proc_resp = client.get("/api/admin/integrations/uipath/processes", headers=admin_headers)
        assert proc_resp.status_code == 200
        assert {p["key"] for p in proc_resp.json()} == {
            "69b912bd-1cc1-4fe0-91a8-543bf1af894b",
            "c199126f-bef7-4986-92a7-9cb4cdd618da",
            "3d800c3f-85e6-4203-9b13-302463392219",
        }

        # Deterministic ranking verification: even with older releases listed first, 1.0.2 is chosen
        from app.models.schemas import UiPathReleaseOut
        releases_out = [UiPathReleaseOut(**r) for r in proc_resp.json()]
        chosen_lookup = provider.find_release_by_process_name(
            releases_out,
            provider.resolve_target_process_name("ORDER_STATUS", "order_status_lookup"),
        )
        assert chosen_lookup is not None
        assert chosen_lookup.key == "3d800c3f-85e6-4203-9b13-302463392219"
        assert chosen_lookup.process_version == "1.0.2"

        chosen_default = provider.find_release_by_process_name(
            releases_out,
            provider.resolve_target_process_name("GENERAL_ENQUIRY", "dispatch_automation"),
        )
        assert chosen_default is not None
        assert chosen_default.key == "69b912bd-1cc1-4fe0-91a8-543bf1af894b"
        assert chosen_default.process_version == "1.0.0"

        # 2. ORDER_STATUS + action="order_status_lookup" dynamically routes to 1.0.2 (3d800c3f-...)
        order_ticket = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Shipment ETA check for ORD-93477",
                "description": "Where is my order tracking update for ORD-93477?",
                "order_reference": "ORD-93477",
            },
        ).json()
        assert order_ticket["category"] == "ORDER_STATUS"
        assert order_ticket["requires_human_approval"] is True
        client.post(f"/api/admin/tickets/{order_ticket['id']}/approve", headers=admin_headers, json={})

        # Explicitly mismatched release_key pointing to TicketProcessor (69b912bd-...) OR stale 1.0.1 (c199126f-...) must be blocked
        mismatch_order = client.post(
            f"/api/admin/tickets/{order_ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup", "release_key": "69b912bd-1cc1-4fe0-91a8-543bf1af894b"},
        ).json()
        assert mismatch_order["execution_status"] == "FAILED"
        assert "AgentFlow_OrderStatusLookup.process.RPA.Workflow" in (mismatch_order["execution_result"] or "")

        mismatch_v101 = client.post(
            f"/api/admin/tickets/{order_ticket['id']}/execute",
            headers=admin_headers,
            json={
                "action": "order_status_lookup",
                "release_key": "c199126f-bef7-4986-92a7-9cb4cdd618da",
                "allow_retry": True,
            },
        ).json()
        assert mismatch_v101["execution_status"] == "FAILED"
        assert "AgentFlow_OrderStatusLookup.process.RPA.Workflow" in (mismatch_v101["execution_result"] or "")
        assert len(captured_start_payloads) == 0

        # Retry dynamically (omitting release_key) -> routes to v1.0.2 (3d800c3f-85e6-4203-9b13-302463392219) with Serverless runtime
        ok_order = client.post(
            f"/api/admin/tickets/{order_ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup", "allow_retry": True},
        )
        assert ok_order.status_code == 200
        assert ok_order.json()["execution_status"] == "QUEUED"
        assert ok_order.json()["execution_jobs"][0]["process_name"] == "AgentFlow_OrderStatusLookup.process.RPA.Workflow"
        assert len(captured_start_payloads) == 1
        s1 = captured_start_payloads[0]["startInfo"]
        assert s1["ReleaseKey"] == "3d800c3f-85e6-4203-9b13-302463392219"
        assert s1["RuntimeType"] == "Serverless"
        args1 = json.loads(s1["InputArguments"])
        assert args1 == {
            "in_ticketId": order_ticket["id"],
            "in_ticketNumber": order_ticket["ticket_number"],
            "in_category": "ORDER_STATUS",
            "in_action": "order_status_lookup",
            "in_orderReference": "ORD-93477",
            "in_approvedByEmail": "admin@agentflow.local",
        }

        # 3. GENERAL_ENQUIRY dynamically routes to AgentFlow_TicketProcessor v1.0.0 (69b912bd-1cc1-4fe0-91a8-543bf1af894b)
        gen_ticket = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "General enquiry about weekend support",
                "description": "Hello, do you offer weekend SLA hours?",
            },
        ).json()
        assert gen_ticket["category"] == "GENERAL_ENQUIRY"
        client.post(f"/api/admin/tickets/{gen_ticket['id']}/approve", headers=admin_headers, json={})

        # Explicitly mismatched release_key pointing to OrderStatusLookup must be blocked
        mismatch_gen = client.post(
            f"/api/admin/tickets/{gen_ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "dispatch_automation", "release_key": "3d800c3f-85e6-4203-9b13-302463392219"},
        ).json()
        assert mismatch_gen["execution_status"] == "FAILED"
        assert "AgentFlow_TicketProcessor" in (mismatch_gen["execution_result"] or "")
        assert len(captured_start_payloads) == 1

        ok_gen = client.post(
            f"/api/admin/tickets/{gen_ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "dispatch_automation", "allow_retry": True},
        )
        assert ok_gen.status_code == 200
        assert ok_gen.json()["execution_status"] == "QUEUED"
        assert ok_gen.json()["execution_jobs"][0]["process_name"] == "AgentFlow_TicketProcessor"
        assert len(captured_start_payloads) == 2
        s2 = captured_start_payloads[1]["startInfo"]
        assert s2["ReleaseKey"] == "69b912bd-1cc1-4fe0-91a8-543bf1af894b"
        assert s2["RuntimeType"] == "Serverless"
        args2 = json.loads(s2["InputArguments"])
        assert args2["in_category"] == "GENERAL_ENQUIRY"
        assert args2["in_action"] == "dispatch_automation"
        assert args2["in_orderReference"] == ""


def test_order_reference_extraction_and_normalization_regression(tmp_path: Path) -> None:
    captured_start_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-extract", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "Id": 2094523,
                            "Key": "69b912bd-1cc1-4fe0-91a8-543bf1af894b",
                            "Name": "AgentFlow_TicketProcessor",
                            "ProcessVersion": "1.0.0",
                        },
                        {
                            "Id": 2094600,
                            "Key": "c199126f-bef7-4986-92a7-9cb4cdd618da",
                            "Name": "AgentFlow_OrderStatusLookup",
                            "ProcessVersion": "1.0.1",
                        },
                        {
                            "Id": 2094619,
                            "Key": "3d800c3f-85e6-4203-9b13-302463392219",
                            "Name": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                            "ProcessKey": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                            "ProcessVersion": "1.0.2",
                        },
                    ]
                },
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs/UiPath.Server.Configuration.OData.StartJobs":
            captured_start_payloads.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(
                201,
                json={"value": [{"Id": 99601, "Key": "job-key-99601", "ReleaseName": "AgentFlow_OrderStatusLookup.process.RPA.Workflow", "State": "Pending"}]},
            )
        return httpx.Response(404)

    settings = _settings(tmp_path)
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(handler))
    app = create_app(settings_override=settings, execution_provider_override=provider, uipath_provider_override=provider)

    with TestClient(app) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        # 1. Exact customer message from AF-2026-10007 via /chat/assist without optional order_reference field
        original_msg = (
            "Hi, I want to check the status of my order ORD-88109. "
            "Could you please provide the latest shipping status, tracking number, and estimated delivery date?"
        )
        chat_resp = client.post(
            "/api/chat/assist",
            headers=cust_headers,
            json={"message": original_msg, "order_reference": None, "auto_create_ticket": True},
        )
        assert chat_resp.status_code == 200
        chat_ticket = chat_resp.json()["ticket"]
        assert chat_ticket["category"] == "ORDER_STATUS"
        assert chat_ticket["order_reference"] == "ORD-88109"
        assert chat_ticket["requires_human_approval"] is True
        assert chat_ticket["status"] == "PENDING_APPROVAL"
        assert chat_ticket["description"] == original_msg

        # Admin detail displays persisted order_reference and passes it as in_orderReference after approval
        detail = client.get(f"/api/tickets/{chat_ticket['id']}", headers=admin_headers).json()
        assert detail["order_reference"] == "ORD-88109"
        client.post(f"/api/admin/tickets/{chat_ticket['id']}/approve", headers=admin_headers, json={})
        dispatched = client.post(
            f"/api/admin/tickets/{chat_ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup"},
        )
        assert dispatched.status_code == 200
        assert len(captured_start_payloads) == 1
        assert captured_start_payloads[0]["startInfo"]["ReleaseKey"] == "3d800c3f-85e6-4203-9b13-302463392219"
        in_args = json.loads(captured_start_payloads[0]["startInfo"]["InputArguments"])
        assert in_args["in_orderReference"] == "ORD-88109"

        # 2. Lowercase 'ord-88109' in message normalized to 'ORD-88109' via /tickets
        lower_resp = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Delivery update needed",
                "description": "Can you check shipment tracking for ord-88109 please?",
                "order_reference": "   ",
            },
        )
        assert lower_resp.status_code == 201
        assert lower_resp.json()["category"] == "ORDER_STATUS"
        assert lower_resp.json()["order_reference"] == "ORD-88109"

        # 3. Explicit form field validated & prioritized over reference mentioned in message
        explicit_resp = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Order status lookup override",
                "description": "Please check shipping status for ORD-88109.",
                "order_reference": "  ord-90215 ",
            },
        )
        assert explicit_resp.status_code == 201
        assert explicit_resp.json()["order_reference"] == "ORD-90215"

        # Invalid explicit order_reference rejected cleanly (422)
        invalid_explicit = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Order status check",
                "description": "Where is my shipment package right now?",
                "order_reference": "bad ref!@#",
            },
        )
        assert invalid_explicit.status_code == 422

        # 4. Missing order reference remains None and dispatch stays blocked
        missing_resp = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Where is my order package?",
                "description": "Tracking has not arrived yet and I do not have my reference ID.",
            },
        )
        assert missing_resp.status_code == 201
        missing_ticket = missing_resp.json()
        assert missing_ticket["category"] == "ORDER_STATUS"
        assert missing_ticket["order_reference"] is None
        client.post(f"/api/admin/tickets/{missing_ticket['id']}/approve", headers=admin_headers, json={})
        blocked = client.post(
            f"/api/admin/tickets/{missing_ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup"},
        )
        assert blocked.status_code == 400
        assert blocked.json()["error"]["code"] == "ORDER_REFERENCE_REQUIRED"

        # 5. Other categories (GENERAL_ENQUIRY / TECHNICAL_ISSUE) remain unaffected
        general_resp = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Partnership hours question",
                "description": "Hello, what are your standard support hours? Mentioned ORD-88109 only as example.",
            },
        )
        assert general_resp.status_code == 201
        assert general_resp.json()["category"] == "GENERAL_ENQUIRY"
        assert general_resp.json()["order_reference"] is None
        assert general_resp.json()["requires_human_approval"] is False


def test_phase33_order_status_edge_cases(tmp_path: Path) -> None:
    import asyncio

    captured_start_payloads: list[dict] = []
    job_outputs: dict[str, str] = {}
    next_job = 99700

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal next_job
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-p33", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "Id": 2094523,
                            "Key": "69b912bd-1cc1-4fe0-91a8-543bf1af894b",
                            "Name": "AgentFlow_TicketProcessor",
                            "ProcessKey": "Solution.20.process.RPA.Workflow",
                            "ProcessVersion": "1.0.0",
                        },
                        {
                            "Id": 2094600,
                            "Key": "c199126f-bef7-4986-92a7-9cb4cdd618da",
                            "Name": "AgentFlow_OrderStatusLookup",
                            "ProcessKey": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                            "ProcessVersion": "1.0.1",
                        },
                        {
                            "Id": 2094619,
                            "Key": "3d800c3f-85e6-4203-9b13-302463392219",
                            "Name": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                            "ProcessKey": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                            "ProcessVersion": "1.0.2",
                        },
                    ]
                },
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs/UiPath.Server.Configuration.OData.StartJobs":
            payload = json.loads(request.content.decode("utf-8"))
            captured_start_payloads.append(payload)
            next_job += 1
            jid = str(next_job)
            in_args = json.loads(payload["startInfo"]["InputArguments"])
            ref = in_args.get("in_orderReference", "")
            contract = lookup_mock_order(ref, reference_id=in_args.get("in_ticketNumber"))
            if contract.found:
                job_outputs[jid] = json.dumps(
                    {
                        "out_referenceId": contract.out_referenceId,
                        "out_orderStatus": f'"{contract.out_orderStatus}"',
                        "out_trackingNumber": f'"{contract.out_trackingNumber}"',
                        "out_estimatedDelivery": contract.out_estimatedDelivery,
                        "out_summary": f'"{contract.out_summary}"',
                    }
                )
            else:
                job_outputs[jid] = json.dumps(
                    {
                        "out_referenceId": ref or contract.out_referenceId,
                        "out_orderStatus": '"NOT FOUND"' if ref else '"MISSING_ORDER_REFERENCE"',
                        "out_trackingNumber": "",
                        "out_estimatedDelivery": "",
                        "out_summary": f'"{contract.out_summary}"',
                    }
                )
            return httpx.Response(
                201,
                json={
                    "value": [
                        {
                            "Id": next_job,
                            "Key": f"key-{jid}",
                            "ReleaseName": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                            "State": "Pending",
                        }
                    ]
                },
            )
        for jid, raw_out in job_outputs.items():
            if request.url.path == f"/acme-org/DefaultTenant/orchestrator_/odata/Jobs({jid})":
                return httpx.Response(
                    200,
                    json={
                        "Id": int(jid),
                        "Key": f"key-{jid}",
                        "ReleaseKey": "3d800c3f-85e6-4203-9b13-302463392219",
                        "ReleaseName": "AgentFlow_OrderStatusLookup.process.RPA.Workflow",
                        "State": "Successful",
                        "Info": "Job completed",
                        "OutputArguments": raw_out,
                        "StartTime": "2026-12-07T12:00:00Z",
                        "EndTime": "2026-12-07T12:00:02Z",
                    },
                )
        return httpx.Response(404)

    settings = _settings(tmp_path)
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(handler))
    app = create_app(settings_override=settings, execution_provider_override=provider, uipath_provider_override=provider)

    # Direct mock catalog normalization checks for all 5 edge-case inputs
    assert lookup_mock_order("ORD-88109").found is True
    assert lookup_mock_order("ord-88109").out_referenceId == "ORD-88109"
    assert lookup_mock_order(" ORD-88109 ").out_trackingNumber == "1Z999AA10123456784"
    assert lookup_mock_order("ORD-00000").out_orderStatus == "NOT_FOUND"
    assert lookup_mock_order(None).out_orderStatus == "MISSING_ORDER_REFERENCE"

    with TestClient(app) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        # Scenario 1: Valid order reference ORD-88109 (extracted, approval-gated, normalized output, stays IN_PROGRESS)
        t_valid = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Order status check valid",
                "description": "Where is my order ORD-88109? Please provide tracking and delivery ETA.",
            },
        ).json()
        assert t_valid["category"] == "ORDER_STATUS"
        assert t_valid["order_reference"] == "ORD-88109"
        assert t_valid["requires_human_approval"] is True
        assert t_valid["status"] == "PENDING_APPROVAL"
        assert client.post(
            f"/api/admin/tickets/{t_valid['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup"},
        ).status_code == 400
        client.post(f"/api/admin/tickets/{t_valid['id']}/approve", headers=admin_headers, json={})
        client.post(
            f"/api/admin/tickets/{t_valid['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup"},
        )
        s_valid = client.post(f"/api/admin/tickets/{t_valid['id']}/execution/sync", headers=admin_headers).json()
        assert s_valid["execution_status"] == "SUCCEEDED"
        assert s_valid["status"] == "IN_PROGRESS"
        assert s_valid["latest_order_lookup"]["lookup_status"] == "FOUND"
        assert s_valid["latest_order_lookup"]["order_status"] == "In Transit"
        assert s_valid["latest_order_lookup"]["tracking_number"] == "1Z999AA10123456784"
        assert s_valid["execution_jobs"][0]["output_arguments"]["out_orderStatus"] == "In Transit"

        # Scenario 2: Invalid/unknown order reference ORD-00000 -> NOT_FOUND, status stays IN_PROGRESS
        t_invalid = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Order status check unknown",
                "description": "Please look up tracking for order ORD-00000.",
            },
        ).json()
        assert t_invalid["category"] == "ORDER_STATUS"
        assert t_invalid["order_reference"] == "ORD-00000"
        assert t_invalid["requires_human_approval"] is True
        client.post(f"/api/admin/tickets/{t_invalid['id']}/approve", headers=admin_headers, json={})
        client.post(
            f"/api/admin/tickets/{t_invalid['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup"},
        )
        s_invalid = client.post(f"/api/admin/tickets/{t_invalid['id']}/execution/sync", headers=admin_headers).json()
        assert s_invalid["execution_status"] == "SUCCEEDED"
        assert s_invalid["status"] == "IN_PROGRESS"
        assert s_invalid["latest_order_lookup"]["lookup_status"] == "NOT_FOUND"
        assert s_invalid["latest_order_lookup"]["order_status"] == "NOT FOUND"
        assert s_invalid["latest_order_lookup"]["tracking_number"] is None
        assert s_invalid["execution_jobs"][0]["output_arguments"]["out_orderStatus"] == "NOT FOUND"

        # Scenario 3: Missing order reference -> None preserved and dispatch blocked
        t_missing = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Where is my order package?",
                "description": "Can you share shipping tracking? I do not have any order number.",
            },
        ).json()
        assert t_missing["category"] == "ORDER_STATUS"
        assert t_missing["order_reference"] is None
        assert t_missing["requires_human_approval"] is True
        client.post(f"/api/admin/tickets/{t_missing['id']}/approve", headers=admin_headers, json={})
        prior_calls = len(captured_start_payloads)
        blocked_missing = client.post(
            f"/api/admin/tickets/{t_missing['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup"},
        )
        assert blocked_missing.status_code == 400
        assert blocked_missing.json()["error"]["code"] == "ORDER_REFERENCE_REQUIRED"
        assert len(captured_start_payloads) == prior_calls

        # Scenario 4: Lowercase reference ord-88109 via chat -> normalized to ORD-88109, executed, stays IN_PROGRESS
        chat_lower = client.post(
            "/api/chat/assist",
            headers=cust_headers,
            json={
                "message": "Hi team, where is my order ord-88109? Please check tracking ETA.",
                "order_reference": None,
                "auto_create_ticket": True,
            },
        )
        assert chat_lower.status_code == 200
        t_lower = chat_lower.json()["ticket"]
        assert t_lower["category"] == "ORDER_STATUS"
        assert t_lower["order_reference"] == "ORD-88109"
        assert t_lower["requires_human_approval"] is True
        client.post(f"/api/admin/tickets/{t_lower['id']}/approve", headers=admin_headers, json={})
        client.post(
            f"/api/admin/tickets/{t_lower['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup"},
        )
        assert json.loads(captured_start_payloads[-1]["startInfo"]["InputArguments"])["in_orderReference"] == "ORD-88109"
        s_lower = client.post(f"/api/admin/tickets/{t_lower['id']}/execution/sync", headers=admin_headers).json()
        assert s_lower["execution_status"] == "SUCCEEDED"
        assert s_lower["status"] == "IN_PROGRESS"
        assert s_lower["latest_order_lookup"]["lookup_status"] == "FOUND"

        # Scenario 5: Extra whitespace " ORD-88109 " -> trimmed/normalized to "ORD-88109" across ticket, UiPath, and mock catalog
        t_ws = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Whitespace order status check",
                "description": "Checking shipment status and carrier tracking number for my order.",
                "order_reference": " ORD-88109 ",
            },
        ).json()
        assert t_ws["category"] == "ORDER_STATUS"
        assert t_ws["order_reference"] == "ORD-88109"
        assert t_ws["requires_human_approval"] is True
        client.post(f"/api/admin/tickets/{t_ws['id']}/approve", headers=admin_headers, json={})
        client.post(
            f"/api/admin/tickets/{t_ws['id']}/execute",
            headers=admin_headers,
            json={"action": "order_status_lookup"},
        )
        assert json.loads(captured_start_payloads[-1]["startInfo"]["InputArguments"])["in_orderReference"] == "ORD-88109"
        s_ws = client.post(f"/api/admin/tickets/{t_ws['id']}/execution/sync", headers=admin_headers).json()
        assert s_ws["execution_status"] == "SUCCEEDED"
        assert s_ws["status"] == "IN_PROGRESS"
        assert s_ws["latest_order_lookup"]["lookup_status"] == "FOUND"

        # Also verify direct provider.dispatch trims whitespace in in_orderReference
        direct_res = asyncio.run(
            provider.dispatch(
                ticket_id="direct-ws-1",
                ticket_number="AF-DIRECT-1",
                category="ORDER_STATUS",
                action="order_status_lookup",
                approved_response="Approved",
                order_reference=" ORD-88109 ",
                approved_by_email="admin@agentflow.local",
            )
        )
        assert direct_res.status.value == "QUEUED"
        assert json.loads(captured_start_payloads[-1]["startInfo"]["InputArguments"])["in_orderReference"] == "ORD-88109"
