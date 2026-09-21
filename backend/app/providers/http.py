from collections.abc import Mapping

import httpx

from app.providers.errors import (
    ModelUnavailableError,
    ProviderAuthenticationError,
    ProviderConfigurationError,
    ProviderError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.providers.types import ProviderConfig


class HTTPProviderMixin:
    def __init__(
        self,
        config: ProviderConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        require_api_key: bool = False,
        trust_env: bool = True,
    ) -> None:
        self.config = config
        self._transport = transport
        self._trust_env = trust_env
        self._validate_config(require_api_key=require_api_key)

    @property
    def provider_name(self) -> str:
        return self.config.provider

    @property
    def model(self) -> str:
        return self.config.model

    def _validate_config(self, *, require_api_key: bool) -> None:
        if not self.config.model.strip():
            raise ProviderConfigurationError("A model name is required.")
        if not self.config.base_url.strip():
            raise ProviderConfigurationError("A provider base URL is required.")

        try:
            url = httpx.URL(self.config.base_url)
        except httpx.InvalidURL as exc:
            raise ProviderConfigurationError("The provider base URL is invalid.") from exc

        if url.scheme not in {"http", "https"} or not url.host:
            raise ProviderConfigurationError("The provider base URL must be an HTTP(S) URL.")
        if self.config.timeout_seconds <= 0:
            raise ProviderConfigurationError("Provider timeout must be greater than zero.")
        if require_api_key and not self.config.api_key.strip():
            raise ProviderConfigurationError("An API key is required for this provider.")

    def _url(self, path: str) -> str:
        return f"{self.config.base_url.rstrip('/')}/{path.lstrip('/')}"

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(self.config.timeout_seconds),
            transport=self._transport,
            trust_env=self._trust_env,
        )

    def _auth_headers(self) -> Mapping[str, str]:
        if not self.config.api_key:
            return {"Content-Type": "application/json"}
        return {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }

    def _raise_for_status(self, response: httpx.Response) -> None:
        if response.is_success:
            return
        if response.status_code in {401, 403}:
            raise ProviderAuthenticationError()
        if response.status_code == 404:
            raise ModelUnavailableError(
                f"Model '{self.model}' or its provider endpoint is unavailable."
            )
        if response.status_code == 429:
            raise ProviderUnavailableError("The model provider rate limit was reached.")
        if response.status_code >= 500:
            raise ProviderUnavailableError()
        raise ProviderResponseError(
            f"The model provider rejected the request (HTTP {response.status_code})."
        )

    def _translate_http_error(self, exc: Exception, *, service_name: str) -> ProviderError:
        if isinstance(exc, ProviderError):
            return exc
        if isinstance(exc, httpx.TimeoutException):
            return ProviderTimeoutError(f"{service_name} request timed out.")
        if isinstance(exc, httpx.RequestError):
            return ProviderUnavailableError(f"{service_name} service is unavailable.")
        return ProviderResponseError(f"{service_name} returned an invalid response.")
