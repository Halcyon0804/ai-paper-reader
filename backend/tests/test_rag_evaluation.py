import pytest

from app.services.rag_evaluation import score_rag_answer, summarize_rag_scores


def test_answerable_case_requires_non_refusal_citation_and_concepts() -> None:
    score = score_rag_answer(
        answer="AIXI is computationally infeasible because it considers infinitely many models and all action sequences.",
        actual_refused=False,
        citation_pages=[3, 3, 5],
        expected_refused=False,
        expected_pages=[3],
        required_concepts=[
            ["infeasible", "计算不可行"],
            ["infinitely many models", "无限多个模型"],
            ["action sequences", "动作序列"],
        ],
    )

    assert score.refusal_correct is True
    assert score.citation_pages == [3, 5]
    assert score.citation_hit is True
    assert score.concept_coverage == 1.0
    assert score.passed is True


def test_answerable_case_fails_when_expected_page_or_concept_is_missing() -> None:
    score = score_rag_answer(
        answer="The method is computationally infeasible.",
        actual_refused=False,
        citation_pages=[2],
        expected_refused=False,
        expected_pages=[3],
        required_concepts=[["infeasible"], ["action sequences"]],
    )

    assert score.citation_hit is False
    assert score.concept_hits == [True, False]
    assert score.concept_coverage == 0.5
    assert score.passed is False


def test_unanswerable_case_passes_only_when_model_refuses() -> None:
    accepted = score_rag_answer(
        answer="论文证据不足。",
        actual_refused=True,
        citation_pages=[],
        expected_refused=True,
        expected_pages=[],
        required_concepts=[],
    )
    rejected = score_rag_answer(
        answer="It used an RTX 4090.",
        actual_refused=False,
        citation_pages=[4],
        expected_refused=True,
        expected_pages=[],
        required_concepts=[],
    )

    assert accepted.passed is True
    assert rejected.passed is False


def test_summary_separates_grounding_concepts_and_refusals() -> None:
    scores = [
        score_rag_answer(
            answer="Mutual information between actions and future states.",
            actual_refused=False,
            citation_pages=[4],
            expected_refused=False,
            expected_pages=[4],
            required_concepts=[["mutual information"], ["future states"]],
        ),
        score_rag_answer(
            answer="A partial answer.",
            actual_refused=False,
            citation_pages=[5],
            expected_refused=False,
            expected_pages=[5],
            required_concepts=[["missing concept"]],
        ),
        score_rag_answer(
            answer="论文证据不足。",
            actual_refused=True,
            citation_pages=[],
            expected_refused=True,
            expected_pages=[],
            required_concepts=[],
        ),
    ]

    summary = summarize_rag_scores(scores)

    assert summary.total == 3
    assert summary.passed == 2
    assert summary.pass_rate == pytest.approx(2 / 3)
    assert summary.refusal_accuracy == 1.0
    assert summary.grounded_answer_rate == 1.0
    assert summary.concept_pass_rate == 0.5
    assert summary.correct_refusal_rate == 1.0
