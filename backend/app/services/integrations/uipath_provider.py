import asyncio
import json
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import ExternalServiceError
from app.core.output_normalization import (
    normalize_output_arguments,
    parse_output_arguments_with_status,
)
from app.models.schemas import (
    ExecutionStatus,
    UiPathConnectionStatusOut,
    UiPathFolderOut,
    UiPathJobStatusOut,
    UiPathReleaseOut,
)
from app.services.integrations.execution import ExecutionDispatchResult, ExternalExecutionProvider

logger = logging.getLogger("agentflow.uipath")

_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

_UIPATH_STATE_MAP: dict[str, ExecutionStatus] = {
    "pending": ExecutionStatus.QUEUED,
    "running": ExecutionStatus.RUNNING,
    "stopping": ExecutionStatus.RUNNING,
    "terminating": ExecutionStatus.RUNNING,
    "resumed": ExecutionStatus.RUNNING,
    "successful": ExecutionStatus.SUCCEEDED,
    "faulted": ExecutionStatus.FAILED,
    "suspended": ExecutionStatus.FAILED,
    "stopped": ExecutionStatus.CANCELLED,
}


def map_uipath_state(state: str | None) -> ExecutionStatus:
    """Map a UiPath Orchestrator job state string to AgentFlow ExecutionStatus."""
    if not state:
        return ExecutionStatus.RUNNING
    return _UIPATH_STATE_MAP.get(state.strip().lower(), ExecutionStatus.RUNNING)


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _parse_output_arguments(raw: Any) -> dict[str, Any]:
    return normalize_output_arguments(raw)


class UiPathOrchestratorProvider(ExternalExecutionProvider):
    """
    UiPath Automation Cloud Orchestrator connector using OAuth 2.0 Client Credentials.
    Uses configurable OAuth scope (UIPATH_SCOPE) matching the External Application scopes.
    """

    provider_name = "uipath"

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.base_url = settings.uipath_base_url.rstrip("/")
        self.organization_name = settings.uipath_organization_name.strip()
        self.tenant_name = settings.uipath_tenant_name.strip()
        self.client_id = settings.uipath_client_id.strip()
        self.client_secret = settings.uipath_client_secret
        self.folder_key = settings.uipath_folder_key.strip()
        self.token_scope = " ".join(settings.uipath_scope.split()) or "OR.Execution OR.Jobs"
        self.runtime_type = settings.uipath_runtime_type.strip() or "Serverless"
        self.default_process_name = (
            settings.uipath_default_process_name.strip() or "AgentFlow_TicketProcessor"
        )
        self.order_lookup_process_name = (
            settings.uipath_order_lookup_process_name.strip()
            or "AgentFlow_OrderStatusLookup.process.RPA.Workflow"
        )
        self.timeout_seconds = settings.uipath_timeout_seconds
        self._transport = transport

        self._access_token: str | None = None
        self._token_expires_at: float = 0.0
        self._token_lock = asyncio.Lock()
        self._last_synced_at: datetime | None = None

    @property
    def is_configured(self) -> bool:
        return len(self.missing_fields) == 0 and self.config_validation_error is None

    @property
    def missing_auth_fields(self) -> list[str]:
        required = {
            "UIPATH_BASE_URL": self.base_url,
            "UIPATH_ORGANIZATION_NAME": self.organization_name,
            "UIPATH_TENANT_NAME": self.tenant_name,
            "UIPATH_CLIENT_ID": self.client_id,
            "UIPATH_CLIENT_SECRET": self.client_secret,
        }
        return [name for name, val in required.items() if not val]

    @property
    def missing_fields(self) -> list[str]:
        missing = self.missing_auth_fields
        if not self.folder_key:
            missing.append("UIPATH_FOLDER_KEY")
        return missing

    @property
    def base_url_validation_error(self) -> str | None:
        if self.base_url and (
            "/orchestrator_" in self.base_url
            or "/identity_" in self.base_url
            or (self.organization_name and self.base_url.endswith(f"/{self.organization_name}"))
        ):
            return (
                "UIPATH_BASE_URL must be the root Automation Cloud URL (e.g. https://cloud.uipath.com) "
                "without organization, tenant, or /orchestrator_ path segments."
            )
        return None

    @property
    def config_validation_error(self) -> str | None:
        base_err = self.base_url_validation_error
        if base_err:
            return base_err
        if self.folder_key and not _UUID_RE.match(self.folder_key):
            return (
                "UIPATH_FOLDER_KEY must be the actual target folder GUID/Key (UUID format), "
                "not a folder name or numeric tenant/unit ID."
            )
        return None

    @property
    def token_url(self) -> str:
        return f"{self.base_url}/{self.organization_name}/identity_/connect/token"

    @property
    def orchestrator_odata_url(self) -> str:
        return f"{self.base_url}/{self.organization_name}/{self.tenant_name}/orchestrator_/odata"

    def _folder_headers(self) -> dict[str, str]:
        return {"X-UIPATH-FolderKey": self.folder_key}

    def _ensure_auth_configured(self) -> None:
        if self.missing_auth_fields:
            raise ExternalServiceError(
                message=f"UiPath OAuth/tenant is not configured. Missing: {', '.join(self.missing_auth_fields)}",
                code="UIPATH_NOT_CONFIGURED",
                details={"missing_fields": self.missing_auth_fields},
            )
        if self.base_url_validation_error:
            raise ExternalServiceError(
                message=self.base_url_validation_error,
                code="UIPATH_INVALID_CONFIG",
            )

    def _ensure_configured(self) -> None:
        if self.missing_fields:
            raise ExternalServiceError(
                message=f"UiPath Orchestrator is not configured. Missing: {', '.join(self.missing_fields)}",
                code="UIPATH_NOT_CONFIGURED",
                details={"missing_fields": self.missing_fields},
            )
        if self.config_validation_error:
            raise ExternalServiceError(
                message=self.config_validation_error,
                code="UIPATH_INVALID_CONFIG",
            )

    def invalidate_token_cache(self) -> None:
        self._access_token = None
        self._token_expires_at = 0.0

    async def get_access_token(self, force_refresh: bool = False) -> str:
        """Obtain and cache an OAuth 2.0 client credentials access token."""
        self._ensure_auth_configured()

        now = time.monotonic()
        if not force_refresh and self._access_token and now < self._token_expires_at:
            return self._access_token

        async with self._token_lock:
            now = time.monotonic()
            if not force_refresh and self._access_token and now < self._token_expires_at:
                return self._access_token

            logger.info(
                "Requesting UiPath OAuth token (org=%s, tenant=%s, scope=%s)",
                self.organization_name,
                self.tenant_name,
                self.token_scope,
            )
            try:
                async with httpx.AsyncClient(
                    timeout=self.timeout_seconds,
                    transport=self._transport,
                ) as client:
                    resp = await client.post(
                        self.token_url,
                        headers={"Content-Type": "application/x-www-form-urlencoded"},
                        data={
                            "grant_type": "client_credentials",
                            "client_id": self.client_id,
                            "client_secret": self.client_secret,
                            "scope": self.token_scope,
                        },
                    )
                    resp.raise_for_status()
                    payload = resp.json()
            except httpx.TimeoutException as exc:
                logger.warning("UiPath OAuth token request timed out: %s", exc)
                raise ExternalServiceError(
                    message="UiPath OAuth token request timed out.",
                    code="UIPATH_AUTH_TIMEOUT",
                ) from exc
            except httpx.HTTPStatusError as exc:
                oauth_err = ""
                try:
                    err_body = exc.response.json()
                    err_code = err_body.get("error")
                    err_desc = err_body.get("error_description")
                    if err_code or err_desc:
                        oauth_err = f" [{err_code or 'error'}: {err_desc or ''}]".rstrip()
                except ValueError:
                    pass
                logger.warning(
                    "UiPath OAuth token request rejected (HTTP %s)%s",
                    exc.response.status_code,
                    oauth_err,
                )
                raise ExternalServiceError(
                    message=f"UiPath OAuth authentication failed (HTTP {exc.response.status_code}){oauth_err}.",
                    code="UIPATH_AUTH_FAILED",
                ) from exc
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("UiPath OAuth token request error: %s", exc)
                raise ExternalServiceError(
                    message=f"UiPath OAuth request failed: {exc}",
                    code="UIPATH_AUTH_ERROR",
                ) from exc

            access_token = payload.get("access_token")
            if not access_token:
                raise ExternalServiceError(
                    message="UiPath OAuth response did not contain an access_token.",
                    code="UIPATH_AUTH_INVALID",
                )

            expires_in = int(payload.get("expires_in", 3600))
            buffer_seconds = 60 if expires_in > 120 else max(1, expires_in // 2)
            self._access_token = str(access_token)
            self._token_expires_at = time.monotonic() + max(1, expires_in - buffer_seconds)
            return self._access_token

    async def _orchestrator_request(
        self,
        method: str,
        odata_path: str,
        params: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
        include_folder_header: bool = True,
    ) -> dict[str, Any]:
        if include_folder_header:
            self._ensure_configured()
        else:
            self._ensure_auth_configured()

        url = f"{self.orchestrator_odata_url}/{odata_path.lstrip('/')}"

        for attempt in range(2):
            token = await self.get_access_token(force_refresh=(attempt == 1))
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            }
            if include_folder_header:
                headers.update(self._folder_headers())
            try:
                async with httpx.AsyncClient(
                    timeout=self.timeout_seconds,
                    transport=self._transport,
                ) as client:
                    resp = await client.request(
                        method=method,
                        url=url,
                        headers=headers,
                        params=params,
                        json=json_body,
                    )
                    if resp.status_code == 401 and attempt == 0:
                        logger.info("UiPath Orchestrator returned 401; refreshing cached token.")
                        self.invalidate_token_cache()
                        continue
                    resp.raise_for_status()
                    return resp.json() if resp.content else {}
            except httpx.TimeoutException as exc:
                logger.warning("UiPath Orchestrator request timed out (%s %s)", method, odata_path)
                raise ExternalServiceError(
                    message="UiPath Orchestrator request timed out.",
                    code="UIPATH_TIMEOUT",
                ) from exc
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code
                api_msg = ""
                try:
                    err_json = exc.response.json()
                    msg = err_json.get("message")
                    if msg:
                        api_msg = f" [{msg}]"
                except ValueError:
                    pass
                logger.warning("UiPath Orchestrator HTTP error %s on %s%s", status_code, odata_path, api_msg)
                raise ExternalServiceError(
                    message=f"UiPath Orchestrator API returned HTTP {status_code}{api_msg}.",
                    code="UIPATH_API_ERROR",
                    details={"status_code": status_code},
                ) from exc
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("UiPath Orchestrator transport/parse error on %s: %s", odata_path, exc)
                raise ExternalServiceError(
                    message=f"UiPath Orchestrator request failed: {exc}",
                    code="UIPATH_CONNECTION_ERROR",
                ) from exc

        raise ExternalServiceError(
            message="UiPath Orchestrator authentication failed after token refresh.",
            code="UIPATH_AUTH_FAILED",
        )

    async def list_folders(self) -> list[UiPathFolderOut]:
        """Read-only query of tenant Orchestrator Folders to inspect DisplayName, Id, and Key (UUID)."""
        data = await self._orchestrator_request(
            "GET",
            "Folders",
            params={
                "$select": "Id,Key,DisplayName",
                "$top": "200",
            },
            include_folder_header=False,
        )
        items = data.get("value") or []
        folders: list[UiPathFolderOut] = []
        for item in items:
            folders.append(
                UiPathFolderOut(
                    id=item.get("Id", ""),
                    key=str(item.get("Key") or ""),
                    display_name=str(item.get("DisplayName") or ""),
                )
            )
        logger.info("Listed %d UiPath Orchestrator folders.", len(folders))
        return folders

    async def list_processes(self) -> list[UiPathReleaseOut]:
        """List deployed processes/releases in the configured Orchestrator folder."""
        data = await self._orchestrator_request(
            "GET",
            "Releases",
            params={
                "$top": "50",
                "$select": "Id,Key,Name,ProcessKey,ProcessVersion,Description",
            },
        )
        items = data.get("value") or []
        releases: list[UiPathReleaseOut] = []
        for item in items:
            releases.append(
                UiPathReleaseOut(
                    id=item.get("Id"),
                    key=str(item.get("Key") or ""),
                    name=str(item.get("Name") or item.get("ProcessKey") or "Unnamed Release"),
                    process_key=item.get("ProcessKey"),
                    process_version=item.get("ProcessVersion"),
                    description=item.get("Description"),
                )
            )
        logger.info("Listed %d UiPath releases in configured folder.", len(releases))
        self._last_synced_at = datetime.now(timezone.utc)
        return releases

    async def get_job_status(self, job_id: str) -> UiPathJobStatusOut:
        """Retrieve job execution status and details from UiPath Orchestrator."""
        cleaned = job_id.strip()
        if not cleaned:
            raise ExternalServiceError("UiPath job_id cannot be empty.", code="UIPATH_INVALID_JOB_ID")

        if cleaned.isdigit():
            job_data = await self._orchestrator_request("GET", f"Jobs({cleaned})")
        else:
            res = await self._orchestrator_request(
                "GET",
                "Jobs",
                params={"$filter": f"Key eq {cleaned}", "$top": "1"},
            )
            values = res.get("value") or []
            if not values:
                raise ExternalServiceError(
                    message=f"UiPath job '{cleaned}' was not found in the configured folder.",
                    code="UIPATH_JOB_NOT_FOUND",
                )
            job_data = values[0]

        raw_state = str(job_data.get("State") or "Unknown")
        out_args, out_parse_err = parse_output_arguments_with_status(job_data.get("OutputArguments"))
        return UiPathJobStatusOut(
            job_id=str(job_data.get("Id") or cleaned),
            key=job_data.get("Key"),
            release_key=job_data.get("ReleaseKey"),
            release_name=job_data.get("ReleaseName"),
            uipath_state=raw_state,
            execution_status=map_uipath_state(raw_state),
            info=job_data.get("Info"),
            host_machine=job_data.get("HostMachineName"),
            output_arguments=out_args,
            output_parse_error=out_parse_err,
            creation_time=_parse_iso_dt(job_data.get("CreationTime")),
            start_time=_parse_iso_dt(job_data.get("StartTime")),
            end_time=_parse_iso_dt(job_data.get("EndTime")),
        )

    async def stop_job(self, job_id: str, strategy: str = "Cancel") -> UiPathJobStatusOut:
        """Request cancellation/termination of an active UiPath job via StopJob."""
        cleaned = job_id.strip()
        if not cleaned:
            raise ExternalServiceError("UiPath job_id cannot be empty.", code="UIPATH_INVALID_JOB_ID")
        if strategy not in ("Cancel", "Kill"):
            raise ExternalServiceError("StopJob strategy must be 'Cancel' or 'Kill'.", code="UIPATH_INVALID_STRATEGY")

        numeric_id = cleaned
        if not cleaned.isdigit():
            current_job = await self.get_job_status(cleaned)
            numeric_id = current_job.job_id

        await self._orchestrator_request(
            "POST",
            f"Jobs({numeric_id})/UiPath.Server.Configuration.OData.StopJob",
            json_body={"strategy": strategy},
        )
        logger.info("Sent StopJob (%s) to UiPath job %s.", strategy, numeric_id)
        return await self.get_job_status(numeric_id)

    async def _resolve_folder_name(self) -> str | None:
        """Best-effort read-only lookup of the configured folder's DisplayName."""
        try:
            folders = await self.list_folders()
        except ExternalServiceError:
            return None
        target = self.folder_key.lower()
        for folder in folders:
            if folder.key.lower() == target:
                return folder.display_name
        return None

    async def check_health(self) -> UiPathConnectionStatusOut:
        """Verify OAuth token acquisition, folder access, and release discovery."""
        now = datetime.now(timezone.utc)
        if self.missing_fields:
            return UiPathConnectionStatusOut(
                configured=False,
                connected=False,
                token_acquired=False,
                token_scope=self.token_scope,
                organization_name=self.organization_name,
                tenant_name=self.tenant_name,
                folder_configured=bool(self.folder_key),
                missing_fields=self.missing_fields,
                error="UiPath environment variables are incomplete.",
                last_synced_at=self._last_synced_at,
                checked_at=now,
            )
        if self.config_validation_error:
            return UiPathConnectionStatusOut(
                configured=False,
                connected=False,
                token_acquired=False,
                token_scope=self.token_scope,
                organization_name=self.organization_name,
                tenant_name=self.tenant_name,
                folder_configured=False,
                error=self.config_validation_error,
                last_synced_at=self._last_synced_at,
                checked_at=now,
            )

        token_ok = False
        try:
            await self.get_access_token()
            token_ok = True
            releases = await self.list_processes()
            folder_name = await self._resolve_folder_name()
            return UiPathConnectionStatusOut(
                configured=True,
                connected=True,
                token_acquired=True,
                token_scope=self.token_scope,
                organization_name=self.organization_name,
                tenant_name=self.tenant_name,
                folder_configured=True,
                folder_name=folder_name,
                releases_count=len(releases),
                releases=releases,
                last_synced_at=self._last_synced_at,
                checked_at=now,
            )
        except ExternalServiceError as exc:
            return UiPathConnectionStatusOut(
                configured=True,
                connected=False,
                token_acquired=token_ok,
                token_scope=self.token_scope,
                organization_name=self.organization_name,
                tenant_name=self.tenant_name,
                folder_configured=True,
                error=exc.message,
                last_synced_at=self._last_synced_at,
                checked_at=now,
            )

    def resolve_target_process_name(self, category: str | None, action: str | None) -> str:
        """
        Route ORDER_STATUS + order_status_lookup to AgentFlow_OrderStatusLookup.process.RPA.Workflow (v1.0.2+),
        preserving AgentFlow_TicketProcessor for all other ticket actions.
        """
        cat = (category or "").strip().upper()
        act = (action or "").strip().lower()
        if cat == "ORDER_STATUS" and act == "order_status_lookup":
            return self.order_lookup_process_name
        return self.default_process_name

    @staticmethod
    def _parse_version_tuple(version: str | None) -> tuple[int, ...]:
        if not version:
            return (0,)
        parts: list[int] = []
        for token in version.strip().split("."):
            digits = "".join(ch for ch in token if ch.isdigit())
            parts.append(int(digits) if digits else 0)
        return tuple(parts) if parts else (0,)

    @classmethod
    def find_release_by_process_name(
        cls,
        releases: list[UiPathReleaseOut],
        process_name: str,
    ) -> UiPathReleaseOut | None:
        """
        Deterministically locate the best matching Orchestrator release without
        blindly picking the first list entry:
        Tier 3: exact Release Name match
        Tier 2: exact ProcessKey match
        Tier 1: delimited prefix match
        Ties within a tier break by highest semantic version, then highest numeric Release Id.
        """
        target = process_name.strip().lower()
        if not target:
            return None

        scored: list[tuple[tuple[int, tuple[int, ...], int, str], UiPathReleaseOut]] = []
        for rel in releases:
            rel_name = rel.name.strip().lower()
            proc_key = (rel.process_key or "").strip().lower()

            if rel_name == target:
                tier = 3
            elif proc_key == target:
                tier = 2
            elif (
                rel_name.startswith(f"{target}_")
                or rel_name.startswith(f"{target}-")
                or rel_name.startswith(f"{target}.")
                or proc_key.startswith(f"{target}.")
            ):
                tier = 1
            else:
                continue

            ver_tuple = cls._parse_version_tuple(rel.process_version)
            try:
                rel_id_num = int(rel.id) if rel.id is not None else 0
            except (TypeError, ValueError):
                rel_id_num = 0
            rank = (tier, ver_tuple, rel_id_num, rel.key.lower())
            scored.append((rank, rel))

        if not scored:
            return None
        scored.sort(key=lambda item: item[0], reverse=True)
        return scored[0][1]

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
        """
        Dispatch an approved ticket to UiPath Orchestrator ONLY after dynamically discovering
        or validating the ReleaseKey against live releases in the configured folder.
        Never fabricates job IDs or claims unconfirmed success.
        """
        if not self.is_configured:
            detail_msg = (
                f"UiPath Orchestrator is not configured. Missing: {', '.join(self.missing_fields)}"
                if self.missing_fields
                else (self.config_validation_error or "UiPath configuration is invalid.")
            )
            return ExecutionDispatchResult(
                status=ExecutionStatus.FAILED,
                provider=self.provider_name,
                result_message=detail_msg,
                error_details=detail_msg,
            )

        target_release_key = release_key.strip() if release_key and release_key.strip() else None
        expected_process = self.resolve_target_process_name(category, action)

        try:
            live_releases = await self.list_processes()
        except ExternalServiceError as exc:
            return ExecutionDispatchResult(
                status=ExecutionStatus.FAILED,
                provider=self.provider_name,
                release_key=target_release_key,
                process_name=expected_process,
                result_message=exc.message,
                error_details=exc.message,
            )

        routed_release = self.find_release_by_process_name(live_releases, expected_process)

        if target_release_key is None:
            if not routed_release:
                msg = (
                    f"No UiPath ReleaseKey specified and target process '{expected_process}' "
                    "was not found in the configured Orchestrator folder."
                )
                return ExecutionDispatchResult(
                    status=ExecutionStatus.FAILED,
                    provider=self.provider_name,
                    process_name=expected_process,
                    result_message=msg,
                    error_details=msg,
                )
            matched_release = routed_release
        else:
            matched_release = next(
                (rel for rel in live_releases if rel.key.lower() == target_release_key.lower()),
                None,
            )
            if not matched_release:
                msg = (
                    f"ReleaseKey '{target_release_key}' is not deployed in the configured Orchestrator folder."
                )
                return ExecutionDispatchResult(
                    status=ExecutionStatus.FAILED,
                    provider=self.provider_name,
                    release_key=target_release_key,
                    result_message=msg,
                    error_details=msg,
                )
            managed_names = {
                self.default_process_name.lower(),
                self.order_lookup_process_name.lower(),
                "agentflow_orderstatuslookup",
            }
            if (
                routed_release is not None
                and matched_release.key.lower() != routed_release.key.lower()
                and matched_release.name.strip().lower() in managed_names
            ):
                msg = (
                    f"Routing policy mismatch: {category}/{action} must dispatch to "
                    f"'{expected_process}', not '{matched_release.name}'."
                )
                return ExecutionDispatchResult(
                    status=ExecutionStatus.FAILED,
                    provider=self.provider_name,
                    release_key=matched_release.key,
                    process_name=matched_release.name,
                    result_message=msg,
                    error_details=msg,
                )

        logger.info(
            "Routing ticket %s (%s/%s) to UiPath process '%s' (ReleaseKey=%s).",
            ticket_number,
            category,
            action,
            matched_release.name,
            matched_release.key,
        )

        input_args = {
            "in_ticketId": ticket_id,
            "in_ticketNumber": ticket_number,
            "in_category": category,
            "in_action": action,
            "in_orderReference": (order_reference or "").strip(),
            "in_approvedByEmail": approved_by_email or "",
        }
        payload = {
            "startInfo": {
                "ReleaseKey": matched_release.key,
                "Strategy": "ModernJobsCount",
                "JobsCount": 1,
                "RuntimeType": self.runtime_type,
                "InputArguments": json.dumps(input_args),
            }
        }

        try:
            res = await self._orchestrator_request(
                "POST",
                "Jobs/UiPath.Server.Configuration.OData.StartJobs",
                json_body=payload,
            )
            jobs = res.get("value") or []
            if not jobs:
                msg = "UiPath StartJobs response did not include any created job record."
                return ExecutionDispatchResult(
                    status=ExecutionStatus.FAILED,
                    provider=self.provider_name,
                    release_key=matched_release.key,
                    process_name=matched_release.name,
                    result_message=msg,
                    error_details=msg,
                )
            job = jobs[0]
            raw_id = job.get("Id")
            raw_key = job.get("Key")
            job_id = str(raw_id) if raw_id is not None else (str(raw_key) if raw_key else "")
            if not job_id:
                msg = "UiPath StartJobs response omitted both Job Id and Key."
                return ExecutionDispatchResult(
                    status=ExecutionStatus.FAILED,
                    provider=self.provider_name,
                    release_key=matched_release.key,
                    process_name=matched_release.name,
                    result_message=msg,
                    error_details=msg,
                )
            raw_state = str(job.get("State") or "Pending")
            mapped_status = map_uipath_state(raw_state)
            started_dt = _parse_iso_dt(job.get("StartTime")) or _parse_iso_dt(job.get("CreationTime")) or datetime.now(timezone.utc)
            completed_dt = _parse_iso_dt(job.get("EndTime"))
            out_args = _parse_output_arguments(job.get("OutputArguments"))
            return ExecutionDispatchResult(
                status=mapped_status,
                provider=self.provider_name,
                external_job_id=job_id,
                external_job_key=str(raw_key) if raw_key else None,
                release_key=matched_release.key,
                process_name=str(job.get("ReleaseName") or matched_release.name),
                started_at=started_dt,
                completed_at=completed_dt,
                output_arguments=out_args or None,
                result_message=f"UiPath job {job_id} ({matched_release.name}) reported state '{raw_state}'.",
            )
        except ExternalServiceError as exc:
            return ExecutionDispatchResult(
                status=ExecutionStatus.FAILED,
                provider=self.provider_name,
                release_key=matched_release.key,
                process_name=matched_release.name,
                result_message=exc.message,
                error_details=exc.message,
            )
