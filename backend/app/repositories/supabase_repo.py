from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import ExternalServiceError
from app.core.output_normalization import normalize_optional_output_arguments
from app.models.schemas import (
    ActivityItem,
    ApprovalAuditOut,
    ApprovalDecisionType,
    ApprovalStatus,
    ExecutionJobOut,
    ExecutionStatus,
    MessagingDeliveryStatus,
    TicketCategory,
    TicketDetail,
    TicketHistoryOut,
    TicketMessageOut,
    TicketPriority,
    TicketStatus,
    TicketSummary,
    UserProfile,
    UserRole,
)
from app.repositories.base import Repository


class SupabaseRepository(Repository):
    """
    PostgreSQL persistence via Supabase PostgREST (/rest/v1).
    Requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in environment variables,
    and expects supabase/migrations/001_initial_schema.sql to be applied.
    """

    def __init__(self, settings: Settings) -> None:
        if not settings.is_supabase_storage_configured:
            raise ExternalServiceError(
                message="Supabase storage requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.",
                code="SUPABASE_NOT_CONFIGURED",
            )
        self.base_url = settings.supabase_url.rstrip("/") + "/rest/v1"
        self.headers = {
            "apikey": settings.supabase_service_role_key,
            "Authorization": f"Bearer {settings.supabase_service_role_key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }

    def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
    ) -> Any:
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.request(
                    method=method,
                    url=f"{self.base_url}/{path.lstrip('/')}",
                    headers=self.headers,
                    params=params,
                    json=json_body,
                )
                resp.raise_for_status()
                return resp.json() if resp.content else None
        except httpx.HTTPError as exc:
            raise ExternalServiceError(
                message=f"Supabase PostgREST request failed: {exc}",
                code="SUPABASE_REQUEST_FAILED",
            ) from exc

    def initialize(self) -> None:
        # Schema is managed via SQL migrations in supabase/migrations/
        return None

    def health_check(self) -> bool:
        try:
            self._request("GET", "tickets", params={"select": "id", "limit": "1"})
            return True
        except ExternalServiceError:
            return False

    def _to_user(self, row: dict[str, Any]) -> UserProfile:
        return UserProfile(
            id=row["id"],
            email=row["email"],
            full_name=row["full_name"],
            company=row.get("company") or "",
            role=UserRole(row["role"]),
            created_at=datetime.fromisoformat(row["created_at"].replace("Z", "+00:00")),
        )

    def _to_ticket_summary(self, row: dict[str, Any]) -> TicketSummary:
        resolved_raw = row.get("resolved_at")
        return TicketSummary(
            id=row["id"],
            ticket_number=row["ticket_number"],
            customer_id=row["customer_id"],
            customer_name=row["customer_name"],
            customer_email=row["customer_email"],
            subject=row["subject"],
            description=row["description"],
            order_reference=row.get("order_reference"),
            category=TicketCategory(row["category"]),
            priority=TicketPriority(row["priority"]),
            status=TicketStatus(row["status"]),
            approval_status=ApprovalStatus(row["approval_status"]),
            requires_human_approval=bool(row["requires_human_approval"]),
            approval_reason=row.get("approval_reason"),
            execution_status=ExecutionStatus(row.get("execution_status") or "NOT_REQUESTED"),
            execution_provider=row.get("execution_provider") or "none",
            execution_result=row.get("execution_result"),
            external_job_id=row.get("external_job_id"),
            messaging_status=MessagingDeliveryStatus(row.get("messaging_status") or "NOT_APPLICABLE"),
            escalated=bool(row.get("escalated", False)),
            resolution_confirmed=bool(row.get("resolution_confirmed", False)),
            resolution_note=row.get("resolution_note"),
            ai_provider=row.get("ai_provider", "heuristic"),
            ai_confidence=float(row.get("ai_confidence", 0.0)),
            ai_reasoning=row.get("ai_reasoning", ""),
            suggested_response=row.get("suggested_response", ""),
            approved_response=row.get("approved_response"),
            assigned_to=row.get("assigned_to"),
            metadata=row.get("metadata") or {},
            created_at=datetime.fromisoformat(row["created_at"].replace("Z", "+00:00")),
            updated_at=datetime.fromisoformat(row["updated_at"].replace("Z", "+00:00")),
            resolved_at=datetime.fromisoformat(resolved_raw.replace("Z", "+00:00")) if resolved_raw else None,
        )

    def get_user_by_id(self, user_id: str) -> UserProfile | None:
        rows = self._request("GET", "profiles", params={"id": f"eq.{user_id}", "limit": "1"})
        return self._to_user(rows[0]) if rows else None

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        rows = self._request("GET", "profiles", params={"email": f"eq.{email.lower()}", "limit": "1"})
        return rows[0] if rows else None

    def create_user(
        self,
        email: str,
        full_name: str,
        company: str,
        role: UserRole,
        password_hash: str | None = None,
        user_id: str | None = None,
    ) -> UserProfile:
        payload: dict[str, Any] = {
            "email": email.lower(),
            "full_name": full_name,
            "company": company,
            "role": role.value,
        }
        if user_id:
            payload["id"] = user_id
        rows = self._request("POST", "profiles", json_body=payload)
        return self._to_user(rows[0])

    def find_recent_duplicate_ticket(
        self,
        customer_id: str,
        dedup_fingerprint: str,
        within_hours: int = 24,
    ) -> TicketSummary | None:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=within_hours)).isoformat()
        rows = self._request(
            "GET",
            "tickets",
            params={
                "customer_id": f"eq.{customer_id}",
                "dedup_fingerprint": f"eq.{dedup_fingerprint}",
                "status": "not.in.(RESOLVED,CLOSED)",
                "created_at": f"gte.{cutoff}",
                "order": "created_at.desc",
                "limit": "1",
            },
        )
        return self._to_ticket_summary(rows[0]) if rows else None

    def create_ticket(self, data: dict[str, Any]) -> TicketSummary:
        payload = dict(data)
        payload.setdefault("ticket_number", "")
        rows = self._request("POST", "tickets", json_body=payload)
        return self._to_ticket_summary(rows[0])

    def get_ticket(self, ticket_id: str, include_internal: bool = False) -> TicketDetail | None:
        filter_key = "ticket_number" if ticket_id.startswith("AF-") else "id"
        rows = self._request("GET", "tickets", params={filter_key: f"eq.{ticket_id}", "limit": "1"})
        if not rows:
            return None
        summary = self._to_ticket_summary(rows[0])

        msg_params: dict[str, str] = {"ticket_id": f"eq.{summary.id}", "order": "created_at.asc"}
        if not include_internal:
            msg_params["is_internal_note"] = "eq.false"
            msg_params["is_ai_draft"] = "eq.false"
        msg_rows = self._request("GET", "ticket_messages", params=msg_params) or []
        messages = [
            TicketMessageOut(
                id=m["id"],
                ticket_id=m["ticket_id"],
                sender_id=m.get("sender_id"),
                sender_role=m["sender_role"],
                sender_name=m["sender_name"],
                content=m["content"],
                is_internal_note=bool(m.get("is_internal_note", False)),
                is_ai_draft=bool(m.get("is_ai_draft", False)),
                created_at=datetime.fromisoformat(m["created_at"].replace("Z", "+00:00")),
            )
            for m in msg_rows
        ]

        hist_rows = self._request(
            "GET",
            "ticket_history",
            params={"ticket_id": f"eq.{summary.id}", "order": "created_at.desc"},
        ) or []
        history = [
            TicketHistoryOut(
                id=h["id"],
                ticket_id=h["ticket_id"],
                actor_id=h.get("actor_id"),
                actor_name=h["actor_name"],
                actor_role=h["actor_role"],
                event_type=h["event_type"],
                previous_value=h.get("previous_value"),
                new_value=h.get("new_value"),
                details=h.get("details") or {},
                created_at=datetime.fromisoformat(h["created_at"].replace("Z", "+00:00")),
            )
            for h in hist_rows
        ]

        approval_audits = self.list_approval_audits(summary.id) if include_internal else []
        execution_jobs = self.list_execution_jobs(summary.id) if include_internal else []

        return TicketDetail(
            **summary.model_dump(),
            messages=messages,
            history=history,
            approval_audits=approval_audits,
            execution_jobs=execution_jobs,
        )

    def list_tickets(
        self,
        customer_id: str | None = None,
        status: TicketStatus | None = None,
        priority: TicketPriority | None = None,
        category: TicketCategory | None = None,
        search: str | None = None,
        limit: int = 100,
    ) -> list[TicketSummary]:
        params: dict[str, str] = {"order": "created_at.desc", "limit": str(limit)}
        if customer_id:
            params["customer_id"] = f"eq.{customer_id}"
        if status:
            params["status"] = f"eq.{status.value}"
        if priority:
            params["priority"] = f"eq.{priority.value}"
        if category:
            params["category"] = f"eq.{category.value}"
        if search:
            term = search.strip()
            params["or"] = (
                f"(ticket_number.ilike.*{term}*,subject.ilike.*{term}*,"
                f"customer_name.ilike.*{term}*,customer_email.ilike.*{term}*)"
            )
        rows = self._request("GET", "tickets", params=params) or []
        return [self._to_ticket_summary(r) for r in rows]

    def update_ticket(self, ticket_id: str, updates: dict[str, Any]) -> TicketSummary | None:
        rows = self._request("PATCH", "tickets", params={"id": f"eq.{ticket_id}"}, json_body=updates)
        return self._to_ticket_summary(rows[0]) if rows else None

    def add_message(
        self,
        ticket_id: str,
        sender_id: str | None,
        sender_role: str,
        sender_name: str,
        content: str,
        is_internal_note: bool = False,
        is_ai_draft: bool = False,
    ) -> TicketMessageOut:
        rows = self._request(
            "POST",
            "ticket_messages",
            json_body={
                "ticket_id": ticket_id,
                "sender_id": sender_id,
                "sender_role": sender_role,
                "sender_name": sender_name,
                "content": content,
                "is_internal_note": is_internal_note,
                "is_ai_draft": is_ai_draft,
            },
        )
        m = rows[0]
        return TicketMessageOut(
            id=m["id"],
            ticket_id=m["ticket_id"],
            sender_id=m.get("sender_id"),
            sender_role=m["sender_role"],
            sender_name=m["sender_name"],
            content=m["content"],
            is_internal_note=bool(m.get("is_internal_note", False)),
            is_ai_draft=bool(m.get("is_ai_draft", False)),
            created_at=datetime.fromisoformat(m["created_at"].replace("Z", "+00:00")),
        )

    def add_history(
        self,
        ticket_id: str,
        actor_id: str | None,
        actor_name: str,
        actor_role: str,
        event_type: str,
        previous_value: str | None = None,
        new_value: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> TicketHistoryOut:
        rows = self._request(
            "POST",
            "ticket_history",
            json_body={
                "ticket_id": ticket_id,
                "actor_id": actor_id,
                "actor_name": actor_name,
                "actor_role": actor_role,
                "event_type": event_type,
                "previous_value": previous_value,
                "new_value": new_value,
                "details": details or {},
            },
        )
        h = rows[0]
        return TicketHistoryOut(
            id=h["id"],
            ticket_id=h["ticket_id"],
            actor_id=h.get("actor_id"),
            actor_name=h["actor_name"],
            actor_role=h["actor_role"],
            event_type=h["event_type"],
            previous_value=h.get("previous_value"),
            new_value=h.get("new_value"),
            details=h.get("details") or {},
            created_at=datetime.fromisoformat(h["created_at"].replace("Z", "+00:00")),
        )

    def add_approval_audit(
        self,
        ticket_id: str,
        admin_user_id: str,
        admin_email: str,
        admin_name: str,
        original_ai_response: str,
        edited_response: str | None,
        final_response: str | None,
        decision: ApprovalDecisionType,
        decision_reason: str | None,
        execution_status: ExecutionStatus,
        execution_result: str | None,
        messaging_status: MessagingDeliveryStatus,
    ) -> ApprovalAuditOut:
        rows = self._request(
            "POST",
            "approval_audit_logs",
            json_body={
                "ticket_id": ticket_id,
                "admin_user_id": admin_user_id,
                "admin_email": admin_email,
                "admin_name": admin_name,
                "original_ai_response": original_ai_response,
                "edited_response": edited_response,
                "final_response": final_response,
                "decision": decision.value,
                "decision_reason": decision_reason,
                "execution_status": execution_status.value,
                "execution_result": execution_result,
                "messaging_status": messaging_status.value,
            },
        )
        r = rows[0]
        return ApprovalAuditOut(
            id=r["id"],
            ticket_id=r["ticket_id"],
            admin_user_id=r["admin_user_id"],
            admin_email=r["admin_email"],
            admin_name=r["admin_name"],
            original_ai_response=r["original_ai_response"],
            edited_response=r.get("edited_response"),
            final_response=r.get("final_response"),
            decision=ApprovalDecisionType(r["decision"]),
            decision_reason=r.get("decision_reason"),
            execution_status=ExecutionStatus(r["execution_status"]),
            execution_result=r.get("execution_result"),
            messaging_status=MessagingDeliveryStatus(r.get("messaging_status") or "NOT_APPLICABLE"),
            created_at=datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")),
        )

    def list_approval_audits(self, ticket_id: str) -> list[ApprovalAuditOut]:
        rows = self._request(
            "GET",
            "approval_audit_logs",
            params={"ticket_id": f"eq.{ticket_id}", "order": "created_at.desc"},
        ) or []
        return [
            ApprovalAuditOut(
                id=r["id"],
                ticket_id=r["ticket_id"],
                admin_user_id=r["admin_user_id"],
                admin_email=r["admin_email"],
                admin_name=r["admin_name"],
                original_ai_response=r["original_ai_response"],
                edited_response=r.get("edited_response"),
                final_response=r.get("final_response"),
                decision=ApprovalDecisionType(r["decision"]),
                decision_reason=r.get("decision_reason"),
                execution_status=ExecutionStatus(r["execution_status"]),
                execution_result=r.get("execution_result"),
                messaging_status=MessagingDeliveryStatus(r.get("messaging_status") or "NOT_APPLICABLE"),
                created_at=datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")),
            )
            for r in rows
        ]

    def claim_ticket_execution(
        self,
        ticket_id: str,
        allowed_statuses: list[ExecutionStatus],
        claim_status: ExecutionStatus = ExecutionStatus.QUEUED,
        claim_message: str = "Claiming execution slot...",
    ) -> TicketSummary | None:
        if not allowed_statuses:
            return None
        status_list = ",".join(s.value for s in allowed_statuses)
        rows = self._request(
            "PATCH",
            "tickets",
            params={
                "id": f"eq.{ticket_id}",
                "approval_status": "eq.APPROVED",
                "execution_status": f"in.({status_list})",
            },
            json_body={
                "execution_status": claim_status.value,
                "execution_result": claim_message,
            },
        )
        return self._to_ticket_summary(rows[0]) if rows else None

    def add_execution_job(
        self,
        ticket_id: str,
        attempt_number: int,
        provider: str,
        external_job_id: str | None,
        external_job_key: str | None,
        release_key: str | None,
        process_name: str | None,
        action: str,
        admin_user_id: str,
        admin_email: str,
        admin_name: str,
        status: ExecutionStatus,
        started_at: datetime | None = None,
        completed_at: datetime | None = None,
        output_arguments: dict[str, Any] | None = None,
        error_details: str | None = None,
    ) -> ExecutionJobOut:
        normalized_output = normalize_optional_output_arguments(output_arguments)
        rows = self._request(
            "POST",
            "execution_jobs",
            json_body={
                "ticket_id": ticket_id,
                "attempt_number": attempt_number,
                "provider": provider,
                "external_job_id": external_job_id,
                "external_job_key": external_job_key,
                "release_key": release_key,
                "process_name": process_name,
                "action": action,
                "admin_user_id": admin_user_id,
                "admin_email": admin_email,
                "admin_name": admin_name,
                "status": status.value,
                "started_at": started_at.isoformat() if started_at else None,
                "completed_at": completed_at.isoformat() if completed_at else None,
                "output_arguments": normalized_output,
                "error_details": error_details,
            },
        )
        r = rows[0]
        return self._row_to_execution_job(r)

    def _row_to_execution_job(self, r: dict[str, Any]) -> ExecutionJobOut:
        st_raw = r.get("started_at")
        ct_raw = r.get("completed_at")
        return ExecutionJobOut(
            id=r["id"],
            ticket_id=r["ticket_id"],
            attempt_number=int(r.get("attempt_number", 1)),
            provider=r.get("provider", "uipath"),
            external_job_id=r.get("external_job_id"),
            external_job_key=r.get("external_job_key"),
            release_key=r.get("release_key"),
            process_name=r.get("process_name"),
            action=r["action"],
            admin_user_id=r["admin_user_id"],
            admin_email=r["admin_email"],
            admin_name=r["admin_name"],
            status=ExecutionStatus(r["status"]),
            started_at=datetime.fromisoformat(st_raw.replace("Z", "+00:00")) if st_raw else None,
            completed_at=datetime.fromisoformat(ct_raw.replace("Z", "+00:00")) if ct_raw else None,
            output_arguments=normalize_optional_output_arguments(r.get("output_arguments")),
            error_details=r.get("error_details"),
            created_at=datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")),
        )

    def list_execution_jobs(self, ticket_id: str) -> list[ExecutionJobOut]:
        rows = self._request(
            "GET",
            "execution_jobs",
            params={"ticket_id": f"eq.{ticket_id}", "order": "created_at.desc"},
        ) or []
        return [self._row_to_execution_job(r) for r in rows]

    def get_admin_metrics(self) -> dict[str, Any]:
        rows = self._request("GET", "tickets", params={"select": "status,priority,category,approval_status"}) or []
        status_map: dict[str, int] = {}
        priority_map: dict[str, int] = {}
        category_map: dict[str, int] = {}
        approval_queue = 0

        for r in rows:
            status_map[r["status"]] = status_map.get(r["status"], 0) + 1
            priority_map[r["priority"]] = priority_map.get(r["priority"], 0) + 1
            category_map[r["category"]] = category_map.get(r["category"], 0) + 1
            if r["approval_status"] == ApprovalStatus.PENDING.value:
                approval_queue += 1

        return {
            "total_tickets": len(rows),
            "open_tickets": status_map.get(TicketStatus.OPEN.value, 0),
            "pending_approval_tickets": status_map.get(TicketStatus.PENDING_APPROVAL.value, 0),
            "in_progress_tickets": status_map.get(TicketStatus.IN_PROGRESS.value, 0),
            "resolved_tickets": status_map.get(TicketStatus.RESOLVED.value, 0),
            "closed_tickets": status_map.get(TicketStatus.CLOSED.value, 0),
            "high_priority_tickets": priority_map.get(TicketPriority.HIGH.value, 0),
            "approval_queue_count": approval_queue,
            "priority_distribution": [{"priority": p, "count": priority_map.get(p.value, 0)} for p in TicketPriority],
            "category_distribution": [{"category": c, "count": category_map.get(c.value, 0)} for c in TicketCategory],
        }

    def get_recent_activity(self, limit: int = 20) -> list[ActivityItem]:
        rows = self._request(
            "GET",
            "ticket_history",
            params={
                "select": "id,ticket_id,actor_name,actor_role,event_type,previous_value,new_value,created_at,tickets(ticket_number,subject)",
                "order": "created_at.desc",
                "limit": str(limit),
            },
        ) or []
        items: list[ActivityItem] = []
        for r in rows:
            ticket_info = r.get("tickets") or {}
            items.append(
                ActivityItem(
                    id=r["id"],
                    ticket_id=r["ticket_id"],
                    ticket_number=ticket_info.get("ticket_number", ""),
                    subject=ticket_info.get("subject", ""),
                    actor_name=r["actor_name"],
                    actor_role=r["actor_role"],
                    event_type=r["event_type"],
                    previous_value=r.get("previous_value"),
                    new_value=r.get("new_value"),
                    created_at=datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")),
                )
            )
        return items
