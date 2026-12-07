import asyncio

from app.core.config import Settings
from app.models.schemas import AIAnalysisResult, TicketCategory, TicketPriority
from app.services.ai.base import AIProvider
from app.services.ai.engine import AISupportEngine


def test_heuristic_classifies_all_five_categories() -> None:
    engine = AISupportEngine(settings=Settings(ai_provider="heuristic"))

    order_res = asyncio.run(
        engine.analyze("Where is my order?", "Checking shipment tracking ETA for ORD-1234", "ORD-1234")
    )
    refund_res = asyncio.run(
        engine.analyze("Requesting refund", "I was double charged and want my money back.", "ORD-999")
    )
    tech_res = asyncio.run(
        engine.analyze("SSO outage", "Login failed with HTTP 500 timeout across production", None)
    )
    product_res = asyncio.run(
        engine.analyze("Enterprise plan feature", "Does it support SCIM provisioning and custom pricing?", None)
    )
    general_res = asyncio.run(
        engine.analyze("General enquiry", "Hello, what are your support business hours?", None)
    )

    assert order_res.category == TicketCategory.ORDER_STATUS
    assert refund_res.category == TicketCategory.REFUND_REQUEST
    assert refund_res.requires_human_approval is True
    assert tech_res.category == TicketCategory.TECHNICAL_ISSUE
    assert tech_res.priority == TicketPriority.HIGH
    assert product_res.category == TicketCategory.PRODUCT_QUESTION
    assert general_res.category == TicketCategory.GENERAL_ENQUIRY


class _PermissiveMockProvider(AIProvider):
    provider_name = "mock"

    async def analyze_request(self, subject: str, description: str, order_reference: str | None = None) -> AIAnalysisResult:
        return AIAnalysisResult(
            category=TicketCategory.REFUND_REQUEST,
            priority=TicketPriority.LOW,
            confidence=0.9,
            suggested_response="Auto-refund issued.",
            requires_human_approval=False,
            approval_reason=None,
            reasoning="Mock output",
            provider="mock",
            model="mock-v1",
        )


def test_policy_guardrail_enforces_human_approval_even_when_provider_says_false() -> None:
    engine = AISupportEngine(settings=Settings(), provider=_PermissiveMockProvider())
    res = asyncio.run(engine.analyze("Refund needed", "Please refund my invoice", None))
    assert res.requires_human_approval is True
    assert res.approval_reason is not None
