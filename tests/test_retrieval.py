"""TF-IDF retrieval tests."""
from __future__ import annotations

import json

import pytest

from app.config import DATA_DIR
from app.retrieval import PolicyRetriever, load_policies


@pytest.fixture(scope="module")
def retriever() -> PolicyRetriever:
    return PolicyRetriever(load_policies(DATA_DIR / "policies.json"), threshold=0.12, top_k=3)


def test_policies_fixture_shape():
    raw = json.loads((DATA_DIR / "policies.json").read_text(encoding="utf-8"))
    assert [p["id"] for p in raw] == ["P01", "P02", "P03", "P04", "P05"]
    assert all(set(p) == {"id", "title", "category", "text"} for p in raw)


def test_eval_cases_fixture_shape(eval_cases):
    assert len(eval_cases) == 9
    keys = {"id", "subject", "message", "expected_category", "expected_citations", "expected_outcome"}
    assert all(set(c) == keys for c in eval_cases)


def test_vectorizer_configuration(retriever):
    v = retriever.vectorizer
    assert v.lowercase and v.ngram_range == (1, 2) and v.stop_words == "english"


def test_expected_policy_ranks_first_for_every_eval_case(retriever, eval_cases):
    for case in eval_cases:
        hits = retriever.retrieve(f"{case['subject']} {case['message']}")
        if case["expected_citations"]:
            assert hits and hits[0].id == case["expected_citations"][0], case["id"]
        else:
            assert hits == [], case["id"]


def test_threshold_top_k_and_ordering(retriever):
    hits = retriever.retrieve("Return refund tracking address damaged item order packed inspection")
    assert 1 <= len(hits) <= 3
    assert all(h.score >= 0.12 for h in hits)
    scores = [h.score for h in hits]
    assert scores == sorted(scores, reverse=True)


def test_ties_break_by_policy_id(retriever):
    ranked = retriever.scores("zzz qqq")  # all zero -> pure id order
    assert [p.id for p, _ in ranked] == ["P01", "P02", "P03", "P04", "P05"]


def test_unrelated_query_returns_nothing(retriever):
    assert retriever.retrieve("Can I stack two coupons?") == []
