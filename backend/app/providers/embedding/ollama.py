from collections.abc import Sequence

import httpx

from app.providers.embedding.base import EmbeddingProvider
from app.providers.errors import (
    ProviderError,
    ProviderResponseError,
    ProviderUnavailableError,
)
from app.providers.http import HTTPProviderMixin
from app.providers.types import ProviderConfig, ProviderHealth


class OllamaEmbeddingProvider(HTTPProviderMixin, EmbeddingProvider):
    def __init__(
        self,
        config: ProviderConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(config, transport=transport, trust_env=False)

    async def embed_text(self, text: str) -> list[float]:
        vectors = await self.embed_documents([text])
        return vectors[0]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        payload = {"model": self.model, "input": list(texts)}
        try:
            async with self._client() as client:
                response = await client.post(self._url("/api/embed"), json=payload)
            self._raise_for_status(response)
            embeddings = response.json().get("embeddings")
            if not self._valid_embeddings(embeddings, expected_count=len(texts)):
                raise ProviderResponseError(
                    "Ollama returned a malformed embedding response."
                )
            return embeddings
        except ProviderUnavailableError as exc:
            raise ProviderUnavailableError("Ollama service is unavailable.") from exc
        except ProviderError:
            raise
        except Exception as exc:
            raise self._translate_http_error(exc, service_name="Ollama") from exc

    async def health_check(self) -> ProviderHealth:
        try:
            async with self._client() as client:
                response = await client.get(self._url("/api/tags"))
            self._raise_for_status(response)
            models = response.json().get("models")
            if not isinstance(models, list):
                raise ProviderResponseError("Ollama returned a malformed model list.")
            installed = {
                item.get("name") or item.get("model")
                for item in models
                if isinstance(item, dict)
            }
            if self.model not in installed:
                return ProviderHealth(
                    False,
                    f"Ollama is running, but model '{self.model}' is not installed.",
                )
            return ProviderHealth(True, "Ollama service and model are available.")
        except ProviderUnavailableError:
            return ProviderHealth(False, "Ollama service is unavailable.")
        except ProviderError as exc:
            return ProviderHealth(False, str(exc))
        except Exception as exc:
            safe_error = self._translate_http_error(exc, service_name="Ollama")
            return ProviderHealth(False, str(safe_error))

    @staticmethod
    def _valid_embeddings(value: object, *, expected_count: int) -> bool:
        return (
            isinstance(value, list)
            and len(value) == expected_count
            and all(
                isinstance(vector, list)
                and bool(vector)
                and all(isinstance(item, (int, float)) for item in vector)
                for vector in value
            )
        )
