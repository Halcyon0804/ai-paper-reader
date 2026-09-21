import pytest

from app.services.retrieval_evaluation import (
    aggregate_retrieval_scores,
    score_retrieval_case,
)


def test_scores_hit_recall_and_first_relevant_rank() -> None:
    score = score_retrieval_case(
        expected_pages=[2, 5],
        retrieved_pages=[7, 2, 2, 5, 9],
        k_values=[5, 1, 3],
    )

    assert score.first_relevant_rank == 2
    assert score.reciprocal_rank == 0.5
    assert [(metric.k, metric.hit, metric.recall) for metric in score.metrics] == [
        (1, False, 0.0),
        (3, True, 0.5),
        (5, True, 1.0),
    ]


def test_aggregate_scores_report_hit_at_k_macro_recall_and_mrr() -> None:
    scores = [
        score_retrieval_case(
            expected_pages=[2, 5],
            retrieved_pages=[2, 8, 5],
            k_values=[1, 3],
        ),
        score_retrieval_case(
            expected_pages=[4],
            retrieved_pages=[1, 4, 9],
            k_values=[1, 3],
        ),
        score_retrieval_case(
            expected_pages=[6],
            retrieved_pages=[1, 2, 3],
            k_values=[1, 3],
        ),
    ]

    result = aggregate_retrieval_scores(scores)

    assert result.total == 3
    assert result.mean_reciprocal_rank == pytest.approx(0.5)
    assert result.metrics[0].k == 1
    assert result.metrics[0].hits == 1
    assert result.metrics[0].hit_rate == pytest.approx(1 / 3)
    assert result.metrics[0].macro_recall == pytest.approx(1 / 6)
    assert result.metrics[1].k == 3
    assert result.metrics[1].hits == 2
    assert result.metrics[1].hit_rate == pytest.approx(2 / 3)
    assert result.metrics[1].macro_recall == pytest.approx(2 / 3)


@pytest.mark.parametrize(
    ("expected_pages", "k_values"),
    [([], [1]), ([1], []), ([0], [1]), ([1], [0])],
)
def test_invalid_benchmark_inputs_are_rejected(
    expected_pages: list[int], k_values: list[int]
) -> None:
    with pytest.raises(ValueError):
        score_retrieval_case(
            expected_pages=expected_pages,
            retrieved_pages=[1],
            k_values=k_values,
        )
