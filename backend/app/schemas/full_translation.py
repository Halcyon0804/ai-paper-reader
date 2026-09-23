from pydantic import BaseModel, Field


class FullTranslationRequest(BaseModel):
    """Optional page window, so a reader can translate only part of a paper."""

    start_page: int | None = Field(default=None, ge=1)
    end_page: int | None = Field(default=None, ge=1)
