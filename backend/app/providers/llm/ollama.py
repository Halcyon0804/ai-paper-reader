import json
from collections.abc import AsyncIterator, Sequence

import httpx

from app.providers.errors import (
    ModelUnavailableError,
    ProviderError,
    ProviderResponseError,
    ProviderUnavailableError,
)
from app.providers.http import HTTPProviderMixin
from app.providers.llm.base import LLMProvider
from app.providers.types import ChatMessage, ProviderConfig, ProviderHealth


class OllamaProvider(HTTPProviderMixin, LLMProvider):
    def __init__(
        self,
        config: ProviderConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(config, transport=transport, trust_env=False)

    async def chat(self, messages: Sequence[ChatMessage]) -> str:
        payload = {
            "model": self.model,
            "messages": [message.as_dict() for message in messages],
            "stream": False,
        }
        if self.config.think is not None:
            payload["think"] = self.config.think
        try:
            async with self._client() as client:
                response = await client.post(self._url("/api/chat"), json=payload)
            self._raise_for_status(response)
            data = response.json()
            content = data.get("message", {}).get("content")
            if not isinstance(content, str):
                raise ProviderResponseError("Ollama returned a malformed chat response.")
            return content
        except ProviderUnavailableError as exc:
            raise ProviderUnavailableError("Ollama service is unavailable.") from exc
        except ProviderError:
            raise
        except Exception as exc:
            raise self._translate_http_error(exc, service_name="Ollama") from exc

    async def stream_chat(
        self, messages: Sequence[ChatMessage]
    ) -> AsyncIterator[str]:
        payload = {
            "model": self.model,
            "messages": [message.as_dict() for message in messages],
            "stream": True,
        }
        if self.config.think is not None:
            payload["think"] = self.config.think
        try:
            async with self._client() as client:
                async with client.stream(
                    "POST", self._url("/api/chat"), json=payload
                ) as response:
                    self._raise_for_status(response)
                    async for line in response.aiter_lines():
                        if not line.strip():
                            continue
                        data = json.loads(line)
                        if data.get("error"):
                            raise ModelUnavailableError(
                                f"Ollama could not load model '{self.model}'."
                            )
                        content = data.get("message", {}).get("content")
                        if isinstance(content, str) and content:
                            yield content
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
            data = response.json()
            models = data.get("models")
            if not isinstance(models, list):
                raise ProviderResponseError("Ollama returned a malformed model list.")
            installed = {
                item.get("name") or item.get("model")
                for item in models
                if isinstance(item, dict)
            }
            if self.model not in installed:
                return ProviderHealth(
                    available=False,
                    detail=f"Ollama is running, but model '{self.model}' is not installed.",
                )
            return ProviderHealth(True, "Ollama service and model are available.")
        except ProviderUnavailableError:
            return ProviderHealth(False, "Ollama service is unavailable.")
        except ProviderError as exc:
            return ProviderHealth(False, str(exc))
        except Exception as exc:
            safe_error = self._translate_http_error(exc, service_name="Ollama")
            return ProviderHealth(False, str(safe_error))
