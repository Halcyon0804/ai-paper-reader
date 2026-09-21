from abc import ABC, abstractmethod
from collections.abc import Sequence

from app.providers.types import ProviderHealth


class EmbeddingProvider(ABC):
    provider_name: str
    model: str

    @abstractmethod
    async def embed_text(self, text: str) -> list[float]:
        """Create one embedding vector."""

    @abstractmethod
    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Create one embedding vector for every input text."""

    @abstractmethod
    async def health_check(self) -> ProviderHealth:
        """Check service access and configured model availability."""

