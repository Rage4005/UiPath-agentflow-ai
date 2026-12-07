from fastapi import APIRouter, Depends, Query

from app.api.deps import get_current_user, get_ticket_service
from app.models.schemas import (
    ChatAssistRequest,
    ChatAssistResponse,
    CreateTicketRequest,
    TicketCategory,
    TicketDetail,
    TicketMessageCreate,
    TicketMessageOut,
    TicketPriority,
    TicketStatus,
    TicketSummary,
    UserProfile,
)
from app.services.ticket_service import TicketService

router = APIRouter(tags=["Customer Support & Tickets"])


@router.post("/chat/assist", response_model=ChatAssistResponse)
async def chat_assist(
    payload: ChatAssistRequest,
    current_user: UserProfile = Depends(get_current_user),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> ChatAssistResponse:
    return await ticket_service.chat_assist(current_user, payload)


@router.post("/tickets", response_model=TicketDetail, status_code=201)
async def create_ticket(
    payload: CreateTicketRequest,
    current_user: UserProfile = Depends(get_current_user),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> TicketDetail:
    return await ticket_service.create_ticket(current_user, payload)


@router.get("/tickets", response_model=list[TicketSummary])
def list_tickets(
    status: TicketStatus | None = Query(default=None),
    priority: TicketPriority | None = Query(default=None),
    category: TicketCategory | None = Query(default=None),
    search: str | None = Query(default=None),
    current_user: UserProfile = Depends(get_current_user),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> list[TicketSummary]:
    return ticket_service.list_tickets_for_user(
        user=current_user,
        status=status,
        priority=priority,
        category=category,
        search=search,
    )


@router.get("/tickets/{ticket_id}", response_model=TicketDetail)
def get_ticket(
    ticket_id: str,
    current_user: UserProfile = Depends(get_current_user),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> TicketDetail:
    return ticket_service.get_ticket_for_user(current_user, ticket_id)


@router.post("/tickets/{ticket_id}/messages", response_model=TicketMessageOut, status_code=201)
def add_ticket_message(
    ticket_id: str,
    payload: TicketMessageCreate,
    current_user: UserProfile = Depends(get_current_user),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> TicketMessageOut:
    return ticket_service.add_ticket_message(current_user, ticket_id, payload)
