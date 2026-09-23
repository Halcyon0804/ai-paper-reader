import math
import re
import unicodedata
from dataclasses import dataclass
from statistics import median


@dataclass(frozen=True)
class TranslationEvaluationScore:
    chinese_character_ratio: float
    has_enough_chinese: bool
    preserved_token_hits: list[bool]
    required_term_hits: list[bool]
    passed: bool


@dataclass(frozen=True)
class TranslationEvaluationSummary:
    total: int
    passed: int
    pass_rate: float
    average_chinese_character_ratio: float
    median_first_token_seconds: float
    p95_first_token_seconds: float
    median_total_seconds: float
    p95_total_seconds: float


def score_translation(
    *,
    result: str,
    preserve_tokens: list[str],
    required_terms: list[list[str]],
    min_chinese_character_ratio: float = 0.15,
) -> TranslationEvaluationScore:
    if not 0 <= min_chinese_character_ratio <= 1:
        raise ValueError("min_chinese_character_ratio must be between 0 and 1")
    if any(not token.strip() for token in preserve_tokens):
        raise ValueError("preserve_tokens must not contain empty values")
    if any(not group or any(not term.strip() for term in group) for group in required_terms):
        raise ValueError("required_terms must contain non-empty term groups")

    normalized_result = _normalize(result)
    visible_characters = [character for character in result if not character.isspace()]
    chinese_characters = re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]", result)
    chinese_character_ratio = (
        len(chinese_characters) / len(visible_characters)
        if visible_characters
        else 0.0
    )
    has_enough_chinese = chinese_character_ratio >= min_chinese_character_ratio
    preserved_token_hits = [
        _normalize(token) in normalized_result for token in preserve_tokens
    ]
    required_term_hits = [
        any(_normalize(term) in normalized_result for term in alternatives)
        for alternatives in required_terms
    ]
    passed = bool(result.strip()) and has_enough_chinese and all(
        preserved_token_hits + required_term_hits
    )
    return TranslationEvaluationScore(
        chinese_character_ratio=chinese_character_ratio,
        has_enough_chinese=has_enough_chinese,
        preserved_token_hits=preserved_token_hits,
        required_term_hits=required_term_hits,
        passed=passed,
    )


def summarize_translation_scores(
    scores: list[TranslationEvaluationScore],
    *,
    first_token_seconds: list[float],
    total_seconds: list[float],
) -> TranslationEvaluationSummary:
    if not scores:
        raise ValueError("scores must not be empty")
    if len(first_token_seconds) != len(scores) or len(total_seconds) != len(scores):
        raise ValueError("latency samples must match score count")
    if any(value < 0 for value in first_token_seconds + total_seconds):
        raise ValueError("latency values must not be negative")

    return TranslationEvaluationSummary(
        total=len(scores),
        passed=sum(int(score.passed) for score in scores),
        pass_rate=sum(int(score.passed) for score in scores) / len(scores),
        average_chinese_character_ratio=sum(
            score.chinese_character_ratio for score in scores
        )
        / len(scores),
        median_first_token_seconds=median(first_token_seconds),
        p95_first_token_seconds=_nearest_rank(first_token_seconds, 0.95),
        median_total_seconds=median(total_seconds),
        p95_total_seconds=_nearest_rank(total_seconds, 0.95),
    )


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _nearest_rank(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return ordered[index]
