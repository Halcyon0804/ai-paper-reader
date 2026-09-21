from pydantic import BaseModel, Field


class ChatTestRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20_000)


class ChatTestResponse(BaseModel):
    provider: str
    model: str
    response: str


class EmbeddingTestRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)


class EmbeddingTestResponse(BaseModel):
    provider: str
    model: str
    dimensions: int
    success: bool


class ModelComponentStatus(BaseModel):
    provider: str
    model: str
    available: bool
    detail: str


class ModelsStatusResponse(BaseModel):
    llm: ModelComponentStatus
    embedding: ModelComponentStatus

