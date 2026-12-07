import json

import httpx

from app.core.config import Settings
from app.core.exceptions import ExternalServiceError
from app.models.schemas import AIAnalysisResult, TicketCategory, TicketPriority
from app.services.ai.base import AIProvider


class OpenAICompatibleAIProvider(AIProvider):
    """
    Provider-independent adapter for any OpenAI-compatible Chat Completions endpoint
    (OpenAI, Azure OpenAI proxy, OpenRouter, vLLM, Ollama, LiteLLM, etc.).
    """

    provider_name = "openai_compatible"

    def __init__(self, settings: Settings) -> None:
        self.api_key = settings.ai_api_key
        self.base_url = settings.ai_base_url.rstrip("/")
        self.model = settings.ai_model
        self.timeout = settings.ai_timeout_seconds

    async def analyze_request(
        self,
        subject: str,
        description: str,
        order_reference: str | None = None,
    ) -> AIAnalysisResult:
        if not self.api_key:
            raise ExternalServiceError(
                message="AI_API_KEY is not configured for the openai_compatible provider.",
                code="AI_NOT_CONFIGURED",
            )

        system_prompt = (
            "You are AgentFlow AI, an enterprise customer support triage engine. "
            "CRITICAL SAFETY RULES: Never claim that a payment has been verified, a refund has been processed or initiated, "
            "an order has been shipped, a technical issue has been resolved, or an external team has been notified unless "
            "explicitly confirmed by a connected system. Frame draft responses as submitted for review only. "
            "Respond strictly with valid JSON matching keys: "
            "category (ORDER_STATUS|REFUND_REQUEST|PRODUCT_QUESTION|TECHNICAL_ISSUE|GENERAL_ENQUIRY), "
            "priority (LOW|MEDIUM|HIGH), confidence (0.0-1.0), suggested_response (string), "
            "requires_human_approval (boolean), approval_reason (string or null), reasoning (string)."
        )
        user_prompt = (
            f"Subject: {subject}\n"
            f"Order Reference: {order_reference or 'N/A'}\n"
            f"Description: {description}"
        )

        payload = {
            "model": self.model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPError as exc:
            raise ExternalServiceError(
                message=f"External AI provider request failed: {exc}",
                code="AI_PROVIDER_ERROR",
            ) from exc

        try:
            content = data["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            return AIAnalysisResult(
                category=TicketCategory(parsed["category"]),
                priority=TicketPriority(parsed["priority"]),
                confidence=float(parsed.get("confidence", 0.8)),
                suggested_response=str(parsed["suggested_response"]),
                requires_human_approval=bool(parsed.get("requires_human_approval", False)),
                approval_reason=parsed.get("approval_reason"),
                reasoning=str(parsed.get("reasoning", "Classified by external AI provider.")),
                provider=self.provider_name,
                model=self.model,
            )
        except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise ExternalServiceError(
                message=f"Malformed response from AI provider: {exc}",
                code="AI_RESPONSE_INVALID",
            ) from exc
