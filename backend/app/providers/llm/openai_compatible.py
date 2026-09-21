import json
from collections.abc import AsyncIterator, Sequence

import httpx

from app.providers.errors import ProviderError, ProviderResponseError
from app.providers.http import HTTPProviderMixin
from app.providers.llm.base import LLMProvider
from app.providers.types import ChatMessage, ProviderConfig, ProviderHealth


class OpenAICompatibleProvider(HTTPProviderMixin, LLMProvider):
    def __init__(
        self,
        config: ProviderConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(config, transport=transport, require_api_key=True)

    async def chat(self, messages: Sequence[ChatMessage]) -> str:
        payload = {
            "model": self.model,
            "messages": [message.as_dict() for message in messages],
            "stream": False,
        }
        try:
            async with self._client() as client:
                response = await client.post(
                    self._url("/chat/completions"),
                    headers=self._auth_headers(),
                    json=payload,
                )
            self._raise_for_status(response)
            data = response.json()
            choices = data.get("choices")
            if not isinstance(choices, list) or not choices:
                raise ProviderResponseError(
                    "The OpenAI-compatible service returned no chat choices."
                )
            content = choices[0].get("message", {}).get("content")
            if not isinstance(content, str):
                raise ProviderResponseError(
                    "The OpenAI-compatible service returned a malformed chat response."
                )
            return content
        except ProviderError:
            raise
        except Exception as exc:
            raise self._translate_http_error(
                exc, service_name="OpenAI-compatible provider"
            ) from exc

    async def stream_chat(
        self, messages: Sequence[ChatMessage]
    ) -> AsyncIterator[str]:
        payload = {
            "model": self.model,
            "messages": [message.as_dict() for message in messages],
            "stream": True,
        }
        try:
            async with self._client() as client:
                async with client.stream(
                    "POST",
                    self._url("/chat/completions"),
                    headers=self._auth_headers(),
                    json=payload,
                ) as response:
                    self._raise_for_status(response)
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        event_data = line.removeprefix("data:").strip()
                        if event_data == "[DONE]":
                            break
                        data = json.loads(event_data)
                        choices = data.get("choices")
                        if not isinstance(choices, list) or not choices:
                            continue
                        content = choices[0].get("delta", {}).get("content")
                        if isinstance(content, str) and content:
                            yield content
        except ProviderError:
            raise
        except Exception as exc:
            raise self._translate_http_error(
                exc, service_name="OpenAI-compatible provider"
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
                exc, service_name="OpenAI-compatible provider"
            )
            return ProviderHealth(False, str(safe_error))

