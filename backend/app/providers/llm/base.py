from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Sequence

from app.providers.types import ChatMessage, ProviderHealth


class LLMProvider(ABC):
    provider_name: str
    model: str

    @abstractmethod
    async def chat(self, messages: Sequence[ChatMessage]) -> str:
        """Generate one complete assistant response."""

    @abstractmethod
    def stream_chat(self, messages: Sequence[ChatMessage]) -> AsyncIterator[str]:
        """Yield assistant response chunks as they arrive."""

    @abstractmethod
    async def health_check(self) -> ProviderHealth:
        """Check service access and configured model availability."""

