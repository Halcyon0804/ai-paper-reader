class ProviderError(Exception):
    """A safe, user-facing provider error."""

    code = "provider_error"
    status_code = 502
    default_message = "The configured model provider returned an error."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.default_message)


class ProviderConfigurationError(ProviderError):
    code = "provider_configuration_error"
    status_code = 400
    default_message = "The model provider configuration is incomplete."


class InvalidProviderError(ProviderConfigurationError):
    code = "invalid_provider"
    default_message = "The configured provider is not supported."


class ProviderUnavailableError(ProviderError):
    code = "provider_unavailable"
    status_code = 503
    default_message = "The model provider is unavailable."


class ProviderAuthenticationError(ProviderError):
    code = "provider_authentication_error"
    status_code = 502
    default_message = "The model provider rejected its API credentials."


class ProviderTimeoutError(ProviderError):
    code = "provider_timeout"
    status_code = 504
    default_message = "The model provider request timed out."


class ModelUnavailableError(ProviderError):
    code = "model_unavailable"
    status_code = 503
    default_message = "The configured model is unavailable."


class ProviderResponseError(ProviderError):
    code = "provider_response_error"
    status_code = 502
    default_message = "The model provider returned an invalid response."

