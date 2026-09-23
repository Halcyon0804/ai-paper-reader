from dataclasses import dataclass, field
from typing import Literal


ChatRole = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    role: ChatRole
    content: str

    def as_dict(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


@dataclass(frozen=True)
class ProviderConfig:
    provider: str
    model: str
    base_url: str
    api_key: str = field(default="", repr=False)
    timeout_seconds: float = 120.0
    think: bool | str | None = None


@dataclass(frozen=True)
class ProviderHealth:
    available: bool
    detail: str
