import pytest

from app.services.translation_evaluation import (
    score_translation,
    summarize_translation_scores,
)


def test_translation_passes_with_chinese_terms_and_preserved_citation() -> None:
    score = score_translation(
        result="变分赋能 [3, 4, 5, 6] 是一种用于驱动探索的内在动机。",
        preserve_tokens=["[3, 4, 5, 6]"],
        required_terms=[
            ["变分赋能", "变分赋权"],
            ["内在动机"],
            ["探索"],
        ],
    )

    assert score.has_enough_chinese is True
    assert score.preserved_token_hits == [True]
    assert score.required_term_hits == [True, True, True]
    assert score.passed is True


def test_translation_fails_when_required_term_or_token_is_missing() -> None:
    score = score_translation(
        result="该方法能够促进探索。",
        preserve_tokens=["AIXI"],
        required_terms=[["内在动机"], ["探索"]],
    )

    assert score.preserved_token_hits == [False]
    assert score.required_term_hits == [False, True]
    assert score.passed is False


def test_translation_rejects_output_without_enough_chinese() -> None:
    score = score_translation(
        result="Variational empowerment drives exploration.",
        preserve_tokens=[],
        required_terms=[],
    )

    assert score.chinese_character_ratio == 0
    assert score.has_enough_chinese is False
    assert score.passed is False


def test_translation_summary_reports_latency_percentiles() -> None:
    scores = [
        score_translation(
            result="这是译文。",
            preserve_tokens=[],
            required_terms=[],
        )
        for _ in range(3)
    ]

    summary = summarize_translation_scores(
        scores,
        first_token_seconds=[0.5, 0.8, 1.2],
        total_seconds=[1.0, 1.5, 2.5],
    )

    assert summary.total == 3
    assert summary.passed == 3
    assert summary.pass_rate == 1.0
    assert summary.median_first_token_seconds == pytest.approx(0.8)
    assert summary.p95_first_token_seconds == pytest.approx(1.2)
    assert summary.median_total_seconds == pytest.approx(1.5)
    assert summary.p95_total_seconds == pytest.approx(2.5)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"min_chinese_character_ratio": 1.1}, "between 0 and 1"),
        ({"preserve_tokens": [""]}, "preserve_tokens"),
        ({"required_terms": [[]]}, "required_terms"),
    ],
)
def test_translation_score_rejects_invalid_expectations(
    kwargs: dict[str, object], message: str
) -> None:
    defaults: dict[str, object] = {
        "result": "译文",
        "preserve_tokens": [],
        "required_terms": [],
    }
    defaults.update(kwargs)

    with pytest.raises(ValueError, match=message):
        score_translation(**defaults)  # type: ignore[arg-type]
