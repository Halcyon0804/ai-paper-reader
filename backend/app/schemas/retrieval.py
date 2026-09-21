from pydantic import BaseModel, Field, field_validator


class VectorIndexResponse(BaseModel):
    document_id: str
    provider: str
    model: str
    dimensions: int
    indexed_chunks: int


class VectorIndexStatusResponse(BaseModel):
    document_id: str
    provider: str
    model: str
    dimensions: int | None
    total_chunks: int
    indexed_chunks: int
    ready: bool


class RetrievalSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=20)
    min_score: float = Field(default=0.0, ge=-1.0, le=1.0)


class RetrievalHitResponse(BaseModel):
    chunk_id: int
    chunk_index: int
    pdf_page_number: int
    text: str
    char_start: int
    char_end: int
    score: float


class RetrievalSearchResponse(BaseModel):
    document_id: str
    query: str
    provider: str
    model: str
    hits: list[RetrievalHitResponse]


class RetrievalEvaluationCase(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    expected_page: int = Field(ge=1)


class RetrievalEvaluationRequest(BaseModel):
    cases: list[RetrievalEvaluationCase] = Field(min_length=1, max_length=100)
    top_k: int = Field(default=5, ge=1, le=20)


class RetrievalEvaluationCaseResult(BaseModel):
    query: str
    expected_page: int
    retrieved_pages: list[int]
    hit: bool


class RetrievalEvaluationResponse(BaseModel):
    document_id: str
    top_k: int
    total: int
    hits: int
    recall_at_k: float
    cases: list[RetrievalEvaluationCaseResult]


class RetrievalBenchmarkCase(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    expected_pages: list[int] = Field(min_length=1, max_length=20)

    @field_validator("expected_pages")
    @classmethod
    def validate_expected_pages(cls, pages: list[int]) -> list[int]:
        if any(page < 1 for page in pages):
            raise ValueError("expected_pages must contain positive PDF page numbers")
        return list(dict.fromkeys(pages))


class RetrievalBenchmarkRequest(BaseModel):
    cases: list[RetrievalBenchmarkCase] = Field(min_length=1, max_length=100)
    k_values: list[int] = Field(default_factory=lambda: [1, 3, 5], min_length=1)

    @field_validator("k_values")
    @classmethod
    def validate_k_values(cls, values: list[int]) -> list[int]:
        if any(value < 1 or value > 20 for value in values):
            raise ValueError("k_values must be between 1 and 20")
        return sorted(set(values))


class RetrievalBenchmarkAtKResult(BaseModel):
    k: int
    hit: bool
    recall: float


class RetrievalBenchmarkCaseResult(BaseModel):
    query: str
    expected_pages: list[int]
    retrieved_pages: list[int]
    first_relevant_rank: int | None
    reciprocal_rank: float
    metrics: list[RetrievalBenchmarkAtKResult]


class RetrievalBenchmarkMetric(BaseModel):
    k: int
    hits: int
    hit_rate: float
    macro_recall: float


class RetrievalBenchmarkResponse(BaseModel):
    document_id: str
    total: int
    max_k: int
    query_instruction: str | None
    mean_reciprocal_rank: float
    metrics: list[RetrievalBenchmarkMetric]
    cases: list[RetrievalBenchmarkCaseResult]
