from dataclasses import dataclass


@dataclass(frozen=True)
class RAGEvaluationScore:
    expected_refused: bool
    actual_refused: bool
    refusal_correct: bool
    citation_pages: list[int]
    citation_hit: bool | None
    concept_hits: list[bool]
    concept_coverage: float | None
    passed: bool


@dataclass(frozen=True)
class RAGEvaluationSummary:
    total: int
    passed: int
    pass_rate: float
    refusal_accuracy: float
    answerable_total: int
    grounded_answers: int
    grounded_answer_rate: float | None
    concept_passes: int
    concept_pass_rate: float | None
    unanswerable_total: int
    correct_refusals: int
    correct_refusal_rate: float | None


def score_rag_answer(
    *,
    answer: str,
    actual_refused: bool,
    citation_pages: list[int],
    expected_refused: bool,
    expected_pages: list[int],
    required_concepts: list[list[str]],
) -> RAGEvaluationScore:
    normalized_answer = " ".join(answer.casefold().split())
    unique_citation_pages = list(dict.fromkeys(citation_pages))
    refusal_correct = actual_refused == expected_refused

    if expected_refused:
        return RAGEvaluationScore(
            expected_refused=True,
            actual_refused=actual_refused,
            refusal_correct=refusal_correct,
            citation_pages=unique_citation_pages,
            citation_hit=None,
            concept_hits=[],
            concept_coverage=None,
            passed=refusal_correct,
        )

    if not expected_pages:
        raise ValueError("answerable cases must define expected_pages")
    if any(not group or any(not term.strip() for term in group) for group in required_concepts):
        raise ValueError("required_concepts must contain non-empty term groups")

    citation_hit = bool(set(unique_citation_pages) & set(expected_pages))
    concept_hits = [
        any(term.casefold().strip() in normalized_answer for term in alternatives)
        for alternatives in required_concepts
    ]
    concept_coverage = (
        sum(int(hit) for hit in concept_hits) / len(concept_hits)
        if concept_hits
        else 1.0
    )
    concepts_passed = all(concept_hits)
    passed = refusal_correct and citation_hit and concepts_passed
    return RAGEvaluationScore(
        expected_refused=False,
        actual_refused=actual_refused,
        refusal_correct=refusal_correct,
        citation_pages=unique_citation_pages,
        citation_hit=citation_hit,
        concept_hits=concept_hits,
        concept_coverage=concept_coverage,
        passed=passed,
    )


def summarize_rag_scores(scores: list[RAGEvaluationScore]) -> RAGEvaluationSummary:
    if not scores:
        raise ValueError("scores must not be empty")

    answerable = [score for score in scores if not score.expected_refused]
    unanswerable = [score for score in scores if score.expected_refused]
    grounded_answers = sum(
        int(
            not score.actual_refused
            and score.citation_hit is True
        )
        for score in answerable
    )
    concept_passes = sum(
        int(score.concept_coverage == 1.0) for score in answerable
    )
    correct_refusals = sum(int(score.actual_refused) for score in unanswerable)
    passed = sum(int(score.passed) for score in scores)

    return RAGEvaluationSummary(
        total=len(scores),
        passed=passed,
        pass_rate=passed / len(scores),
        refusal_accuracy=sum(int(score.refusal_correct) for score in scores)
        / len(scores),
        answerable_total=len(answerable),
        grounded_answers=grounded_answers,
        grounded_answer_rate=(
            grounded_answers / len(answerable) if answerable else None
        ),
        concept_passes=concept_passes,
        concept_pass_rate=(concept_passes / len(answerable) if answerable else None),
        unanswerable_total=len(unanswerable),
        correct_refusals=correct_refusals,
        correct_refusal_rate=(
            correct_refusals / len(unanswerable) if unanswerable else None
        ),
    )
