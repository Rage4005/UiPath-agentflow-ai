from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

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


class Repository(ABC):
    """Abstract persistence contract supporting both local SQLite and Supabase PostgreSQL."""

    @abstractmethod
    def initialize(self) -> None:
        """Create schema/seed defaults if needed."""

    @abstractmethod
    def health_check(self) -> bool:
        """Return True if database connection is healthy."""

    # --- Users / Profiles ---
    @abstractmethod
    def get_user_by_id(self, user_id: str) -> UserProfile | None: ...

    @abstractmethod
    def get_user_by_email(self, email: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def create_user(
        self,
        email: str,
        full_name: str,
        company: str,
        role: UserRole,
        password_hash: str | None = None,
        user_id: str | None = None,
    ) -> UserProfile: ...

    # --- Tickets ---
    @abstractmethod
    def find_recent_duplicate_ticket(
        self,
        customer_id: str,
        dedup_fingerprint: str,
        within_hours: int = 24,
    ) -> TicketSummary | None: ...

    @abstractmethod
    def create_ticket(self, data: dict[str, Any]) -> TicketSummary: ...

    @abstractmethod
    def get_ticket(self, ticket_id: str, include_internal: bool = False) -> TicketDetail | None: ...

    @abstractmethod
    def list_tickets(
        self,
        customer_id: str | None = None,
        status: TicketStatus | None = None,
        priority: TicketPriority | None = None,
        category: TicketCategory | None = None,
        search: str | None = None,
        limit: int = 100,
    ) -> list[TicketSummary]: ...

    @abstractmethod
    def update_ticket(self, ticket_id: str, updates: dict[str, Any]) -> TicketSummary | None: ...

    # --- Messages ---
    @abstractmethod
    def add_message(
        self,
        ticket_id: str,
        sender_id: str | None,
        sender_role: str,
        sender_name: str,
        content: str,
        is_internal_note: bool = False,
        is_ai_draft: bool = False,
    ) -> TicketMessageOut: ...

    # --- History ---
    @abstractmethod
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
    ) -> TicketHistoryOut: ...

    # --- Immutable Approval Audit Logs ---
    @abstractmethod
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
    ) -> ApprovalAuditOut: ...

    @abstractmethod
    def list_approval_audits(self, ticket_id: str) -> list[ApprovalAuditOut]: ...

    # --- Append-Only Execution Job Tracking ---
    @abstractmethod
    def claim_ticket_execution(
        self,
        ticket_id: str,
        allowed_statuses: list[ExecutionStatus],
        claim_status: ExecutionStatus = ExecutionStatus.QUEUED,
        claim_message: str = "Claiming execution slot...",
    ) -> TicketSummary | None:
        """Atomically transition execution_status only if currently in allowed_statuses."""

    @abstractmethod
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
    ) -> ExecutionJobOut: ...

    @abstractmethod
    def list_execution_jobs(self, ticket_id: str) -> list[ExecutionJobOut]: ...

    # --- Analytics ---
    @abstractmethod
    def get_admin_metrics(self) -> dict[str, Any]: ...

    @abstractmethod
    def get_recent_activity(self, limit: int = 20) -> list[ActivityItem]: ...
