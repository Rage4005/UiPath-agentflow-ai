import re

from app.models.schemas import AIAnalysisResult, TicketCategory, TicketPriority
from app.services.ai.base import AIProvider


class HeuristicAIProvider(AIProvider):
    """
    Deterministic baseline AI support provider.
    Enables classification, prioritization, policy-safe response drafting, and
    human-approval flagging without requiring an external LLM API key.
    """

    provider_name = "heuristic"
    model_name = "agentflow-rules-v2"

    _CATEGORY_KEYWORDS: dict[TicketCategory, list[tuple[str, float]]] = {
        TicketCategory.REFUND_REQUEST: [
            ("refund", 3.0),
            ("money back", 3.0),
            ("chargeback", 3.5),
            ("reimburse", 2.5),
            ("return", 1.8),
            ("cancel subscription", 2.4),
            ("overcharged", 2.8),
            ("double charged", 3.2),
            ("double charge", 3.2),
            ("billed twice", 3.2),
            ("billing dispute", 3.0),
            ("credit back", 2.5),
            ("fee waiver", 2.4),
            ("financial adjustment", 2.8),
            ("invoice adjustment", 2.6),
        ],
        TicketCategory.ORDER_STATUS: [
            ("order status", 3.2),
            ("where is my order", 3.5),
            ("tracking", 2.6),
            ("shipment", 2.5),
            ("delivery", 2.2),
            ("shipped", 2.2),
            ("dispatch", 2.0),
            ("eta", 1.8),
            ("delayed package", 2.6),
            ("ord-", 2.2),
        ],
        TicketCategory.TECHNICAL_ISSUE: [
            ("error", 2.2),
            ("bug", 2.5),
            ("crash", 2.8),
            ("500", 2.4),
            ("404", 2.0),
            ("api", 2.0),
            ("sso", 2.4),
            ("login failed", 2.6),
            ("cannot login", 2.6),
            ("outage", 3.5),
            ("down", 2.0),
            ("broken", 2.2),
            ("timeout", 2.4),
            ("webhook", 2.2),
            ("integration", 1.8),
            ("security incident", 3.2),
            ("unauthorized access", 3.2),
            ("breach", 3.2),
            ("hacked", 3.2),
        ],
        TicketCategory.PRODUCT_QUESTION: [
            ("how do i", 2.2),
            ("does it support", 2.4),
            ("feature", 1.8),
            ("pricing", 2.2),
            ("plan", 1.8),
            ("enterprise", 1.8),
            ("specification", 2.0),
            ("compatibility", 2.2),
            ("documentation", 1.8),
            ("upgrade", 1.8),
        ],
        TicketCategory.GENERAL_ENQUIRY: [
            ("hello", 1.0),
            ("contact", 1.4),
            ("question", 1.2),
            ("enquiry", 2.0),
            ("inquiry", 2.0),
            ("partnership", 2.0),
            ("feedback", 1.8),
            ("hours", 1.5),
        ],
    }

    _HIGH_PRIORITY_TERMS = (
        "urgent",
        "immediately",
        "asap",
        "outage",
        "production down",
        "security",
        "breach",
        "hacked",
        "compromised",
        "unauthorized",
        "account takeover",
        "fraud",
        "chargeback",
        "legal",
        "lawsuit",
        "subpoena",
        "double charged",
        "double charge",
        "billed twice",
        "locked out",
        "critical",
        "blocker",
    )

    _MEDIUM_PRIORITY_TERMS = (
        "refund",
        "delayed",
        "error",
        "broken",
        "cannot",
        "unable",
        "failed",
        "missing",
        "billing",
        "overcharged",
        "dispute",
        "adjustment",
    )

    _SENSITIVE_PATTERNS: list[tuple[str, str]] = [
        (r"\b(refund|money back|reimburse|credit back|partial refund)\b", "Refund request requires human authorization"),
        (r"\b(financial adjustment|invoice adjustment|fee waiver|billing credit|compensation|discount override)\b", "Financial adjustment requires human authorization"),
        (r"\b(chargeback|billing dispute|dispute|double charge|double charged|billed twice|overcharged|unauthorized charge)\b", "Billing dispute requires human authorization"),
        (r"\b(breach|hacked|compromised|unauthorized access|account takeover|phishing|suspicious login|security incident|api key leak|vulnerability)\b", "Account security incident requires human authorization"),
        (r"\b(legal|lawyer|attorney|lawsuit|subpoena|gdpr|ccpa|hipaa|soc2|compliance|regulatory|data deletion)\b", "Legal or compliance request requires human authorization"),
        (r"\b(ssn|social security|passport|credit card|cvv|bank account|routing number|pii|tax id)\b", "Request involves sensitive customer information"),
        (r"\$\s*([1-9]\d{2,}|[1-9]\d{0,2}(,\d{3})+)", "Financial amount requires billing verification"),
    ]

    async def analyze_request(
        self,
        subject: str,
        description: str,
        order_reference: str | None = None,
    ) -> AIAnalysisResult:
        combined = f"{subject} {description}".lower()

        scores: dict[TicketCategory, float] = {cat: 0.0 for cat in TicketCategory}
        for category, terms in self._CATEGORY_KEYWORDS.items():
            for term, weight in terms:
                if term in combined:
                    scores[category] += weight

        if order_reference and scores[TicketCategory.ORDER_STATUS] > 0:
            scores[TicketCategory.ORDER_STATUS] += 1.0

        best_category = max(scores, key=lambda c: scores[c])
        best_score = scores[best_category]
        if best_score == 0.0:
            best_category = TicketCategory.GENERAL_ENQUIRY
            confidence = 0.62
        else:
            total = sum(scores.values())
            confidence = min(0.97, max(0.65, 0.55 + (best_score / max(total, 1.0)) * 0.42))

        if any(term in combined for term in self._HIGH_PRIORITY_TERMS):
            priority = TicketPriority.HIGH
        elif best_category in (TicketCategory.REFUND_REQUEST, TicketCategory.TECHNICAL_ISSUE) or any(
            term in combined for term in self._MEDIUM_PRIORITY_TERMS
        ):
            priority = TicketPriority.MEDIUM
        else:
            priority = TicketPriority.LOW

        approval_reasons: list[str] = []
        if best_category == TicketCategory.REFUND_REQUEST:
            approval_reasons.append("Refund request requires human authorization")
        elif best_category == TicketCategory.ORDER_STATUS:
            approval_reasons.append("Order status lookup requires human authorization")

        for pattern, reason in self._SENSITIVE_PATTERNS:
            if re.search(pattern, combined, re.IGNORECASE):
                approval_reasons.append(reason)

        requires_approval = len(approval_reasons) > 0
        approval_reason = "; ".join(dict.fromkeys(approval_reasons)) if approval_reasons else None

        suggested_response = self._build_suggested_response(
            category=best_category,
            priority=priority,
            subject=subject,
            description=description,
            order_reference=order_reference,
            requires_approval=requires_approval,
        )

        reasoning = (
            f"Classified as {best_category.value} (score={best_score:.1f}, confidence={confidence:.2f}) "
            f"with {priority.value} priority."
        )
        if priority == TicketPriority.HIGH:
            reasoning += " Escalated due to HIGH priority."
        if approval_reason:
            reasoning += f" Flagged for human approval: {approval_reason}."

        return AIAnalysisResult(
            category=best_category,
            priority=priority,
            confidence=round(confidence, 3),
            suggested_response=suggested_response,
            requires_human_approval=requires_approval,
            approval_reason=approval_reason,
            reasoning=reasoning,
            provider=self.provider_name,
            model=self.model_name,
        )

    def _build_suggested_response(
        self,
        category: TicketCategory,
        priority: TicketPriority,
        subject: str,
        description: str,
        order_reference: str | None,
        requires_approval: bool,
    ) -> str:
        combined = f"{subject} {description}"
        amount_match = re.search(r"\$\s?[0-9][0-9,]*(?:\.\d{2})?", combined)
        amount_str = amount_match.group(0).replace(" ", "") if amount_match else None
        order_clause = f" regarding order {order_reference}" if order_reference else ""

        if category == TicketCategory.REFUND_REQUEST:
            if ("double charge" in combined.lower() or "billed twice" in combined.lower() or "double charged" in combined.lower()) and amount_str:
                return (
                    f"Thank you for contacting AgentFlow Support{order_clause}. We understand that you have "
                    f"reported a duplicate charge of {amount_str}. Your request has been submitted for review "
                    "by our support team. We will update you once the billing information has been verified."
                )
            amount_note = f" for {amount_str}" if amount_str else ""
            return (
                f"Thank you for contacting AgentFlow Support{order_clause}. We have received your refund "
                f"request{amount_note} and submitted it for review by our support team. We will update you "
                "once the billing details have been reviewed and verified."
            )

        if category == TicketCategory.ORDER_STATUS:
            return (
                f"Thank you for contacting AgentFlow Support{order_clause}. We have logged your order status "
                "enquiry for review. No shipment or carrier confirmation has been retrieved automatically yet; "
                "our support team will check the order records and provide an update."
            )

        if category == TicketCategory.TECHNICAL_ISSUE:
            priority_note = (
                " Because this has been marked HIGH priority, it is queued for escalated review."
                if priority == TicketPriority.HIGH
                else ""
            )
            return (
                f"Thank you for reporting this technical issue.{priority_note} Your report has been logged for "
                "review by our support team. Please share any additional error logs, timestamps, or request IDs "
                "in this ticket thread so we can investigate further."
            )

        if category == TicketCategory.PRODUCT_QUESTION:
            return (
                "Thank you for your product question. We have logged your enquiry and can share workspace "
                "capability, plan, and documentation details once reviewed by our support team."
            )

        if requires_approval:
            return (
                "Thank you for contacting AgentFlow Support. Your request involves sensitive account or policy "
                "considerations and has been submitted for human specialist review. We will update you once "
                "the details have been reviewed."
            )

        return (
            "Thank you for contacting AgentFlow Support. Your enquiry has been logged and will be reviewed "
            "by our support team. You can reply directly in this ticket thread with any additional context."
        )
