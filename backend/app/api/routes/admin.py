from fastapi import APIRouter, Depends, Query

from app.api.deps import get_ticket_service, get_uipath_provider, require_staff
from app.models.schemas import (
    AdminMetricsResponse,
    ApprovalAuditOut,
    ApprovalDecisionRequest,
    ExecuteTicketRequest,
    ExecutionJobOut,
    MockOrderLookupContractOut,
    MockOrderOut,
    TicketCategory,
    TicketDetail,
    TicketPriority,
    TicketStatus,
    TicketSummary,
    TicketUpdateAdminRequest,
    UiPathConnectionStatusOut,
    UiPathJobStatusOut,
    UiPathReleaseOut,
    UserProfile,
)
from app.services.integrations.uipath_provider import UiPathOrchestratorProvider
from app.services.mock_orders import list_mock_orders, lookup_mock_order
from app.services.ticket_service import TicketService

router = APIRouter(prefix="/admin", tags=["Admin Operations"])


@router.get("/metrics", response_model=AdminMetricsResponse)
def get_metrics(
    staff_user: UserProfile = Depends(require_staff),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> AdminMetricsResponse:
    return ticket_service.get_admin_metrics(staff_user)


@router.get("/tickets", response_model=list[TicketSummary])
def admin_list_tickets(
    status: TicketStatus | None = Query(default=None),
    priority: TicketPriority | None = Query(default=None),
    category: TicketCategory | None = Query(default=None),
    search: str | None = Query(default=None),
    staff_user: UserProfile = Depends(require_staff),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> list[TicketSummary]:
    return ticket_service.list_tickets_for_user(
        user=staff_user,
        status=status,
        priority=priority,
        category=category,
        search=search,
    )


@router.patch("/tickets/{ticket_id}", response_model=TicketDetail)
def admin_update_ticket(
    ticket_id: str,
    payload: TicketUpdateAdminRequest,
    staff_user: UserProfile = Depends(require_staff),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> TicketDetail:
    return ticket_service.update_ticket_admin(staff_user, ticket_id, payload)


@router.post("/tickets/{ticket_id}/approve", response_model=TicketDetail)
async def admin_approve_ticket(
    ticket_id: str,
    payload: ApprovalDecisionRequest,
    staff_user: UserProfile = Depends(require_staff),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> TicketDetail:
    return await ticket_service.approve_ticket(staff_user, ticket_id, payload)


@router.post("/tickets/{ticket_id}/reject", response_model=TicketDetail)
def admin_reject_ticket(
    ticket_id: str,
    payload: ApprovalDecisionRequest,
    staff_user: UserProfile = Depends(require_staff),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> TicketDetail:
    return ticket_service.reject_ticket(staff_user, ticket_id, payload)


@router.post("/tickets/{ticket_id}/execute", response_model=TicketDetail)
async def admin_execute_ticket(
    ticket_id: str,
    payload: ExecuteTicketRequest,
    staff_user: UserProfile = Depends(require_staff),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> TicketDetail:
    return await ticket_service.execute_ticket_automation(staff_user, ticket_id, payload)


@router.post("/tickets/{ticket_id}/execution/cancel", response_model=TicketDetail)
async def admin_cancel_execution(
    ticket_id: str,
    staff_user: UserProfile = Depends(require_staff),
    ticket_service: TicketService = Depends(get_ticket_service),
    uipath_provider: UiPathOrchestratorProvider = Depends(get_uipath_provider),
) -> TicketDetail:
    return await ticket_service.cancel_ticket_execution(staff_user, ticket_id, uipath_provider=uipath_provider)


@router.get("/tickets/{ticket_id}/execution/jobs", response_model=list[ExecutionJobOut])
def admin_list_execution_jobs(
    ticket_id: str,
    staff_user: UserProfile = Depends(require_staff),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> list[ExecutionJobOut]:
    return ticket_service.list_ticket_execution_jobs(staff_user, ticket_id)


@router.get("/tickets/{ticket_id}/audits", response_model=list[ApprovalAuditOut])
def admin_list_audits(
    ticket_id: str,
    staff_user: UserProfile = Depends(require_staff),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> list[ApprovalAuditOut]:
    return ticket_service.list_ticket_audits(staff_user, ticket_id)


@router.post("/tickets/{ticket_id}/execution/sync", response_model=TicketDetail)
async def admin_sync_execution_status(
    ticket_id: str,
    staff_user: UserProfile = Depends(require_staff),
    ticket_service: TicketService = Depends(get_ticket_service),
    uipath_provider: UiPathOrchestratorProvider = Depends(get_uipath_provider),
) -> TicketDetail:
    return await ticket_service.sync_uipath_job_status(staff_user, ticket_id, uipath_provider)


# ---------------------------------------------------------------------------
# UiPath Orchestrator Connection Health, Process Discovery & Job Status
# ---------------------------------------------------------------------------
@router.get("/integrations/uipath/health", response_model=UiPathConnectionStatusOut)
async def uipath_connection_health(
    _: UserProfile = Depends(require_staff),
    uipath_provider: UiPathOrchestratorProvider = Depends(get_uipath_provider),
) -> UiPathConnectionStatusOut:
    return await uipath_provider.check_health()


@router.get("/integrations/uipath/processes", response_model=list[UiPathReleaseOut])
async def uipath_list_processes(
    _: UserProfile = Depends(require_staff),
    uipath_provider: UiPathOrchestratorProvider = Depends(get_uipath_provider),
) -> list[UiPathReleaseOut]:
    return await uipath_provider.list_processes()


@router.get("/integrations/uipath/jobs/{job_id}", response_model=UiPathJobStatusOut)
async def uipath_get_job_status(
    job_id: str,
    _: UserProfile = Depends(require_staff),
    uipath_provider: UiPathOrchestratorProvider = Depends(get_uipath_provider),
) -> UiPathJobStatusOut:
    return await uipath_provider.get_job_status(job_id)


# ---------------------------------------------------------------------------
# Phase 3.2 Mock Order Reference Catalog (Read-only business test data)
# ---------------------------------------------------------------------------
@router.get("/orders", response_model=list[MockOrderOut])
def admin_list_mock_orders(
    _: UserProfile = Depends(require_staff),
) -> list[MockOrderOut]:
    return list_mock_orders()


@router.get("/orders/{order_reference}", response_model=MockOrderLookupContractOut)
def admin_lookup_mock_order(
    order_reference: str,
    ticket_number: str | None = Query(default=None),
    _: UserProfile = Depends(require_staff),
) -> MockOrderLookupContractOut:
    return lookup_mock_order(order_reference=order_reference, reference_id=ticket_number)
