from collections.abc import Sequence

import httpx

from app.providers.embedding.base import EmbeddingProvider
from app.providers.errors import ProviderError, ProviderResponseError
from app.providers.http import HTTPProviderMixin
from app.providers.types import ProviderConfig, ProviderHealth


class OpenAICompatibleEmbeddingProvider(HTTPProviderMixin, EmbeddingProvider):
    def __init__(
        self,
        config: ProviderConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(config, transport=transport, require_api_key=True)

    async def embed_text(self, text: str) -> list[float]:
        vectors = await self.embed_documents([text])
        return vectors[0]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        payload = {"model": self.model, "input": list(texts)}
        try:
            async with self._client() as client:
                response = await client.post(
                    self._url("/embeddings"),
                    headers=self._auth_headers(),
                    json=payload,
                )
            self._raise_for_status(response)
            data = response.json().get("data")
            if not isinstance(data, list):
                raise ProviderResponseError(
                    "The OpenAI-compatible service returned malformed embeddings."
                )
            ordered = sorted(data, key=lambda item: item.get("index", -1))
            embeddings = [item.get("embedding") for item in ordered]
            if not self._valid_embeddings(embeddings, expected_count=len(texts)):
                raise ProviderResponseError(
                    "The OpenAI-compatible service returned malformed embeddings."
                )
            return embeddings
        except ProviderError:
            raise
        except Exception as exc:
            raise self._translate_http_error(
                exc, service_name="OpenAI-compatible embedding provider"
            ) from exc

    async def health_check(self) -> ProviderHealth:
        try:
            async with self._client() as client:
                response = await client.get(
                    self._url("/models"), headers=self._auth_headers()
                )
            self._raise_for_status(response)
            data = response.json().get("data")
            if not isinstance(data, list):
                raise ProviderResponseError(
                    "The OpenAI-compatible service returned a malformed model list."
                )
            models = {
                item.get("id") for item in data if isinstance(item, dict) and item.get("id")
            }
            if self.model not in models:
                return ProviderHealth(
                    False,
                    f"The service is available, but model '{self.model}' was not listed.",
                )
            return ProviderHealth(True, "Provider service and model are available.")
        except ProviderError as exc:
            return ProviderHealth(False, str(exc))
        except Exception as exc:
            safe_error = self._translate_http_error(
                exc, service_name="OpenAI-compatible embedding provider"
            )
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

