import re

from app.core.config import Settings
from app.models.schemas import AIAnalysisResult, TicketCategory, TicketPriority
from app.services.ai.base import AIProvider
from app.services.ai.heuristic_provider import HeuristicAIProvider
from app.services.ai.openai_compatible_provider import OpenAICompatibleAIProvider


class AISupportEngine:
    """
    Orchestrates provider selection, enforces deterministic enterprise policy guardrails,
    and strips/blocks unsupported external action claims from any AI provider response.
    """

    _GUARDRAIL_RULES: list[tuple[re.Pattern[str], str]] = [
        (
            re.compile(r"\b(refund|money back|reimburse|credit back|partial refund)\b", re.IGNORECASE),
            "Refund request requires human approval",
        ),
        (
            re.compile(
                r"\b(financial adjustment|invoice adjustment|fee waiver|billing credit|compensation|discount override)\b",
                re.IGNORECASE,
            ),
            "Financial adjustment requires human approval",
        ),
        (
            re.compile(
                r"\b(chargeback|billing dispute|dispute|double charge|double charged|billed twice|overcharged|unauthorized charge)\b",
                re.IGNORECASE,
            ),
            "Billing dispute requires human approval",
        ),
        (
            re.compile(
                r"\b(breach|hacked|compromised|unauthorized access|account takeover|phishing|suspicious login|security incident|api key leak|vulnerability)\b",
                re.IGNORECASE,
            ),
            "Account security incident requires human approval",
        ),
        (
            re.compile(
                r"\b(legal|lawyer|attorney|lawsuit|subpoena|gdpr|ccpa|hipaa|soc2|compliance|regulatory|data deletion)\b",
                re.IGNORECASE,
            ),
            "Legal or compliance request requires human approval",
        ),
        (
            re.compile(
                r"\b(ssn|social security|passport|credit card|cvv|bank account|routing number|pii|tax id|sensitive)\b",
                re.IGNORECASE,
            ),
            "Request involves sensitive customer information",
        ),
    ]

    _SECURITY_HIGH_PRIORITY_REGEX = re.compile(
        r"\b(breach|hacked|compromised|unauthorized access|account takeover|security incident|api key leak|chargeback|lawsuit|subpoena)\b",
        re.IGNORECASE,
    )

    _UNSUPPORTED_CLAIM_PATTERNS: list[tuple[re.Pattern[str], str]] = [
        (re.compile(r"\bpayment\s+(has\s+been|was|is)\s+verified\b", re.IGNORECASE), "unverified payment claim"),
        (re.compile(r"\b(we\s+have|we've)\s+verified\b", re.IGNORECASE), "unverified action claim"),
        (
            re.compile(
                r"\b(refund|reimbursement)\s+(has\s+been|was|is)\s+(processed|issued|initiated|completed|approved|sent)\b",
                re.IGNORECASE,
            ),
            "unconfirmed refund execution claim",
        ),
        (re.compile(r"\b(auto-?refund|refund\s+issued)\b", re.IGNORECASE), "unconfirmed refund claim"),
        (
            re.compile(r"\b(order|package|shipment)\s+(has\s+been|was)\s+(shipped|dispatched|delivered)\b", re.IGNORECASE),
            "unconfirmed shipment claim",
        ),
        (
            re.compile(r"\b(technical\s+issue|issue|incident|bug)\s+(has\s+been|was|is)\s+(resolved|fixed)\b", re.IGNORECASE),
            "unconfirmed resolution claim",
        ),
        (
            re.compile(
                r"\b(external\s+team|engineering\s+team|finance\s+team|billing\s+team|specialist)\s+(has\s+been|was)\s+(notified|alerted|routed)\b",
                re.IGNORECASE,
            ),
            "unconfirmed external notification claim",
        ),
        (
            re.compile(r"\brouted\s+(it|a\s+[^.]+)\s+to\s+our\s+(finance|billing|engineering)\s+team\b", re.IGNORECASE),
            "unconfirmed external routing claim",
        ),
    ]

    def __init__(self, settings: Settings, provider: AIProvider | None = None) -> None:
        self.settings = settings
        self.provider = provider or self._build_provider(settings)

    def _build_provider(self, settings: Settings) -> AIProvider:
        if settings.ai_provider == "openai_compatible":
            return OpenAICompatibleAIProvider(settings)
        return HeuristicAIProvider()

    async def analyze(
        self,
        subject: str,
        description: str,
        order_reference: str | None = None,
    ) -> AIAnalysisResult:
        result = await self.provider.analyze_request(
            subject=subject,
            description=description,
            order_reference=order_reference,
        )
        result = self._apply_policy_guardrails(result, subject, description)
        return self._sanitize_unsupported_claims(result, subject, description, order_reference)

    def _apply_policy_guardrails(
        self,
        result: AIAnalysisResult,
        subject: str,
        description: str,
    ) -> AIAnalysisResult:
        combined = f"{subject} {description}"
        reasons: list[str] = []
        if result.approval_reason:
            reasons.append(result.approval_reason)

        if result.category == TicketCategory.REFUND_REQUEST:
            reasons.append("Policy guardrail: refund requests require human approval")
        elif result.category == TicketCategory.ORDER_STATUS:
            reasons.append("Policy guardrail: order status lookup requires human approval")

        for pattern, reason in self._GUARDRAIL_RULES:
            if pattern.search(combined):
                reasons.append(f"Policy guardrail: {reason}")

        updates: dict[str, object] = {}
        if reasons:
            updates["requires_human_approval"] = True
            updates["approval_reason"] = "; ".join(dict.fromkeys(reasons))

        if self._SECURITY_HIGH_PRIORITY_REGEX.search(combined) and result.priority != TicketPriority.HIGH:
            updates["priority"] = TicketPriority.HIGH
            updates["reasoning"] = (
                f"{result.reasoning} Priority escalated to HIGH by security/compliance policy."
            )

        return result.model_copy(update=updates) if updates else result

    def _sanitize_unsupported_claims(
        self,
        result: AIAnalysisResult,
        subject: str,
        description: str,
        order_reference: str | None,
    ) -> AIAnalysisResult:
        """Replace any draft response containing unconfirmed external action claims."""
        violations = [
            label
            for pattern, label in self._UNSUPPORTED_CLAIM_PATTERNS
            if pattern.search(result.suggested_response)
        ]
        if not violations:
            return result

        order_clause = f" regarding order {order_reference}" if order_reference else ""
        safe_response = (
            f"Thank you for contacting AgentFlow Support{order_clause}. Your request has been "
            "submitted for review by our support team. We will update you once the relevant "
            "details have been verified."
        )
        if result.category == TicketCategory.REFUND_REQUEST:
            amount_match = re.search(r"\$\s?[0-9][0-9,]*(?:\.\d{2})?", f"{subject} {description}")
            if amount_match:
                amount_str = amount_match.group(0).replace(" ", "")
                safe_response = (
                    f"Thank you for contacting AgentFlow Support{order_clause}. We understand that you "
                    f"have reported an issue involving {amount_str}. Your request has been submitted for "
                    "review by our support team. We will update you once the billing information has been verified."
                )

        return result.model_copy(
            update={
                "suggested_response": safe_response,
                "reasoning": (
                    f"{result.reasoning} Safety filter replaced unsupported external-action claim "
                    f"({', '.join(violations)})."
                ),
            }
        )
