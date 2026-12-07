import hashlib
import re
from datetime import datetime, timezone

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.order_reference import extract_order_reference
from app.models.schemas import (
    AdminMetricsResponse,
    ApprovalAuditOut,
    ApprovalDecisionRequest,
    ApprovalDecisionType,
    ApprovalStatus,
    ChatAssistRequest,
    ChatAssistResponse,
    CreateTicketRequest,
    ExecuteTicketRequest,
    ExecutionJobOut,
    ExecutionStatus,
    MessagingDeliveryStatus,
    TicketCategory,
    TicketDetail,
    TicketMessageCreate,
    TicketMessageOut,
    TicketPriority,
    TicketStatus,
    TicketSummary,
    TicketUpdateAdminRequest,
    UserProfile,
    UserRole,
)
from app.repositories.base import Repository
from app.services.ai.engine import AISupportEngine
from app.services.integrations.execution import ExternalExecutionProvider, UnconfiguredExecutionProvider
from app.services.integrations.messaging import MessagingProvider, UnconfiguredMessagingProvider
from app.services.integrations.uipath_provider import UiPathOrchestratorProvider


def compute_dedup_fingerprint(subject: str, description: str, order_reference: str | None = None) -> str:
    """Create a deterministic normalized fingerprint to prevent accidental duplicate tickets."""
    norm_subject = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", "", subject.lower())).strip()
    norm_desc = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", "", description.lower())).strip()
    norm_ref = (order_reference or "").strip().lower()
    raw = f"{norm_subject}|{norm_desc[:240]}|{norm_ref}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _is_staff(user: UserProfile) -> bool:
    return user.role in (UserRole.ADMIN, UserRole.AGENT)


class TicketService:
    """
    Core ticket orchestration, duplicate prevention, AI triage, human-in-the-loop
    approval governance, immutable audit logging, and separated execution tracking.
    """

    def __init__(
        self,
        repo: Repository,
        ai_engine: AISupportEngine,
        messaging_provider: MessagingProvider | None = None,
        execution_provider: ExternalExecutionProvider | None = None,
    ) -> None:
        self.repo = repo
        self.ai_engine = ai_engine
        self.messaging_provider = messaging_provider or UnconfiguredMessagingProvider()
        self.execution_provider = execution_provider or UnconfiguredExecutionProvider()

    async def create_ticket(self, user: UserProfile, payload: CreateTicketRequest) -> TicketDetail:
        analysis = await self.ai_engine.analyze(
            subject=payload.subject,
            description=payload.description,
            order_reference=payload.order_reference,
        )

        resolved_order_reference = payload.order_reference
        order_reference_source: str | None = "explicit_input" if resolved_order_reference else None
        if resolved_order_reference is None and analysis.category == TicketCategory.ORDER_STATUS:
            extracted_ref = extract_order_reference(payload.description, payload.subject)
            if extracted_ref:
                resolved_order_reference = extracted_ref
                order_reference_source = "extracted_from_message"
                if self.ai_engine.provider.provider_name == "heuristic":
                    analysis = await self.ai_engine.analyze(
                        subject=payload.subject,
                        description=payload.description,
                        order_reference=resolved_order_reference,
                    )

        fingerprint = compute_dedup_fingerprint(
            subject=payload.subject,
            description=payload.description,
            order_reference=resolved_order_reference,
        )

        if not payload.allow_duplicate:
            existing = self.repo.find_recent_duplicate_ticket(
                customer_id=user.id,
                dedup_fingerprint=fingerprint,
                within_hours=24,
            )
            if existing:
                raise ConflictError(
                    message=(
                        f"A matching active ticket ({existing.ticket_number}) was already created recently. "
                        "View the existing ticket or confirm duplicate submission if this is a separate issue."
                    ),
                    code="DUPLICATE_TICKET",
                    details={
                        "existing_ticket_id": existing.id,
                        "existing_ticket_number": existing.ticket_number,
                    },
                )

        initial_status = (
            TicketStatus.PENDING_APPROVAL.value
            if analysis.requires_human_approval
            else TicketStatus.OPEN.value
        )
        approval_status = (
            ApprovalStatus.PENDING.value
            if analysis.requires_human_approval
            else ApprovalStatus.NOT_REQUIRED.value
        )
        execution_status = (
            ExecutionStatus.AWAITING_APPROVAL.value
            if analysis.requires_human_approval
            else ExecutionStatus.NOT_REQUESTED.value
        )
        escalated = analysis.priority == TicketPriority.HIGH

        metadata: dict[str, object] = {
            "ai_model": analysis.model,
            "automation_target": "uipath_pending_connector",
        }
        if order_reference_source:
            metadata["order_reference_source"] = order_reference_source

        ticket = self.repo.create_ticket(
            {
                "customer_id": user.id,
                "customer_name": user.full_name,
                "customer_email": user.email,
                "subject": payload.subject.strip(),
                "description": payload.description.strip(),
                "order_reference": resolved_order_reference,
                "category": analysis.category.value,
                "priority": analysis.priority.value,
                "status": initial_status,
                "approval_status": approval_status,
                "requires_human_approval": analysis.requires_human_approval,
                "approval_reason": analysis.approval_reason,
                "execution_status": execution_status,
                "execution_provider": self.execution_provider.provider_name,
                "execution_result": None,
                "messaging_status": MessagingDeliveryStatus.NOT_APPLICABLE.value,
                "escalated": escalated,
                "resolution_confirmed": False,
                "resolution_note": None,
                "ai_provider": analysis.provider,
                "ai_confidence": analysis.confidence,
                "ai_reasoning": analysis.reasoning,
                "suggested_response": analysis.suggested_response,
                "dedup_fingerprint": fingerprint,
                "metadata": metadata,
            }
        )

        # Record initial customer description as first message
        self.repo.add_message(
            ticket_id=ticket.id,
            sender_id=user.id,
            sender_role=user.role.value,
            sender_name=user.full_name,
            content=payload.description.strip(),
            is_internal_note=False,
            is_ai_draft=False,
        )

        # Record AI response (draft if awaiting human approval, visible otherwise)
        self.repo.add_message(
            ticket_id=ticket.id,
            sender_id=None,
            sender_role="ai",
            sender_name="AgentFlow AI Engine",
            content=analysis.suggested_response,
            is_internal_note=False,
            is_ai_draft=analysis.requires_human_approval,
        )

        self.repo.add_history(
            ticket_id=ticket.id,
            actor_id=user.id,
            actor_name=user.full_name,
            actor_role=user.role.value,
            event_type="CREATED",
            new_value=ticket.ticket_number,
            details={"category": ticket.category.value, "priority": ticket.priority.value},
        )
        self.repo.add_history(
            ticket_id=ticket.id,
            actor_id=None,
            actor_name="AgentFlow AI Engine",
            actor_role="ai",
            event_type="AI_CLASSIFIED",
            new_value=f"{analysis.category.value} / {analysis.priority.value}",
            details={
                "provider": analysis.provider,
                "model": analysis.model,
                "confidence": analysis.confidence,
                "requires_human_approval": analysis.requires_human_approval,
                **(
                    {"extracted_order_reference": resolved_order_reference}
                    if order_reference_source == "extracted_from_message"
                    else {}
                ),
            },
        )
        if escalated:
            self.repo.add_history(
                ticket_id=ticket.id,
                actor_id=None,
                actor_name="AgentFlow Policy Engine",
                actor_role="system",
                event_type="ESCALATED",
                new_value="HIGH_PRIORITY_ESCALATION",
                details={"priority": analysis.priority.value},
            )
        if analysis.requires_human_approval:
            self.repo.add_history(
                ticket_id=ticket.id,
                actor_id=None,
                actor_name="AgentFlow Policy Engine",
                actor_role="system",
                event_type="APPROVAL_REQUESTED",
                new_value=ApprovalStatus.PENDING.value,
                details={"reason": analysis.approval_reason},
            )

        detail = self.repo.get_ticket(ticket.id, include_internal=_is_staff(user))
        assert detail is not None
        return detail

    async def chat_assist(self, user: UserProfile, payload: ChatAssistRequest) -> ChatAssistResponse:
        if payload.ticket_id:
            existing = self.get_ticket_for_user(user, payload.ticket_id)
            self.repo.add_message(
                ticket_id=existing.id,
                sender_id=user.id,
                sender_role=user.role.value,
                sender_name=user.full_name,
                content=payload.message.strip(),
            )
            self.repo.add_history(
                ticket_id=existing.id,
                actor_id=user.id,
                actor_name=user.full_name,
                actor_role=user.role.value,
                event_type="MESSAGE_ADDED",
                new_value="Customer chat follow-up",
            )
            analysis = await self.ai_engine.analyze(
                subject=existing.subject,
                description=payload.message,
                order_reference=payload.order_reference or existing.order_reference,
            )
            reply = (
                f"Your update has been added to ticket {existing.ticket_number}. "
                "It has been queued for human specialist review."
                if analysis.requires_human_approval
                else analysis.suggested_response
            )
            self.repo.add_message(
                ticket_id=existing.id,
                sender_id=None,
                sender_role="ai",
                sender_name="AgentFlow AI Engine",
                content=reply,
                is_ai_draft=analysis.requires_human_approval,
            )
            refreshed = self.repo.get_ticket(existing.id, include_internal=_is_staff(user))
            summary = (
                TicketSummary(
                    **refreshed.model_dump(
                        exclude={"messages", "history", "approval_audits", "execution_jobs", "latest_order_lookup"}
                    )
                )
                if refreshed
                else None
            )
            return ChatAssistResponse(reply=reply, analysis=analysis, ticket=summary)

        first_line = payload.message.strip().splitlines()[0]
        derived_subject = (first_line[:77] + "...") if len(first_line) > 80 else first_line
        if len(derived_subject) < 4:
            derived_subject = "Customer Support Request"

        analysis = await self.ai_engine.analyze(
            subject=derived_subject,
            description=payload.message,
            order_reference=payload.order_reference,
        )

        if not payload.auto_create_ticket:
            if (
                payload.order_reference is None
                and analysis.category == TicketCategory.ORDER_STATUS
                and self.ai_engine.provider.provider_name == "heuristic"
            ):
                extracted_preview = extract_order_reference(payload.message)
                if extracted_preview:
                    analysis = await self.ai_engine.analyze(
                        subject=derived_subject,
                        description=payload.message,
                        order_reference=extracted_preview,
                    )
            return ChatAssistResponse(reply=analysis.suggested_response, analysis=analysis)

        try:
            created = await self.create_ticket(
                user,
                CreateTicketRequest(
                    subject=derived_subject,
                    description=payload.message,
                    order_reference=payload.order_reference,
                    allow_duplicate=False,
                ),
            )
            reply = (
                f"Ticket {created.ticket_number} has been logged ({created.category.value.replace('_', ' ').title()}, "
                f"{created.priority.value} priority). Because this request falls under human governance policy "
                f"({created.approval_reason}), a draft response has been queued for specialist approval."
                if created.requires_human_approval
                else f"Ticket {created.ticket_number} created. {analysis.suggested_response}"
            )
            summary = TicketSummary(
                **created.model_dump(
                    exclude={"messages", "history", "approval_audits", "execution_jobs", "latest_order_lookup"}
                )
            )
            return ChatAssistResponse(reply=reply, analysis=analysis, ticket=summary)
        except ConflictError as exc:
            existing_id = exc.details.get("existing_ticket_id")
            existing_num = exc.details.get("existing_ticket_number")
            existing_detail = self.repo.get_ticket(existing_id, include_internal=False) if existing_id else None
            summary = (
                TicketSummary(
                    **existing_detail.model_dump(
                        exclude={"messages", "history", "approval_audits", "execution_jobs", "latest_order_lookup"}
                    )
                )
                if existing_detail
                else None
            )
            return ChatAssistResponse(
                reply=(
                    f"We noticed an active ticket ({existing_num}) matching this request. "
                    "To prevent duplicates, you can continue that conversation directly."
                ),
                analysis=analysis,
                ticket=summary,
                duplicate_detected=True,
                existing_ticket_id=existing_id,
                existing_ticket_number=existing_num,
            )

    def list_tickets_for_user(
        self,
        user: UserProfile,
        status: TicketStatus | None = None,
        priority: TicketPriority | None = None,
        category: TicketCategory | None = None,
        search: str | None = None,
    ) -> list[TicketSummary]:
        customer_filter = None if _is_staff(user) else user.id
        return self.repo.list_tickets(
            customer_id=customer_filter,
            status=status,
            priority=priority,
            category=category,
            search=search,
        )

    def get_ticket_for_user(self, user: UserProfile, ticket_id: str) -> TicketDetail:
        staff = _is_staff(user)
        ticket = self.repo.get_ticket(ticket_id, include_internal=staff)
        if not ticket:
            raise NotFoundError("Ticket not found.")
        if not staff and ticket.customer_id != user.id:
            raise ForbiddenError("You do not have access to this ticket.")
        return ticket

    def add_ticket_message(
        self,
        user: UserProfile,
        ticket_id: str,
        payload: TicketMessageCreate,
    ) -> TicketMessageOut:
        ticket = self.get_ticket_for_user(user, ticket_id)
        if payload.is_internal_note and not _is_staff(user):
            raise ForbiddenError("Only support staff can add internal notes.")

        msg = self.repo.add_message(
            ticket_id=ticket.id,
            sender_id=user.id,
            sender_role=user.role.value,
            sender_name=user.full_name,
            content=payload.content.strip(),
            is_internal_note=payload.is_internal_note,
        )
        self.repo.add_history(
            ticket_id=ticket.id,
            actor_id=user.id,
            actor_name=user.full_name,
            actor_role=user.role.value,
            event_type="INTERNAL_NOTE_ADDED" if payload.is_internal_note else "MESSAGE_ADDED",
            new_value=payload.content.strip()[:120],
        )
        return msg

    def update_ticket_admin(
        self,
        admin_user: UserProfile,
        ticket_id: str,
        payload: TicketUpdateAdminRequest,
    ) -> TicketDetail:
        if not _is_staff(admin_user):
            raise ForbiddenError("Admin or agent privileges required.")

        current = self.get_ticket_for_user(admin_user, ticket_id)
        updates: dict[str, object] = {}

        if payload.status and payload.status != current.status:
            if payload.status == TicketStatus.RESOLVED and not payload.resolution_confirmed:
                raise ValidationError(
                    message="Explicit resolution confirmation is required before marking a ticket RESOLVED.",
                    code="RESOLUTION_CONFIRMATION_REQUIRED",
                )
            updates["status"] = payload.status.value
            if payload.status == TicketStatus.RESOLVED:
                updates["resolved_at"] = datetime.now(timezone.utc).isoformat()
                updates["resolution_confirmed"] = True
                if payload.resolution_note:
                    updates["resolution_note"] = payload.resolution_note.strip()
            elif payload.status == TicketStatus.CLOSED:
                updates["resolved_at"] = datetime.now(timezone.utc).isoformat()
            elif current.resolved_at is not None:
                updates["resolved_at"] = None
                updates["resolution_confirmed"] = False
            self.repo.add_history(
                ticket_id=current.id,
                actor_id=admin_user.id,
                actor_name=admin_user.full_name,
                actor_role=admin_user.role.value,
                event_type="STATUS_CHANGED",
                previous_value=current.status.value,
                new_value=payload.status.value,
                details={
                    "resolution_confirmed": payload.resolution_confirmed,
                    "resolution_note": payload.resolution_note,
                },
            )

        if payload.priority and payload.priority != current.priority:
            updates["priority"] = payload.priority.value
            if payload.priority == TicketPriority.HIGH and not current.escalated:
                updates["escalated"] = True
                self.repo.add_history(
                    ticket_id=current.id,
                    actor_id=admin_user.id,
                    actor_name=admin_user.full_name,
                    actor_role=admin_user.role.value,
                    event_type="ESCALATED",
                    new_value="HIGH_PRIORITY_ESCALATION",
                )
            self.repo.add_history(
                ticket_id=current.id,
                actor_id=admin_user.id,
                actor_name=admin_user.full_name,
                actor_role=admin_user.role.value,
                event_type="PRIORITY_CHANGED",
                previous_value=current.priority.value,
                new_value=payload.priority.value,
            )

        if payload.category and payload.category != current.category:
            updates["category"] = payload.category.value
            self.repo.add_history(
                ticket_id=current.id,
                actor_id=admin_user.id,
                actor_name=admin_user.full_name,
                actor_role=admin_user.role.value,
                event_type="CATEGORY_CHANGED",
                previous_value=current.category.value,
                new_value=payload.category.value,
            )

        if payload.order_reference is not None:
            cleaned_ref = payload.order_reference.strip() or None
            if cleaned_ref != current.order_reference:
                updates["order_reference"] = cleaned_ref
                self.repo.add_history(
                    ticket_id=current.id,
                    actor_id=admin_user.id,
                    actor_name=admin_user.full_name,
                    actor_role=admin_user.role.value,
                    event_type="ORDER_REFERENCE_UPDATED",
                    previous_value=current.order_reference,
                    new_value=cleaned_ref,
                )

        if payload.assigned_to is not None and payload.assigned_to != current.assigned_to:
            updates["assigned_to"] = payload.assigned_to or None

        if updates:
            self.repo.update_ticket(current.id, updates)

        return self.get_ticket_for_user(admin_user, current.id)

    async def approve_ticket(
        self,
        admin_user: UserProfile,
        ticket_id: str,
        payload: ApprovalDecisionRequest,
    ) -> TicketDetail:
        if not _is_staff(admin_user):
            raise ForbiddenError("Admin or agent privileges required.")

        if payload.resolve_ticket and not payload.resolution_confirmed:
            raise ValidationError(
                message="Explicit resolution confirmation is required before resolving a ticket.",
                code="RESOLUTION_CONFIRMATION_REQUIRED",
            )

        current = self.get_ticket_for_user(admin_user, ticket_id)
        original_ai_response = current.suggested_response
        final_response = (payload.response_text if payload.response_text is not None else original_ai_response).strip()
        if not final_response:
            raise ValidationError("Approved response text cannot be empty.", code="EMPTY_RESPONSE")

        was_edited = final_response != original_ai_response.strip()
        edited_response = final_response if was_edited else None
        decision_type = ApprovalDecisionType.EDITED_AND_APPROVED if was_edited else ApprovalDecisionType.APPROVED

        # Attempt outbound customer delivery ONLY via configured messaging integration
        delivery = await self.messaging_provider.send_customer_message(
            ticket_id=current.id,
            ticket_number=current.ticket_number,
            recipient_email=current.customer_email,
            recipient_name=current.customer_name,
            subject=current.subject,
            body=final_response,
        )

        # Approval NEVER automatically executes an external financial/automation job (stays APPROVED)
        next_exec_status = ExecutionStatus.APPROVED
        next_status = TicketStatus.RESOLVED if payload.resolve_ticket else TicketStatus.IN_PROGRESS

        updates: dict[str, object] = {
            "approval_status": ApprovalStatus.APPROVED.value,
            "approved_response": final_response,
            "status": next_status.value,
            "execution_status": next_exec_status.value,
            "execution_result": delivery.detail,
            "messaging_status": delivery.status.value,
            "assigned_to": current.assigned_to or admin_user.id,
        }
        if next_status == TicketStatus.RESOLVED:
            updates["resolved_at"] = datetime.now(timezone.utc).isoformat()
            updates["resolution_confirmed"] = True
            updates["resolution_note"] = (payload.resolution_note or payload.reason or "Verified by administrator").strip()

        self.repo.update_ticket(current.id, updates)

        # Only record customer-facing sent message if messaging integration actually delivered it
        if delivery.sent:
            self.repo.add_message(
                ticket_id=current.id,
                sender_id=admin_user.id,
                sender_role=admin_user.role.value,
                sender_name=f"{admin_user.full_name} (Approved & Sent)",
                content=final_response,
                is_internal_note=False,
                is_ai_draft=False,
            )

        self.repo.add_approval_audit(
            ticket_id=current.id,
            admin_user_id=admin_user.id,
            admin_email=admin_user.email,
            admin_name=admin_user.full_name,
            original_ai_response=original_ai_response,
            edited_response=edited_response,
            final_response=final_response,
            decision=decision_type,
            decision_reason=payload.reason,
            execution_status=next_exec_status,
            execution_result=delivery.detail,
            messaging_status=delivery.status,
        )

        self.repo.add_history(
            ticket_id=current.id,
            actor_id=admin_user.id,
            actor_name=admin_user.full_name,
            actor_role=admin_user.role.value,
            event_type=decision_type.value,
            previous_value=current.approval_status.value,
            new_value=ApprovalStatus.APPROVED.value,
            details={
                "edited": was_edited,
                "resolved": payload.resolve_ticket,
                "messaging_status": delivery.status.value,
                "execution_status": next_exec_status.value,
            },
        )
        return self.get_ticket_for_user(admin_user, current.id)

    def reject_ticket(
        self,
        admin_user: UserProfile,
        ticket_id: str,
        payload: ApprovalDecisionRequest,
    ) -> TicketDetail:
        if not _is_staff(admin_user):
            raise ForbiddenError("Admin or agent privileges required.")

        current = self.get_ticket_for_user(admin_user, ticket_id)
        rejection_reason = (payload.reason or "AI draft rejected by administrator").strip()
        exec_result = "AI draft rejected; nothing sent to customer and no external execution triggered."

        updates: dict[str, object] = {
            "approval_status": ApprovalStatus.REJECTED.value,
            "status": TicketStatus.IN_PROGRESS.value,
            "execution_status": ExecutionStatus.CANCELLED.value,
            "execution_result": exec_result,
            "messaging_status": MessagingDeliveryStatus.NOT_APPLICABLE.value,
            "assigned_to": current.assigned_to or admin_user.id,
        }
        self.repo.update_ticket(current.id, updates)

        self.repo.add_approval_audit(
            ticket_id=current.id,
            admin_user_id=admin_user.id,
            admin_email=admin_user.email,
            admin_name=admin_user.full_name,
            original_ai_response=current.suggested_response,
            edited_response=None,
            final_response=None,
            decision=ApprovalDecisionType.REJECTED,
            decision_reason=rejection_reason,
            execution_status=ExecutionStatus.CANCELLED,
            execution_result=exec_result,
            messaging_status=MessagingDeliveryStatus.NOT_APPLICABLE,
        )

        self.repo.add_history(
            ticket_id=current.id,
            actor_id=admin_user.id,
            actor_name=admin_user.full_name,
            actor_role=admin_user.role.value,
            event_type="REJECTED",
            previous_value=current.approval_status.value,
            new_value=ApprovalStatus.REJECTED.value,
            details={"reason": rejection_reason},
        )
        return self.get_ticket_for_user(admin_user, current.id)

    async def execute_ticket_automation(
        self,
        admin_user: UserProfile,
        ticket_id: str,
        payload: ExecuteTicketRequest,
    ) -> TicketDetail:
        if not _is_staff(admin_user):
            raise ForbiddenError("Admin or agent privileges required.")

        current = self.get_ticket_for_user(admin_user, ticket_id)
        if current.approval_status != ApprovalStatus.APPROVED:
            raise ValidationError(
                message="Explicit human approval is required before executing external automation.",
                code="APPROVAL_REQUIRED",
            )

        if payload.action == "order_status_lookup" and not (current.order_reference or "").strip():
            raise ValidationError(
                message="An order reference (for example ORD-88109) is required before dispatching an order status lookup.",
                code="ORDER_REFERENCE_REQUIRED",
            )

        if current.execution_status in (ExecutionStatus.QUEUED, ExecutionStatus.RUNNING):
            raise ConflictError(
                message=f"An execution job ({current.external_job_id or 'active'}) is already {current.execution_status.value}.",
                code="EXECUTION_ALREADY_ACTIVE",
            )

        if current.execution_status == ExecutionStatus.SUCCEEDED:
            raise ConflictError(
                message="Execution has already succeeded for this ticket. Duplicate submission is blocked.",
                code="EXECUTION_ALREADY_SUCCEEDED",
            )

        if current.execution_status in (ExecutionStatus.FAILED, ExecutionStatus.CANCELLED) and not payload.allow_retry:
            raise ConflictError(
                message=(
                    f"Previous execution ended as {current.execution_status.value}. "
                    "Submit a deliberate retry request (allow_retry=true) to start a new attempt."
                ),
                code="RETRY_CONFIRMATION_REQUIRED",
            )

        allowed_statuses = (
            [ExecutionStatus.APPROVED, ExecutionStatus.FAILED, ExecutionStatus.CANCELLED]
            if payload.allow_retry
            else [ExecutionStatus.APPROVED]
        )
        claimed = self.repo.claim_ticket_execution(
            ticket_id=current.id,
            allowed_statuses=allowed_statuses,
            claim_status=ExecutionStatus.QUEUED,
            claim_message="Dispatching approved execution request...",
        )
        if claimed is None:
            raise ConflictError(
                message="Execution slot could not be claimed because another job is active or already completed.",
                code="EXECUTION_ALREADY_ACTIVE",
            )

        existing_jobs = self.repo.list_execution_jobs(current.id)
        next_attempt = max((j.attempt_number for j in existing_jobs), default=0) + 1

        dispatch = await self.execution_provider.dispatch(
            ticket_id=current.id,
            ticket_number=current.ticket_number,
            category=current.category.value,
            action=payload.action,
            approved_response=current.approved_response,
            order_reference=current.order_reference,
            release_key=payload.release_key,
            approved_by_email=admin_user.email,
        )

        updates: dict[str, object] = {
            "execution_status": dispatch.status.value,
            "execution_provider": dispatch.provider,
            "execution_result": dispatch.result_message,
        }
        if dispatch.external_job_id:
            updates["external_job_id"] = dispatch.external_job_id

        self.repo.update_ticket(current.id, updates)

        self.repo.add_execution_job(
            ticket_id=current.id,
            attempt_number=next_attempt,
            provider=dispatch.provider,
            external_job_id=dispatch.external_job_id,
            external_job_key=dispatch.external_job_key,
            release_key=dispatch.release_key or payload.release_key,
            process_name=dispatch.process_name,
            action=payload.action,
            admin_user_id=admin_user.id,
            admin_email=admin_user.email,
            admin_name=admin_user.full_name,
            status=dispatch.status,
            started_at=dispatch.started_at,
            completed_at=dispatch.completed_at,
            output_arguments=dispatch.output_arguments,
            error_details=dispatch.error_details,
        )

        self.repo.add_history(
            ticket_id=current.id,
            actor_id=admin_user.id,
            actor_name=admin_user.full_name,
            actor_role=admin_user.role.value,
            event_type="EXECUTION_DISPATCHED" if dispatch.status != ExecutionStatus.FAILED else "EXECUTION_FAILED",
            previous_value=current.execution_status.value,
            new_value=dispatch.status.value,
            details={
                "attempt_number": next_attempt,
                "provider": dispatch.provider,
                "result": dispatch.result_message,
                "external_job_id": dispatch.external_job_id,
                "release_key": dispatch.release_key or payload.release_key,
            },
        )
        return self.get_ticket_for_user(admin_user, current.id)

    async def sync_uipath_job_status(
        self,
        admin_user: UserProfile,
        ticket_id: str,
        uipath_provider: UiPathOrchestratorProvider,
    ) -> TicketDetail:
        if not _is_staff(admin_user):
            raise ForbiddenError("Admin or agent privileges required.")

        current = self.get_ticket_for_user(admin_user, ticket_id)
        if not current.external_job_id:
            raise ValidationError(
                message="This ticket does not have an associated UiPath external_job_id.",
                code="NO_EXTERNAL_JOB",
            )

        job_status = await uipath_provider.get_job_status(current.external_job_id)
        result_msg = (
            f"UiPath job {job_status.job_id} state: {job_status.uipath_state}"
            + (f" ({job_status.info})" if job_status.info else "")
        )
        if job_status.output_parse_error:
            result_msg = f"{result_msg} — {job_status.output_parse_error}"
        # Never automatically resolve ticket.status even when execution_status == SUCCEEDED
        self.repo.update_ticket(
            current.id,
            {
                "execution_status": job_status.execution_status.value,
                "execution_provider": "uipath",
                "execution_result": result_msg,
            },
        )

        existing_jobs = self.repo.list_execution_jobs(current.id)
        latest_job = existing_jobs[0] if existing_jobs else None
        attempt_num = latest_job.attempt_number if latest_job else 1
        normalized_outputs = job_status.output_arguments or None
        error_details: str | None = None
        if job_status.execution_status == ExecutionStatus.FAILED:
            error_details = (
                job_status.info
                or f"UiPath job {job_status.job_id} ended in state '{job_status.uipath_state}'."
            )
        elif job_status.output_parse_error:
            error_details = job_status.output_parse_error
        elif job_status.execution_status == ExecutionStatus.CANCELLED and job_status.info:
            error_details = job_status.info

        should_record_snapshot = (
            latest_job is None
            or latest_job.status != job_status.execution_status
            or (normalized_outputs is not None and latest_job.output_arguments != normalized_outputs)
            or (error_details is not None and latest_job.error_details != error_details)
        )
        if should_record_snapshot:
            self.repo.add_execution_job(
                ticket_id=current.id,
                attempt_number=attempt_num,
                provider="uipath",
                external_job_id=job_status.job_id,
                external_job_key=job_status.key or (latest_job.external_job_key if latest_job else None),
                release_key=job_status.release_key or (latest_job.release_key if latest_job else None),
                process_name=job_status.release_name or (latest_job.process_name if latest_job else None),
                action=latest_job.action if latest_job else "sync_status",
                admin_user_id=admin_user.id,
                admin_email=admin_user.email,
                admin_name=admin_user.full_name,
                status=job_status.execution_status,
                started_at=job_status.start_time or (latest_job.started_at if latest_job else None),
                completed_at=job_status.end_time,
                output_arguments=normalized_outputs,
                error_details=error_details,
            )

        self.repo.add_history(
            ticket_id=current.id,
            actor_id=admin_user.id,
            actor_name=admin_user.full_name,
            actor_role=admin_user.role.value,
            event_type="EXECUTION_STATUS_SYNCED",
            previous_value=current.execution_status.value,
            new_value=job_status.execution_status.value,
            details={
                "job_id": job_status.job_id,
                "uipath_state": job_status.uipath_state,
                "has_output_arguments": bool(job_status.output_arguments),
            },
        )
        return self.get_ticket_for_user(admin_user, current.id)

    async def cancel_ticket_execution(
        self,
        admin_user: UserProfile,
        ticket_id: str,
        uipath_provider: UiPathOrchestratorProvider | None = None,
        reason: str | None = None,
    ) -> TicketDetail:
        if not _is_staff(admin_user):
            raise ForbiddenError("Admin or agent privileges required.")

        current = self.get_ticket_for_user(admin_user, ticket_id)
        existing_jobs = self.repo.list_execution_jobs(current.id)
        latest_job = existing_jobs[0] if existing_jobs else None
        attempt_num = latest_job.attempt_number if latest_job else 1

        if (
            current.external_job_id
            and current.execution_status in (ExecutionStatus.QUEUED, ExecutionStatus.RUNNING)
            and uipath_provider is not None
            and (current.execution_provider == "uipath" or uipath_provider.is_configured)
        ):
            job_status = await uipath_provider.stop_job(current.external_job_id, strategy="Cancel")
            msg = (
                f"StopJob sent for UiPath job {job_status.job_id}; state is '{job_status.uipath_state}'."
            )
            self.repo.update_ticket(
                current.id,
                {
                    "execution_status": job_status.execution_status.value,
                    "execution_provider": "uipath",
                    "execution_result": msg,
                },
            )
            self.repo.add_execution_job(
                ticket_id=current.id,
                attempt_number=attempt_num,
                provider="uipath",
                external_job_id=job_status.job_id,
                external_job_key=job_status.key or (latest_job.external_job_key if latest_job else None),
                release_key=job_status.release_key or (latest_job.release_key if latest_job else None),
                process_name=job_status.release_name or (latest_job.process_name if latest_job else None),
                action=latest_job.action if latest_job else "stop_job",
                admin_user_id=admin_user.id,
                admin_email=admin_user.email,
                admin_name=admin_user.full_name,
                status=job_status.execution_status,
                started_at=job_status.start_time or (latest_job.started_at if latest_job else None),
                completed_at=job_status.end_time,
                output_arguments=job_status.output_arguments or None,
                error_details=reason,
            )
            self.repo.add_history(
                ticket_id=current.id,
                actor_id=admin_user.id,
                actor_name=admin_user.full_name,
                actor_role=admin_user.role.value,
                event_type="EXECUTION_CANCELLED" if job_status.execution_status == ExecutionStatus.CANCELLED else "EXECUTION_STOP_REQUESTED",
                previous_value=current.execution_status.value,
                new_value=job_status.execution_status.value,
                details={"job_id": job_status.job_id, "uipath_state": job_status.uipath_state},
            )
            return self.get_ticket_for_user(admin_user, current.id)

        msg = (reason or "Execution cancelled by administrator.").strip()
        self.repo.update_ticket(
            current.id,
            {
                "execution_status": ExecutionStatus.CANCELLED.value,
                "execution_result": msg,
            },
        )
        if latest_job is not None:
            self.repo.add_execution_job(
                ticket_id=current.id,
                attempt_number=attempt_num,
                provider=latest_job.provider,
                external_job_id=latest_job.external_job_id,
                external_job_key=latest_job.external_job_key,
                release_key=latest_job.release_key,
                process_name=latest_job.process_name,
                action=latest_job.action,
                admin_user_id=admin_user.id,
                admin_email=admin_user.email,
                admin_name=admin_user.full_name,
                status=ExecutionStatus.CANCELLED,
                started_at=latest_job.started_at,
                completed_at=datetime.now(timezone.utc),
                error_details=msg,
            )
        self.repo.add_history(
            ticket_id=current.id,
            actor_id=admin_user.id,
            actor_name=admin_user.full_name,
            actor_role=admin_user.role.value,
            event_type="EXECUTION_CANCELLED",
            previous_value=current.execution_status.value,
            new_value=ExecutionStatus.CANCELLED.value,
            details={"reason": msg},
        )
        return self.get_ticket_for_user(admin_user, current.id)

    def list_ticket_execution_jobs(self, admin_user: UserProfile, ticket_id: str) -> list[ExecutionJobOut]:
        if not _is_staff(admin_user):
            raise ForbiddenError("Admin or agent privileges required.")
        ticket = self.get_ticket_for_user(admin_user, ticket_id)
        return self.repo.list_execution_jobs(ticket.id)

    def list_ticket_audits(self, admin_user: UserProfile, ticket_id: str) -> list[ApprovalAuditOut]:
        if not _is_staff(admin_user):
            raise ForbiddenError("Admin or agent privileges required.")
        ticket = self.get_ticket_for_user(admin_user, ticket_id)
        return self.repo.list_approval_audits(ticket.id)

    def get_admin_metrics(self, admin_user: UserProfile) -> AdminMetricsResponse:
        if not _is_staff(admin_user):
            raise ForbiddenError("Admin or agent privileges required.")
        metrics = self.repo.get_admin_metrics()
        activity = self.repo.get_recent_activity(limit=15)
        return AdminMetricsResponse(**metrics, recent_activity=activity)
