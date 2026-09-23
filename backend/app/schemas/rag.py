from pydantic import BaseModel, Field


class RAGAnswerRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=20)
    min_score: float = Field(default=0.0, ge=-1.0, le=1.0)
    context_history_ids: list[int] = Field(default_factory=list, max_length=3)


class RAGCitationResponse(BaseModel):
    evidence_id: str
    chunk_id: int
    chunk_index: int
    pdf_page_number: int
    text: str
    char_start: int
    char_end: int
    score: float


class RAGAnswerResponse(BaseModel):
    document_id: str
    query: str
    answer: str
    refused: bool
    llm_provider: str
    llm_model: str
    embedding_provider: str
    embedding_model: str
    retrieved_evidence_count: int
    citations: list[RAGCitationResponse]
    history_id: int | None = None
    # "vector" or "keyword"; tells the reader which retrieval path answered.
    retrieval_mode: str = "vector"
