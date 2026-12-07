import asyncio
import json
from pathlib import Path
from urllib.parse import parse_qs

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.output_normalization import normalize_output_arguments
from app.main import create_app
from app.models.schemas import ExecutionStatus
from app.services.integrations.uipath_provider import UiPathOrchestratorProvider


def _uipath_settings(tmp_path: Path, configured: bool = True) -> Settings:
    return Settings(
        _env_file=None,
        storage_mode="local",
        auth_mode="local",
        ai_provider="heuristic",
        execution_provider="uipath" if configured else "none",
        local_sqlite_path=str(tmp_path / "uipath_test.db"),
        local_jwt_secret="test-secret-key-for-pytest-only-32bytes",
        uipath_base_url="https://cloud.uipath.com",
        uipath_organization_name="acme-org" if configured else "",
        uipath_tenant_name="DefaultTenant" if configured else "",
        uipath_client_id="mock-client-id" if configured else "",
        uipath_client_secret="super-secret-value-must-never-leak" if configured else "",
        uipath_folder_key="11111111-2222-3333-4444-555555555555" if configured else "",
        uipath_scope="OR.Execution OR.Jobs",
        uipath_timeout_seconds=10,
    )


def _auth_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_oauth_token_caching_and_expiry_refresh(tmp_path: Path) -> None:
    token_calls = 0
    release_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal token_calls, release_calls
        if request.url.path == "/acme-org/identity_/connect/token":
            token_calls += 1
            form = parse_qs(request.content.decode("utf-8"))
            assert form["grant_type"] == ["client_credentials"]
            assert form["scope"] == ["OR.Execution OR.Jobs"]
            assert form["client_id"] == ["mock-client-id"]
            assert form["client_secret"] == ["super-secret-value-must-never-leak"]
            return httpx.Response(
                200,
                json={"access_token": f"token-{token_calls}", "expires_in": 3600, "token_type": "Bearer"},
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            release_calls += 1
            assert request.headers.get("X-UIPATH-FolderKey") == "11111111-2222-3333-4444-555555555555"
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "Id": 101,
                            "Key": "rel-key-abc",
                            "Name": "RefundVerification_Prod",
                            "ProcessKey": "RefundVerification",
                            "ProcessVersion": "1.2.0",
                            "Description": "Verifies duplicate charges",
                        }
                    ]
                },
            )
        return httpx.Response(404)

    provider = UiPathOrchestratorProvider(
        settings=_uipath_settings(tmp_path),
        transport=httpx.MockTransport(handler),
    )

    # First call acquires token + lists releases
    r1 = asyncio.run(provider.list_processes())
    assert len(r1) == 1
    assert r1[0].name == "RefundVerification_Prod"
    assert token_calls == 1
    assert release_calls == 1

    # Second call reuses cached token
    r2 = asyncio.run(provider.list_processes())
    assert len(r2) == 1
    assert token_calls == 1
    assert release_calls == 2

    # Force expiry -> refreshes token
    provider._token_expires_at = 0.0
    asyncio.run(provider.list_processes())
    assert token_calls == 2


def test_oauth_401_triggers_single_refresh_retry(tmp_path: Path) -> None:
    token_calls = 0
    jobs_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal token_calls, jobs_calls
        if request.url.path == "/acme-org/identity_/connect/token":
            token_calls += 1
            return httpx.Response(200, json={"access_token": f"tok-{token_calls}", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs(5001)":
            jobs_calls += 1
            if request.headers.get("Authorization") == "Bearer tok-1":
                return httpx.Response(401, json={"message": "Expired"})
            return httpx.Response(
                200,
                json={
                    "Id": 5001,
                    "Key": "job-guid-5001",
                    "ReleaseName": "OrderStatusLookup",
                    "State": "Running",
                    "Info": "Processing step 2",
                    "HostMachineName": "ROBOT-01",
                },
            )
        return httpx.Response(404)

    provider = UiPathOrchestratorProvider(
        settings=_uipath_settings(tmp_path),
        transport=httpx.MockTransport(handler),
    )

    job = asyncio.run(provider.get_job_status("5001"))
    assert token_calls == 2
    assert jobs_calls == 2
    assert job.execution_status == ExecutionStatus.RUNNING
    assert job.uipath_state == "Running"
    assert job.host_machine == "ROBOT-01"


def test_unconfigured_uipath_health_reports_missing_fields_without_secrets(tmp_path: Path) -> None:
    settings = _uipath_settings(tmp_path, configured=False)
    app = create_app(settings_override=settings)
    with TestClient(app) as client:
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")

        # Customer forbidden
        assert client.get("/api/admin/integrations/uipath/health", headers=cust_headers).status_code == 403

        health = client.get("/api/admin/integrations/uipath/health", headers=admin_headers)
        assert health.status_code == 200
        body = health.json()
        assert body["configured"] is False
        assert body["connected"] is False
        assert body["token_acquired"] is False
        assert "UIPATH_CLIENT_SECRET" in body["missing_fields"]
        assert "UIPATH_FOLDER_KEY" in body["missing_fields"]


def test_uipath_timeout_and_error_handling_never_leaks_secret(tmp_path: Path) -> None:
    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Simulated Orchestrator timeout", request=request)

    settings = _uipath_settings(tmp_path)
    provider = UiPathOrchestratorProvider(
        settings=settings,
        transport=httpx.MockTransport(failing_handler),
    )
    app = create_app(
        settings_override=settings,
        execution_provider_override=provider,
        uipath_provider_override=provider,
    )

    with TestClient(app) as client:
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")
        res = client.get("/api/admin/integrations/uipath/health", headers=admin_headers)
        assert res.status_code == 200
        data = res.json()
        assert data["configured"] is True
        assert data["connected"] is False
        assert "timed out" in (data["error"] or "").lower()
        assert "super-secret-value-must-never-leak" not in json.dumps(data)


def test_human_approval_gate_and_job_status_sync_workflow(tmp_path: Path) -> None:
    job_state = "Pending"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal job_state
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "valid-tok", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(
                200,
                json={"value": [{"Id": 1, "Key": "rel-refund-01", "Name": "BillingAudit", "ProcessVersion": "1.0.0"}]},
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs/UiPath.Server.Configuration.OData.StartJobs":
            payload = json.loads(request.content.decode("utf-8"))
            assert payload["startInfo"]["ReleaseKey"] == "rel-refund-01"
            return httpx.Response(
                201,
                json={"value": [{"Id": 9001, "Key": "job-9001", "State": "Pending"}]},
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs(9001)":
            return httpx.Response(
                200,
                json={"Id": 9001, "Key": "job-9001", "ReleaseName": "BillingAudit", "State": job_state},
            )
        return httpx.Response(404)

    settings = _uipath_settings(tmp_path)
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(handler))
    app = create_app(
        settings_override=settings,
        execution_provider_override=provider,
        uipath_provider_override=provider,
    )

    with TestClient(app) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        # Health endpoint verifies connection and lists processes
        uipath_health = client.get("/api/admin/integrations/uipath/health", headers=admin_headers)
        assert uipath_health.status_code == 200
        assert uipath_health.json()["connected"] is True
        assert uipath_health.json()["releases_count"] == 1

        # Create a general ticket (does NOT auto-trigger approval) -> execute MUST still be blocked!
        general = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Account onboarding question",
                "description": "What are your enterprise support hours for onboarding?",
            },
        ).json()
        blocked = client.post(
            f"/api/admin/tickets/{general['id']}/execute",
            headers=admin_headers,
            json={"release_key": "rel-refund-01"},
        )
        assert blocked.status_code == 400
        assert blocked.json()["error"]["code"] == "APPROVAL_REQUIRED"

        # Approve ticket first
        client.post(
            f"/api/admin/tickets/{general['id']}/approve",
            headers=admin_headers,
            json={"response_text": "Approved for onboarding check."},
        )

        # Calling execute WITHOUT release_key fails and blocks retry unless allow_retry=True
        no_release = client.post(
            f"/api/admin/tickets/{general['id']}/execute",
            headers=admin_headers,
            json={"action": "dispatch_automation"},
        )
        assert no_release.status_code == 200
        assert no_release.json()["execution_status"] == "FAILED"
        assert "ReleaseKey" in (no_release.json()["execution_result"] or "")

        retry_unconfirmed = client.post(
            f"/api/admin/tickets/{general['id']}/execute",
            headers=admin_headers,
            json={"action": "run_onboarding_check", "release_key": "rel-refund-01"},
        )
        assert retry_unconfirmed.status_code == 409
        assert retry_unconfirmed.json()["error"]["code"] == "RETRY_CONFIRMATION_REQUIRED"

        # Calling execute WITH explicit release_key and allow_retry=True queues job -> QUEUED (NOT SUCCEEDED!)
        queued = client.post(
            f"/api/admin/tickets/{general['id']}/execute",
            headers=admin_headers,
            json={"action": "run_onboarding_check", "release_key": "rel-refund-01", "allow_retry": True},
        )
        assert queued.status_code == 200
        q_data = queued.json()
        assert q_data["execution_status"] == "QUEUED"
        assert q_data["external_job_id"] == "9001"
        assert len(q_data["execution_jobs"]) == 2

        # Sync while Faulted -> FAILED
        job_state = "Faulted"
        faulted = client.post(
            f"/api/admin/tickets/{general['id']}/execution/sync",
            headers=admin_headers,
        )
        assert faulted.status_code == 200
        assert faulted.json()["execution_status"] == "FAILED"

        # Sync only reports SUCCEEDED when UiPath confirms Successful
        job_state = "Successful"
        succeeded = client.post(
            f"/api/admin/tickets/{general['id']}/execution/sync",
            headers=admin_headers,
        )
        assert succeeded.status_code == 200
        assert succeeded.json()["execution_status"] == "SUCCEEDED"


def test_uipath_urls_and_config_validation_guards(tmp_path: Path) -> None:
    valid_settings = _uipath_settings(tmp_path)
    valid_provider = UiPathOrchestratorProvider(settings=valid_settings)
    assert valid_provider.token_url == "https://cloud.uipath.com/acme-org/identity_/connect/token"
    assert (
        valid_provider.orchestrator_odata_url
        == "https://cloud.uipath.com/acme-org/DefaultTenant/orchestrator_/odata"
    )
    assert valid_provider._folder_headers() == {
        "X-UIPATH-FolderKey": "11111111-2222-3333-4444-555555555555"
    }

    # Reject UIPATH_BASE_URL that includes org/orchestrator path
    bad_base = valid_settings.model_copy(
        update={"uipath_base_url": "https://cloud.uipath.com/acme-org/DefaultTenant/orchestrator_"}
    )
    bad_base_health = asyncio.run(UiPathOrchestratorProvider(settings=bad_base).check_health())
    assert bad_base_health.configured is False
    assert bad_base_health.connected is False
    assert "UIPATH_BASE_URL" in (bad_base_health.error or "")

    # Reject non-UUID UIPATH_FOLDER_KEY (e.g., folder display name or numeric tenant ID)
    for invalid_key in ("Shared", "123456"):
        bad_folder = valid_settings.model_copy(update={"uipath_folder_key": invalid_key})
        bad_folder_health = asyncio.run(UiPathOrchestratorProvider(settings=bad_folder).check_health())
        assert bad_folder_health.configured is False
        assert bad_folder_health.connected is False
        assert "UIPATH_FOLDER_KEY" in (bad_folder_health.error or "")


def test_list_folders_and_shared_folder_diagnostic_without_folder_key(tmp_path: Path) -> None:
    from scripts.diagnose_uipath_shared_folder import find_shared_folder, format_folder_report

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(
                200,
                json={"access_token": "secret-access-token-xyz", "expires_in": 3600},
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Folders":
            assert request.method == "GET"
            assert "X-UIPATH-FolderKey" not in request.headers
            assert request.headers.get("Authorization") == "Bearer secret-access-token-xyz"
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "Id": 1001,
                            "Key": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                            "DisplayName": "Shared",
                        },
                        {
                            "Id": 1002,
                            "Key": "99999999-8888-7777-6666-555555555555",
                            "DisplayName": "Finance Ops",
                        },
                    ]
                },
            )
        return httpx.Response(404)

    # Works even before UIPATH_FOLDER_KEY is set
    settings = _uipath_settings(tmp_path).model_copy(update={"uipath_folder_key": ""})
    provider = UiPathOrchestratorProvider(
        settings=settings,
        transport=httpx.MockTransport(handler),
    )

    folders = asyncio.run(provider.list_folders())
    assert len(folders) == 2
    shared = find_shared_folder(folders)
    assert shared is not None
    assert shared.display_name == "Shared"
    assert shared.id == 1001
    assert shared.key == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

    report = format_folder_report(folders)
    assert "DisplayName: Shared" in report
    assert "Id: 1001" in report
    assert "Key: aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee" in report
    assert "secret-access-token-xyz" not in report
    assert "mock-client-id" not in report
    assert "super-secret-value-must-never-leak" not in report


def test_configurable_uipath_scope_override(tmp_path: Path) -> None:
    observed_scopes: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acme-org/identity_/connect/token":
            form = parse_qs(request.content.decode("utf-8"))
            observed_scopes.extend(form.get("scope", []))
            return httpx.Response(200, json={"access_token": "tok-custom", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(200, json={"value": []})
        return httpx.Response(404)

    custom_settings = _uipath_settings(tmp_path).model_copy(
        update={"uipath_scope": "  OR.Default   OR.Folders.Read  "}
    )
    provider = UiPathOrchestratorProvider(
        settings=custom_settings,
        transport=httpx.MockTransport(handler),
    )
    health = asyncio.run(provider.check_health())
    assert health.connected is True
    assert health.token_scope == "OR.Default OR.Folders.Read"
    assert observed_scopes == ["OR.Default OR.Folders.Read"]


def test_health_and_process_discovery_success_with_folder_name_and_sync_time(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-live-mock", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Folders":
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "Id": 5138473,
                            "Key": "11111111-2222-3333-4444-555555555555",
                            "DisplayName": "Shared",
                        }
                    ]
                },
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "Id": 77,
                            "Key": "rel-77",
                            "Name": "InvoiceRefundReview",
                            "ProcessKey": "InvoiceRefundReview",
                            "ProcessVersion": "2.1.0",
                            "Description": "Reviews duplicate invoice alerts",
                        }
                    ]
                },
            )
        return httpx.Response(404)

    settings = _uipath_settings(tmp_path)
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(handler))
    app = create_app(
        settings_override=settings,
        execution_provider_override=provider,
        uipath_provider_override=provider,
    )

    with TestClient(app) as client:
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")
        health_resp = client.get("/api/admin/integrations/uipath/health", headers=admin_headers)
        assert health_resp.status_code == 200
        h = health_resp.json()
        assert h["configured"] is True
        assert h["token_acquired"] is True
        assert h["connected"] is True
        assert h["tenant_name"] == "DefaultTenant"
        assert h["folder_name"] == "Shared"
        assert h["releases_count"] == 1
        assert h["releases"][0]["name"] == "InvoiceRefundReview"
        assert h["last_synced_at"] is not None
        assert h["error"] is None
        assert "tok-live-mock" not in json.dumps(h)
        assert "super-secret-value-must-never-leak" not in json.dumps(h)

        proc_resp = client.get("/api/admin/integrations/uipath/processes", headers=admin_headers)
        assert proc_resp.status_code == 200
        assert len(proc_resp.json()) == 1
        assert proc_resp.json()[0]["key"] == "rel-77"


def test_orchestrator_authorization_failure_403_and_missing_folder_key(tmp_path: Path) -> None:
    def forbidden_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-403-test", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(403, json={"message": "You are not authorized!", "errorCode": 0})
        return httpx.Response(404)

    settings = _uipath_settings(tmp_path)
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(forbidden_handler))
    app = create_app(
        settings_override=settings,
        execution_provider_override=provider,
        uipath_provider_override=provider,
    )

    with TestClient(app) as client:
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")
        health = client.get("/api/admin/integrations/uipath/health", headers=admin_headers)
        assert health.status_code == 200
        h = health.json()
        assert h["configured"] is True
        assert h["token_acquired"] is True
        assert h["connected"] is False
        assert h["last_synced_at"] is None
        assert "403" in (h["error"] or "")
        assert "You are not authorized!" in (h["error"] or "")

        proc_err = client.get("/api/admin/integrations/uipath/processes", headers=admin_headers)
        assert proc_err.status_code == 502
        assert proc_err.json()["error"]["code"] == "UIPATH_API_ERROR"

    # Missing folder key reports unconfigured and blocks folder-scoped list_processes
    missing_folder = settings.model_copy(update={"uipath_folder_key": ""})
    missing_provider = UiPathOrchestratorProvider(settings=missing_folder)
    missing_health = asyncio.run(missing_provider.check_health())
    assert missing_health.configured is False
    assert missing_health.connected is False
    assert missing_health.folder_configured is False
    assert "UIPATH_FOLDER_KEY" in missing_health.missing_fields


def test_zero_available_releases_is_valid_connected_state(tmp_path: Path) -> None:
    def empty_releases_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-empty", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Folders":
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "Id": 5138473,
                            "Key": "11111111-2222-3333-4444-555555555555",
                            "DisplayName": "Shared",
                        }
                    ]
                },
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(200, json={"value": []})
        return httpx.Response(404)

    settings = _uipath_settings(tmp_path)
    provider = UiPathOrchestratorProvider(
        settings=settings,
        transport=httpx.MockTransport(empty_releases_handler),
    )
    health = asyncio.run(provider.check_health())
    assert health.configured is True
    assert health.token_acquired is True
    assert health.connected is True
    assert health.folder_name == "Shared"
    assert health.releases_count == 0
    assert health.releases == []
    assert health.error is None
    assert health.last_synced_at is not None


def test_phase3_startjobs_payload_invalid_release_and_stopjob_and_retry_history(tmp_path: Path) -> None:
    captured_start_payloads: list[dict[str, object]] = []
    captured_stop_strategies: list[str] = []
    current_job_state = "Pending"
    current_output_args: str | None = None
    current_info: str | None = None
    next_job_id = 7000

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal next_job_id
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-phase3", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "Id": 12,
                            "Key": "rel-valid-guid-01",
                            "Name": "RefundVerificationProcess",
                            "ProcessKey": "RefundVerificationProcess",
                            "ProcessVersion": "1.0.3",
                        }
                    ]
                },
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs/UiPath.Server.Configuration.OData.StartJobs":
            body = json.loads(request.content.decode("utf-8"))
            captured_start_payloads.append(body)
            next_job_id += 1
            return httpx.Response(
                201,
                json={
                    "value": [
                        {
                            "Id": next_job_id,
                            "Key": f"job-guid-{next_job_id}",
                            "ReleaseName": "RefundVerificationProcess",
                            "State": "Pending",
                        }
                    ]
                },
            )
        if request.url.path.endswith("/UiPath.Server.Configuration.OData.StopJob"):
            body = json.loads(request.content.decode("utf-8"))
            captured_stop_strategies.append(str(body.get("strategy")))
            return httpx.Response(200, json={})
        if request.url.path.startswith("/acme-org/DefaultTenant/orchestrator_/odata/Jobs("):
            jid = request.url.path.split("Jobs(")[1].rstrip(")")
            return httpx.Response(
                200,
                json={
                    "Id": int(jid),
                    "Key": f"job-guid-{jid}",
                    "ReleaseKey": "rel-valid-guid-01",
                    "ReleaseName": "RefundVerificationProcess",
                    "State": current_job_state,
                    "Info": current_info,
                    "OutputArguments": current_output_args,
                },
            )
        return httpx.Response(404)

    settings = _uipath_settings(tmp_path)
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(handler))
    app = create_app(
        settings_override=settings,
        execution_provider_override=provider,
        uipath_provider_override=provider,
    )

    with TestClient(app) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        # Create refund ticket (requires approval)
        ticket = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Double charge refund ORD-9901",
                "description": "We were double charged $800 on ORD-9901.",
                "order_reference": "ORD-9901",
            },
        ).json()
        original_ai_draft = ticket["suggested_response"]

        # Unapproved execution blocked
        unapproved = client.post(
            f"/api/admin/tickets/{ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "verify_refund", "release_key": "rel-valid-guid-01"},
        )
        assert unapproved.status_code == 400
        assert unapproved.json()["error"]["code"] == "APPROVAL_REQUIRED"

        # Approve ticket
        edited_msg = "Approved for billing verification on ORD-9901."
        client.post(
            f"/api/admin/tickets/{ticket['id']}/approve",
            headers=admin_headers,
            json={"response_text": edited_msg},
        )

        # Invalid/non-deployed ReleaseKey fails BEFORE calling StartJobs
        bad_rel = client.post(
            f"/api/admin/tickets/{ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "verify_refund", "release_key": "non-existent-release"},
        )
        assert bad_rel.status_code == 200
        assert bad_rel.json()["execution_status"] == "FAILED"
        assert len(captured_start_payloads) == 0

        # Attempt #2 (retry with valid ReleaseKey) -> calls StartJobs with ModernJobsCount & in_* args
        exec1 = client.post(
            f"/api/admin/tickets/{ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "verify_refund", "release_key": "rel-valid-guid-01", "allow_retry": True},
        )
        assert exec1.status_code == 200
        assert exec1.json()["execution_status"] == "QUEUED"
        assert exec1.json()["external_job_id"] == "7001"
        assert len(captured_start_payloads) == 1

        start_info = captured_start_payloads[0]["startInfo"]
        assert start_info["ReleaseKey"] == "rel-valid-guid-01"
        assert start_info["Strategy"] == "ModernJobsCount"
        assert start_info["JobsCount"] == 1
        assert start_info["RuntimeType"] == "Serverless"
        in_args = json.loads(start_info["InputArguments"])
        assert in_args["in_ticketId"] == ticket["id"]
        assert in_args["in_ticketNumber"] == ticket["ticket_number"]
        assert in_args["in_orderReference"] == "ORD-9901"
        assert in_args["in_approvedByEmail"] == "admin@agentflow.local"

        # Duplicate dispatch while QUEUED must return 409
        dup_active = client.post(
            f"/api/admin/tickets/{ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "verify_refund", "release_key": "rel-valid-guid-01", "allow_retry": True},
        )
        assert dup_active.status_code == 409
        assert dup_active.json()["error"]["code"] == "EXECUTION_ALREADY_ACTIVE"

        # Cancel active job via StopJob -> Stopped -> CANCELLED
        current_job_state = "Stopped"
        cancelled = client.post(
            f"/api/admin/tickets/{ticket['id']}/execution/cancel",
            headers=admin_headers,
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["execution_status"] == "CANCELLED"
        assert captured_stop_strategies == ["Cancel"]

        # Retry after CANCELLED -> Attempt #3 -> Succeeds with OutputArguments
        exec2 = client.post(
            f"/api/admin/tickets/{ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "verify_refund", "release_key": "rel-valid-guid-01", "allow_retry": True},
        )
        assert exec2.status_code == 200
        assert exec2.json()["external_job_id"] == "7002"

        current_job_state = "Successful"
        current_output_args = json.dumps(
            {"out_status": "VERIFIED", "out_summary": "Duplicate invoice confirmed", "out_referenceId": "TXN-881"}
        )
        synced = client.post(
            f"/api/admin/tickets/{ticket['id']}/execution/sync",
            headers=admin_headers,
        )
        assert synced.status_code == 200
        s_data = synced.json()
        assert s_data["execution_status"] == "SUCCEEDED"
        # Successful execution must NOT auto-resolve the ticket!
        assert s_data["status"] == "IN_PROGRESS"
        # Original AI draft and approval audit remain untouched
        assert s_data["suggested_response"] == original_ai_draft
        assert len(s_data["approval_audits"]) == 1
        assert s_data["approval_audits"][0]["edited_response"] == edited_msg

        # Parsed OutputArguments persisted on latest execution_jobs snapshot, and all prior attempts preserved
        jobs_resp = client.get(f"/api/admin/tickets/{ticket['id']}/execution/jobs", headers=admin_headers)
        assert jobs_resp.status_code == 200
        jobs = jobs_resp.json()
        assert len(jobs) >= 4
        assert jobs[0]["output_arguments"]["out_referenceId"] == "TXN-881"
        assert {j["attempt_number"] for j in jobs} == {1, 2, 3}

        # Duplicate dispatch while SUCCEEDED must return 409
        dup_done = client.post(
            f"/api/admin/tickets/{ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "verify_refund", "release_key": "rel-valid-guid-01", "allow_retry": True},
        )
        assert dup_done.status_code == 409
        assert dup_done.json()["error"]["code"] == "EXECUTION_ALREADY_SUCCEEDED"


def test_simultaneous_duplicate_execution_submissions_allow_only_one(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    start_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal start_calls
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-race", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(
                200,
                json={"value": [{"Id": 1, "Key": "rel-race-01", "Name": "RaceCheck", "ProcessVersion": "1.0"}]},
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs/UiPath.Server.Configuration.OData.StartJobs":
            start_calls += 1
            return httpx.Response(
                201,
                json={"value": [{"Id": 8100, "Key": "job-race-8100", "State": "Pending"}]},
            )
        return httpx.Response(404)

    settings = _uipath_settings(tmp_path)
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(handler))
    app = create_app(
        settings_override=settings,
        execution_provider_override=provider,
        uipath_provider_override=provider,
    )

    with TestClient(app) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        ticket = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Concurrent execution test",
                "description": "Refund request for $550 duplicate charge.",
            },
        ).json()
        client.post(
            f"/api/admin/tickets/{ticket['id']}/approve",
            headers=admin_headers,
            json={"response_text": "Approved for concurrent test."},
        )

        def fire() -> int:
            r = client.post(
                f"/api/admin/tickets/{ticket['id']}/execute",
                headers=admin_headers,
                json={"action": "verify_refund", "release_key": "rel-race-01"},
            )
            return r.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(lambda _: fire(), range(2)))

        assert sorted(statuses) == [200, 409]
        assert start_calls == 1


def test_startjobs_respects_configured_uipath_runtime_type(tmp_path: Path) -> None:
    import asyncio

    captured_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-rt", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(
                200,
                json={"value": [{"Id": 1, "Key": "rel-rt-01", "Name": "RuntimeTest", "ProcessVersion": "1.0"}]},
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs/UiPath.Server.Configuration.OData.StartJobs":
            captured_payloads.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(
                201,
                json={"value": [{"Id": 9100, "Key": "job-rt-9100", "State": "Pending"}]},
            )
        return httpx.Response(404)

    settings = _uipath_settings(tmp_path).model_copy(update={"uipath_runtime_type": "Unattended"})
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(handler))

    result = asyncio.run(
        provider.dispatch(
            ticket_id="t-rt-1",
            ticket_number="TKT-9001",
            category="refund",
            action="verify_refund",
            approved_response="Approved",
            order_reference="ORD-1",
            release_key="rel-rt-01",
            approved_by_email="admin@agentflow.local",
        )
    )

    assert result.external_job_id == "9100"
    assert len(captured_payloads) == 1
    assert captured_payloads[0]["startInfo"]["RuntimeType"] == "Unattended"


def test_output_argument_normalization_unwraps_escaped_quotes_safely() -> None:
    # Real UiPath OutputArguments pattern from job 767326150
    raw_uipath = json.dumps(
        {
            "out_referenceId": "AF-2026-10006",
            "out_status": '"COMPLETED"',
            "out_summary": '"AgentFlow ticket successfully validated by UiPath"',
        }
    )
    parsed = normalize_output_arguments(raw_uipath)
    assert parsed == {
        "out_referenceId": "AF-2026-10006",
        "out_status": "COMPLETED",
        "out_summary": "AgentFlow ticket successfully validated by UiPath",
    }

    # Doubly serialized outer dict + nested JSON + legitimate string values preserved intact
    double_encoded_outer = json.dumps(
        json.dumps(
            {
                "out_code": '"OK"',
                "out_quote_inside": '"He said \\"COMPLETED\\" today"',
                "out_prose": 'Say "Hello" to customer',
                "out_two_quotes": '"Alpha" and "Beta"',
                "out_numeric_id": "00123",
                "out_bool_str": "true",
                "out_spaced": "  keep spacing  ",
                "out_nested_obj": '{"nested_status": "\\"VERIFIED\\"", "items": ["\\"ONE\\"", "TWO"]}',
            }
        )
    )
    normalized = normalize_output_arguments(double_encoded_outer)
    assert normalized == {
        "out_code": "OK",
        "out_quote_inside": 'He said "COMPLETED" today',
        "out_prose": 'Say "Hello" to customer',
        "out_two_quotes": '"Alpha" and "Beta"',
        "out_numeric_id": "00123",
        "out_bool_str": "true",
        "out_spaced": "  keep spacing  ",
        "out_nested_obj": {"nested_status": "VERIFIED", "items": ["ONE", "TWO"]},
    }

    # Invalid/whitespace payloads degrade cleanly
    assert normalize_output_arguments(None) == {}
    assert normalize_output_arguments("   ") == {}
    assert normalize_output_arguments("{not-json") == {}


def test_legacy_escaped_output_arguments_read_cleanly_and_sync_without_auto_resolve(tmp_path: Path) -> None:
    import sqlite3

    live_output = json.dumps(
        {
            "out_referenceId": "AF-2026-10006",
            "out_status": '"COMPLETED"',
            "out_summary": '"AgentFlow ticket successfully validated by UiPath"',
        }
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-legacy", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs(767326150)":
            return httpx.Response(
                200,
                json={
                    "Id": 767326150,
                    "Key": "job-key-767326150",
                    "ReleaseKey": "rel-legacy-01",
                    "ReleaseName": "AgentFlow_TicketProcessor",
                    "State": "Successful",
                    "Info": "Job completed",
                    "OutputArguments": live_output,
                    "StartTime": "2026-12-07T10:02:14Z",
                    "EndTime": "2026-12-07T10:02:17Z",
                },
            )
        return httpx.Response(404)

    settings = _uipath_settings(tmp_path)
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(handler))
    app = create_app(
        settings_override=settings,
        execution_provider_override=provider,
        uipath_provider_override=provider,
    )

    with TestClient(app) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        ticket = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Legacy normalized read test",
                "description": "Refund request for $200 duplicate billing.",
            },
        ).json()
        client.post(
            f"/api/admin/tickets/{ticket['id']}/approve",
            headers=admin_headers,
            json={"response_text": "Approved response text."},
        )

        # Seed a legacy persisted execution_jobs row containing escaped quotes (like 767326150)
        raw_legacy_json = json.dumps(
            {
                "out_referenceId": "AF-2026-10006",
                "out_status": '"COMPLETED"',
                "out_summary": '"AgentFlow ticket successfully validated by UiPath"',
            }
        )
        with sqlite3.connect(settings.local_sqlite_path) as conn:
            conn.execute(
                "UPDATE tickets SET execution_status = 'SUCCEEDED', execution_provider = 'uipath', external_job_id = '767326150' WHERE id = ?",
                (ticket["id"],),
            )
            conn.execute(
                """
                INSERT INTO execution_jobs (
                    id, ticket_id, attempt_number, provider, external_job_id, external_job_key,
                    release_key, process_name, action, admin_user_id, admin_email, admin_name,
                    status, output_arguments, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "legacy-job-row-1",
                    ticket["id"],
                    1,
                    "uipath",
                    "767326150",
                    "job-key-767326150",
                    "rel-legacy-01",
                    "AgentFlow_TicketProcessor",
                    "dispatch_automation",
                    "admin-1",
                    "admin@agentflow.local",
                    "Admin",
                    "SUCCEEDED",
                    raw_legacy_json,
                    "2026-12-07T10:02:18+00:00",
                ),
            )

        # Reading via API returns cleanly normalized structured JSON without mutating raw SQLite row
        jobs = client.get(f"/api/admin/tickets/{ticket['id']}/execution/jobs", headers=admin_headers).json()
        assert len(jobs) == 1
        assert jobs[0]["output_arguments"] == {
            "out_referenceId": "AF-2026-10006",
            "out_status": "COMPLETED",
            "out_summary": "AgentFlow ticket successfully validated by UiPath",
        }

        with sqlite3.connect(settings.local_sqlite_path) as conn:
            stored_raw = conn.execute(
                "SELECT output_arguments FROM execution_jobs WHERE id = 'legacy-job-row-1'"
            ).fetchone()[0]
            assert stored_raw == raw_legacy_json

        # Re-syncing idempotently matches normalized output, avoids duplicate rows, and never auto-resolves ticket
        synced = client.post(f"/api/admin/tickets/{ticket['id']}/execution/sync", headers=admin_headers).json()
        assert synced["execution_status"] == "SUCCEEDED"
        assert synced["status"] == "IN_PROGRESS"
        assert len(synced["execution_jobs"]) == 1
        assert synced["execution_jobs"][0]["output_arguments"] == {
            "out_referenceId": "AF-2026-10006",
            "out_status": "COMPLETED",
            "out_summary": "AgentFlow ticket successfully validated by UiPath",
        }


def test_sync_tracks_queued_running_failed_transitions_with_fallback_error_and_retry(tmp_path: Path) -> None:
    job_counter = 8500
    state_by_job: dict[str, str] = {}
    info_by_job: dict[str, str | None] = {}
    output_by_job: dict[str, str | None] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal job_counter
        if request.url.path == "/acme-org/identity_/connect/token":
            return httpx.Response(200, json={"access_token": "tok-sync", "expires_in": 3600})
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Releases":
            return httpx.Response(
                200,
                json={"value": [{"Id": 1, "Key": "rel-sync-01", "Name": "TicketProcessor", "ProcessVersion": "1.0"}]},
            )
        if request.url.path == "/acme-org/DefaultTenant/orchestrator_/odata/Jobs/UiPath.Server.Configuration.OData.StartJobs":
            job_counter += 1
            jid = str(job_counter)
            state_by_job[jid] = "Pending"
            info_by_job[jid] = None
            output_by_job[jid] = None
            return httpx.Response(
                201,
                json={"value": [{"Id": job_counter, "Key": f"key-{jid}", "ReleaseName": "TicketProcessor", "State": "Pending"}]},
            )
        for jid in list(state_by_job):
            if request.url.path == f"/acme-org/DefaultTenant/orchestrator_/odata/Jobs({jid})":
                return httpx.Response(
                    200,
                    json={
                        "Id": int(jid),
                        "Key": f"key-{jid}",
                        "ReleaseKey": "rel-sync-01",
                        "ReleaseName": "TicketProcessor",
                        "State": state_by_job[jid],
                        "Info": info_by_job[jid],
                        "OutputArguments": output_by_job[jid],
                        "StartTime": "2026-12-07T10:10:00Z",
                        "EndTime": "2026-12-07T10:10:05Z" if state_by_job[jid] in ("Faulted", "Successful") else None,
                    },
                )
        return httpx.Response(404)

    settings = _uipath_settings(tmp_path)
    provider = UiPathOrchestratorProvider(settings=settings, transport=httpx.MockTransport(handler))
    app = create_app(
        settings_override=settings,
        execution_provider_override=provider,
        uipath_provider_override=provider,
    )

    with TestClient(app) as client:
        cust_headers = _auth_headers(client, "customer@acme.example", "CustomerPass123!")
        admin_headers = _auth_headers(client, "admin@agentflow.local", "AdminPass123!")

        ticket = client.post(
            "/api/tickets",
            headers=cust_headers,
            json={
                "subject": "Lifecycle state tracking test",
                "description": "Refund request for $450 double debit.",
            },
        ).json()

        # Human approval gate blocks dispatch prior to approval
        unapproved = client.post(
            f"/api/admin/tickets/{ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "verify_refund", "release_key": "rel-sync-01"},
        )
        assert unapproved.status_code == 400
        assert unapproved.json()["error"]["code"] == "APPROVAL_REQUIRED"

        client.post(
            f"/api/admin/tickets/{ticket['id']}/approve",
            headers=admin_headers,
            json={"response_text": "Approved for automation."},
        )

        # Attempt #1: QUEUED -> RUNNING -> FAILED (even when UiPath Info is None)
        d1 = client.post(
            f"/api/admin/tickets/{ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "verify_refund", "release_key": "rel-sync-01"},
        )
        assert d1.status_code == 200
        assert d1.json()["execution_status"] == "QUEUED"

        state_by_job["8501"] = "Running"
        s_running = client.post(f"/api/admin/tickets/{ticket['id']}/execution/sync", headers=admin_headers)
        assert s_running.status_code == 200
        assert s_running.json()["execution_status"] == "RUNNING"
        assert s_running.json()["status"] == "IN_PROGRESS"

        state_by_job["8501"] = "Faulted"
        s_failed = client.post(f"/api/admin/tickets/{ticket['id']}/execution/sync", headers=admin_headers)
        assert s_failed.status_code == 200
        assert s_failed.json()["execution_status"] == "FAILED"
        assert s_failed.json()["execution_jobs"][0]["error_details"] == "UiPath job 8501 ended in state 'Faulted'."

        # Retry without allow_retry must be rejected; retry with allow_retry=True succeeds cleanly
        blocked_retry = client.post(
            f"/api/admin/tickets/{ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "verify_refund", "release_key": "rel-sync-01"},
        )
        assert blocked_retry.status_code == 409
        assert blocked_retry.json()["error"]["code"] == "RETRY_CONFIRMATION_REQUIRED"

        d2 = client.post(
            f"/api/admin/tickets/{ticket['id']}/execute",
            headers=admin_headers,
            json={"action": "verify_refund", "release_key": "rel-sync-01", "allow_retry": True},
        )
        assert d2.status_code == 200
        assert d2.json()["external_job_id"] == "8502"

        state_by_job["8502"] = "Successful"
        info_by_job["8502"] = "Job completed"
        output_by_job["8502"] = json.dumps(
            {
                "out_referenceId": ticket["ticket_number"],
                "out_status": '"COMPLETED"',
                "out_summary": '"Validated without auto-resolve"',
            }
        )
        s_done = client.post(f"/api/admin/tickets/{ticket['id']}/execution/sync", headers=admin_headers)
        assert s_done.status_code == 200
        done_body = s_done.json()
        assert done_body["execution_status"] == "SUCCEEDED"
        # Successful execution must NEVER auto-resolve the ticket
        assert done_body["status"] == "IN_PROGRESS"

        history_statuses = [(j["attempt_number"], j["status"]) for j in done_body["execution_jobs"]]
        assert history_statuses == [
            (2, "SUCCEEDED"),
            (2, "QUEUED"),
            (1, "FAILED"),
            (1, "RUNNING"),
            (1, "QUEUED"),
        ]
        assert done_body["execution_jobs"][0]["output_arguments"] == {
            "out_referenceId": ticket["ticket_number"],
            "out_status": "COMPLETED",
            "out_summary": "Validated without auto-resolve",
        }
