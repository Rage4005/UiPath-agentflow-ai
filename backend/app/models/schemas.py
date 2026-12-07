from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.order_reference import normalize_order_reference
from app.core.output_normalization import (
    normalize_optional_output_arguments,
    normalize_output_arguments,
    parse_order_lookup_result,
)


class UserRole(str, Enum):
    CUSTOMER = "customer"
    AGENT = "agent"
    ADMIN = "admin"


class TicketCategory(str, Enum):
    ORDER_STATUS = "ORDER_STATUS"
    REFUND_REQUEST = "REFUND_REQUEST"
    PRODUCT_QUESTION = "PRODUCT_QUESTION"
    TECHNICAL_ISSUE = "TECHNICAL_ISSUE"
    GENERAL_ENQUIRY = "GENERAL_ENQUIRY"


class TicketPriority(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class TicketStatus(str, Enum):
    OPEN = "OPEN"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    IN_PROGRESS = "IN_PROGRESS"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class ApprovalStatus(str, Enum):
    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ExecutionStatus(str, Enum):
    NOT_REQUESTED = "NOT_REQUESTED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class MessagingDeliveryStatus(str, Enum):
    NOT_APPLICABLE = "NOT_APPLICABLE"
    APPROVED_NOT_SENT = "APPROVED_NOT_SENT"
    SENT = "SENT"
    FAILED = "FAILED"


class ApprovalDecisionType(str, Enum):
    APPROVED = "APPROVED"
    EDITED_AND_APPROVED = "EDITED_AND_APPROVED"
    REJECTED = "REJECTED"


# ---------------------------------------------------------------------------
# Auth & User Schemas
# ---------------------------------------------------------------------------
class UserProfile(BaseModel):
    id: str
    email: str
    full_name: str
    company: str = ""
    role: UserRole = UserRole.CUSTOMER
    created_at: datetime


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=120)
    company: str = Field(default="", max_length=120)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Please provide a valid email address.")
        return cleaned


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    auth_mode: str
    user: UserProfile


# ---------------------------------------------------------------------------
# AI Support Engine Schemas
# ---------------------------------------------------------------------------
class AIAnalysisResult(BaseModel):
    category: TicketCategory
    priority: TicketPriority
    confidence: float = Field(..., ge=0.0, le=1.0)
    suggested_response: str
    requires_human_approval: bool
    approval_reason: str | None = None
    reasoning: str
    provider: str
    model: str


class ChatAssistRequest(BaseModel):
    message: str = Field(..., min_length=3, max_length=4000)
    order_reference: str | None = Field(default=None, max_length=64)
    ticket_id: str | None = None
    auto_create_ticket: bool = True

    @field_validator("order_reference")
    @classmethod
    def _validate_chat_order_ref(cls, v: str | None) -> str | None:
        return normalize_order_reference(v)


class ChatAssistResponse(BaseModel):
    reply: str
    analysis: AIAnalysisResult
    ticket: "TicketSummary | None" = None
    duplicate_detected: bool = False
    existing_ticket_id: str | None = None
    existing_ticket_number: str | None = None


# ---------------------------------------------------------------------------
# Ticket Schemas
# ---------------------------------------------------------------------------
class CreateTicketRequest(BaseModel):
    subject: str = Field(..., min_length=4, max_length=200)
    description: str = Field(..., min_length=10, max_length=5000)
    order_reference: str | None = Field(default=None, max_length=64)
    allow_duplicate: bool = False

    @field_validator("order_reference")
    @classmethod
    def _validate_ticket_order_ref(cls, v: str | None) -> str | None:
        return normalize_order_reference(v)


class TicketMessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)
    is_internal_note: bool = False


class TicketMessageOut(BaseModel):
    id: str
    ticket_id: str
    sender_id: str | None = None
    sender_role: str
    sender_name: str
    content: str
    is_internal_note: bool = False
    is_ai_draft: bool = False
    created_at: datetime


class TicketHistoryOut(BaseModel):
    id: str
    ticket_id: str
    actor_id: str | None = None
    actor_name: str
    actor_role: str
    event_type: str
    previous_value: str | None = None
    new_value: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ApprovalAuditOut(BaseModel):
    id: str
    ticket_id: str
    admin_user_id: str
    admin_email: str
    admin_name: str
    original_ai_response: str
    edited_response: str | None = None
    final_response: str | None = None
    decision: ApprovalDecisionType
    decision_reason: str | None = None
    execution_status: ExecutionStatus
    execution_result: str | None = None
    messaging_status: MessagingDeliveryStatus = MessagingDeliveryStatus.NOT_APPLICABLE
    created_at: datetime


class TicketSummary(BaseModel):
    id: str
    ticket_number: str
    customer_id: str
    customer_name: str
    customer_email: str
    subject: str
    description: str
    order_reference: str | None = None
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus
    approval_status: ApprovalStatus
    requires_human_approval: bool
    approval_reason: str | None = None
    execution_status: ExecutionStatus = ExecutionStatus.NOT_REQUESTED
    execution_provider: str = "none"
    execution_result: str | None = None
    external_job_id: str | None = None
    messaging_status: MessagingDeliveryStatus = MessagingDeliveryStatus.NOT_APPLICABLE
    escalated: bool = False
    resolution_confirmed: bool = False
    resolution_note: str | None = None
    ai_provider: str
    ai_confidence: float
    ai_reasoning: str
    suggested_response: str
    approved_response: str | None = None
    assigned_to: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None = None


class OrderLookupResultOut(BaseModel):
    lookup_status: Literal["FOUND", "NOT_FOUND", "MISSING_REFERENCE", "MALFORMED"]
    reference_id: str | None = None
    order_status: str | None = None
    tracking_number: str | None = None
    estimated_delivery: str | None = None
    summary: str | None = None
    error_message: str | None = None


class MockOrderOut(BaseModel):
    order_reference: str
    customer_name: str
    order_status: str
    tracking_number: str
    estimated_delivery: str


class MockOrderLookupContractOut(BaseModel):
    found: bool
    order: MockOrderOut | None = None
    out_referenceId: str
    out_orderStatus: str
    out_trackingNumber: str
    out_estimatedDelivery: str
    out_summary: str


class TicketDetail(TicketSummary):
    messages: list[TicketMessageOut] = Field(default_factory=list)
    history: list[TicketHistoryOut] = Field(default_factory=list)
    approval_audits: list[ApprovalAuditOut] = Field(default_factory=list)
    execution_jobs: list["ExecutionJobOut"] = Field(default_factory=list)
    latest_order_lookup: OrderLookupResultOut | None = None

    @model_validator(mode="after")
    def _derive_latest_order_lookup(self) -> "TicketDetail":
        if self.latest_order_lookup is None and self.execution_jobs:
            for job in self.execution_jobs:
                if job.order_lookup_result is not None:
                    self.latest_order_lookup = job.order_lookup_result
                    break
        return self


class TicketUpdateAdminRequest(BaseModel):
    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    category: TicketCategory | None = None
    order_reference: str | None = Field(default=None, max_length=100)
    assigned_to: str | None = None
    resolution_confirmed: bool = False
    resolution_note: str | None = Field(default=None, max_length=1000)

    @field_validator("order_reference")
    @classmethod
    def _validate_admin_order_ref(cls, v: str | None) -> str | None:
        return normalize_order_reference(v)


class ApprovalDecisionRequest(BaseModel):
    response_text: str | None = Field(default=None, max_length=4000)
    reason: str | None = Field(default=None, max_length=1000)
    resolve_ticket: bool = False
    resolution_confirmed: bool = False
    resolution_note: str | None = Field(default=None, max_length=1000)


class ExecuteTicketRequest(BaseModel):
    action: str = Field(default="dispatch_automation", max_length=100)
    release_key: str | None = Field(default=None, max_length=128)
    allow_retry: bool = False
    notes: str | None = Field(default=None, max_length=1000)


class ExecutionJobOut(BaseModel):
    id: str
    ticket_id: str
    attempt_number: int = 1
    provider: str = "uipath"
    external_job_id: str | None = None
    external_job_key: str | None = None
    release_key: str | None = None
    process_name: str | None = None
    action: str
    admin_user_id: str
    admin_email: str
    admin_name: str
    status: ExecutionStatus
    started_at: datetime | None = None
    completed_at: datetime | None = None
    output_arguments: dict[str, Any] | None = None
    order_lookup_result: OrderLookupResultOut | None = None
    error_details: str | None = None
    created_at: datetime

    @field_validator("output_arguments", mode="before")
    @classmethod
    def _normalize_output_args(cls, v: Any) -> dict[str, Any] | None:
        return normalize_optional_output_arguments(v)

    @model_validator(mode="after")
    def _populate_order_lookup_result(self) -> "ExecutionJobOut":
        if self.order_lookup_result is None:
            parsed = parse_order_lookup_result(
                self.output_arguments,
                error_details=self.error_details,
                action=self.action,
                status=self.status.value,
            )
            if parsed is not None:
                self.order_lookup_result = OrderLookupResultOut(**parsed)
        return self


# ---------------------------------------------------------------------------
# UiPath Orchestrator Integration Schemas (never expose client_secret/tokens)
# ---------------------------------------------------------------------------
class UiPathReleaseOut(BaseModel):
    id: int | str | None = None
    key: str
    name: str
    process_key: str | None = None
    process_version: str | None = None
    description: str | None = None


class UiPathFolderOut(BaseModel):
    id: int | str
    key: str
    display_name: str


class UiPathConnectionStatusOut(BaseModel):
    provider: str = "uipath"
    configured: bool
    connected: bool
    token_acquired: bool
    token_scope: str = "OR.Execution OR.Jobs"
    organization_name: str = ""
    tenant_name: str = ""
    folder_configured: bool = False
    folder_name: str | None = None
    missing_fields: list[str] = Field(default_factory=list)
    releases_count: int = 0
    releases: list[UiPathReleaseOut] = Field(default_factory=list)
    error: str | None = None
    last_synced_at: datetime | None = None
    checked_at: datetime


class UiPathJobStatusOut(BaseModel):
    job_id: str
    key: str | None = None
    release_key: str | None = None
    release_name: str | None = None
    uipath_state: str
    execution_status: ExecutionStatus
    info: str | None = None
    host_machine: str | None = None
    output_arguments: dict[str, Any] = Field(default_factory=dict)
    output_parse_error: str | None = None
    order_lookup_result: OrderLookupResultOut | None = None
    creation_time: datetime | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None

    @field_validator("output_arguments", mode="before")
    @classmethod
    def _normalize_job_output_args(cls, v: Any) -> dict[str, Any]:
        return normalize_output_arguments(v)

    @model_validator(mode="after")
    def _populate_status_order_lookup(self) -> "UiPathJobStatusOut":
        if self.order_lookup_result is None:
            parsed = parse_order_lookup_result(
                self.output_arguments,
                error_details=self.output_parse_error,
                status=self.execution_status.value,
            )
            if parsed is not None:
                self.order_lookup_result = OrderLookupResultOut(**parsed)
        return self


# ---------------------------------------------------------------------------
# Admin Analytics & Activity Schemas
# ---------------------------------------------------------------------------
class PriorityCount(BaseModel):
    priority: TicketPriority
    count: int


class CategoryCount(BaseModel):
    category: TicketCategory
    count: int


class ActivityItem(BaseModel):
    id: str
    ticket_id: str
    ticket_number: str
    subject: str
    actor_name: str
    actor_role: str
    event_type: str
    previous_value: str | None = None
    new_value: str | None = None
    created_at: datetime


class AdminMetricsResponse(BaseModel):
    total_tickets: int
    open_tickets: int
    pending_approval_tickets: int
    in_progress_tickets: int
    resolved_tickets: int
    closed_tickets: int
    high_priority_tickets: int
    approval_queue_count: int
    priority_distribution: list[PriorityCount]
    category_distribution: list[CategoryCount]
    recent_activity: list[ActivityItem]
