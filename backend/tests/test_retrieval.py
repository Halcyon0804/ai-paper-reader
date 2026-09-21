import math

import pytest

from app.errors import VectorIndexNotReadyError
from app.providers.errors import ProviderResponseError
from app.services.retrieval import RetrievalService


def test_vector_round_trip_and_cosine_similarity() -> None:
    dimensions, norm, packed = RetrievalService._prepare_vector([3.0, 4.0])
    restored = RetrievalService._unpack_vector(packed, dimensions)

    assert dimensions == 2
    assert norm == 5.0
    assert restored == [3.0, 4.0]
    assert RetrievalService._cosine_similarity(
        [3.0, 4.0], restored, query_norm=5.0, document_norm=5.0
    ) == pytest.approx(1.0)


@pytest.mark.parametrize("vector", [[], [0.0, 0.0], [math.nan], [math.inf], [True]])
def test_invalid_embedding_vectors_are_rejected(vector: list[float]) -> None:
    with pytest.raises(ProviderResponseError):
        RetrievalService._prepare_vector(vector)


def test_corrupted_stored_vector_is_rejected() -> None:
    with pytest.raises(VectorIndexNotReadyError):
        RetrievalService._unpack_vector(b"broken", 3)


def test_query_instruction_is_applied_only_to_raw_queries() -> None:
    service = RetrievalService(
        query_instruction="给定一个关于学术论文的问题，检索论文中能够回答该问题的相关段落"
    )

    assert service.prepare_query("  What is the method?  ") == (
        "Instruct: 给定一个关于学术论文的问题，检索论文中能够回答该问题的相关段落\n"
        "Query: What is the method?"
    )
    explicit = "Instruct: custom task\nQuery: custom question"
    assert service.prepare_query(explicit) == explicit


def test_empty_query_instruction_preserves_trimmed_query() -> None:
    assert RetrievalService().prepare_query("  plain query  ") == "plain query"
