from abc import ABC, abstractmethod

from app.models.schemas import AIAnalysisResult


class AIProvider(ABC):
    """Abstract provider contract so any LLM or rule engine can be swapped in."""

    provider_name: str = "base"

    @abstractmethod
    async def analyze_request(
        self,
        subject: str,
        description: str,
        order_reference: str | None = None,
    ) -> AIAnalysisResult:
        """Classify a support request, assign priority, draft a response, and check approval flags."""
