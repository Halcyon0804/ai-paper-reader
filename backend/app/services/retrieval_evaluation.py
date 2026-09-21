from dataclasses import dataclass


@dataclass(frozen=True)
class RetrievalAtKScore:
    k: int
    hit: bool
    recall: float


@dataclass(frozen=True)
class RetrievalCaseScore:
    expected_pages: list[int]
    retrieved_pages: list[int]
    first_relevant_rank: int | None
    reciprocal_rank: float
    metrics: list[RetrievalAtKScore]


@dataclass(frozen=True)
class RetrievalAggregateMetric:
    k: int
    hits: int
    hit_rate: float
    macro_recall: float


@dataclass(frozen=True)
class RetrievalBenchmarkScore:
    total: int
    mean_reciprocal_rank: float
    metrics: list[RetrievalAggregateMetric]


def score_retrieval_case(
    *,
    expected_pages: list[int],
    retrieved_pages: list[int],
    k_values: list[int],
) -> RetrievalCaseScore:
    expected = list(dict.fromkeys(expected_pages))
    if not expected or any(page < 1 for page in expected):
        raise ValueError("expected_pages must contain positive PDF page numbers")
    normalized_k_values = sorted(set(k_values))
    if not normalized_k_values or any(k < 1 for k in normalized_k_values):
        raise ValueError("k_values must contain positive integers")

    expected_set = set(expected)
    first_relevant_rank = next(
        (
            rank
            for rank, page in enumerate(retrieved_pages, start=1)
            if page in expected_set
        ),
        None,
    )
    metrics: list[RetrievalAtKScore] = []
    for k in normalized_k_values:
        retrieved_at_k = set(retrieved_pages[:k])
        relevant_at_k = expected_set & retrieved_at_k
        metrics.append(
            RetrievalAtKScore(
                k=k,
                hit=bool(relevant_at_k),
                recall=len(relevant_at_k) / len(expected_set),
            )
        )

    return RetrievalCaseScore(
        expected_pages=expected,
        retrieved_pages=retrieved_pages,
        first_relevant_rank=first_relevant_rank,
        reciprocal_rank=(1 / first_relevant_rank if first_relevant_rank else 0.0),
        metrics=metrics,
    )


def aggregate_retrieval_scores(
    case_scores: list[RetrievalCaseScore],
) -> RetrievalBenchmarkScore:
    if not case_scores:
        raise ValueError("case_scores must not be empty")
    k_values = [metric.k for metric in case_scores[0].metrics]
    if any([metric.k for metric in score.metrics] != k_values for score in case_scores):
        raise ValueError("all cases must use the same k_values")

    total = len(case_scores)
    aggregate_metrics = [
        RetrievalAggregateMetric(
            k=k,
            hits=sum(int(score.metrics[index].hit) for score in case_scores),
            hit_rate=sum(int(score.metrics[index].hit) for score in case_scores)
            / total,
            macro_recall=sum(score.metrics[index].recall for score in case_scores)
            / total,
        )
        for index, k in enumerate(k_values)
    ]
    return RetrievalBenchmarkScore(
        total=total,
        mean_reciprocal_rank=sum(score.reciprocal_rank for score in case_scores)
        / total,
        metrics=aggregate_metrics,
    )
