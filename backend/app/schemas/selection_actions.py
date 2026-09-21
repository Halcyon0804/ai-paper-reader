from typing import Literal

from pydantic import BaseModel, Field


SelectionAction = Literal["translate", "explain", "summarize"]


class SelectionActionRequest(BaseModel):
    action: SelectionAction
    text: str = Field(min_length=1, max_length=12_000)
    pdf_page_number: int = Field(ge=1)


class SelectionActionResponse(BaseModel):
    document_id: str
    action: SelectionAction
    source_text: str
    pdf_page_number: int
    result: str
    llm_provider: str
    llm_model: str
