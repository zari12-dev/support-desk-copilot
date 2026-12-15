"""Local policy retrieval with TF-IDF + cosine similarity (the "R" in RAG)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .schemas import Policy


@dataclass(frozen=True)
class RetrievedPolicy:
    policy: Policy
    score: float

    @property
    def id(self) -> str:
        return self.policy.id


def load_policies(path: Path) -> list[Policy]:
    with path.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{path} must contain a non-empty JSON array")
    policies = [Policy.model_validate(item) for item in raw]
    ids = [p.id for p in policies]
    if len(ids) != len(set(ids)):
        raise ValueError("Policy ids must be unique")
    return policies


class PolicyRetriever:
    """Fit once at startup over ``title + " " + text`` of each policy."""

    def __init__(self, policies: list[Policy], threshold: float = 0.12, top_k: int = 3) -> None:
        self.policies = list(policies)
        self.threshold = threshold
        self.top_k = top_k
        self.by_id = {p.id: p for p in self.policies}
        self.vectorizer = TfidfVectorizer(
            lowercase=True,
            analyzer="word",
            ngram_range=(1, 2),
            stop_words="english",
        )
        self.matrix = self.vectorizer.fit_transform([f"{p.title} {p.text}" for p in self.policies])

    def scores(self, query: str) -> list[tuple[Policy, float]]:
        """All policies with their cosine score, best first; ties broken by policy id."""
        sims = cosine_similarity(self.vectorizer.transform([query]), self.matrix)[0]
        ranked = sorted(zip(self.policies, sims), key=lambda pair: (-round(float(pair[1]), 12), pair[0].id))
        return [(p, float(s)) for p, s in ranked]

    def retrieve(self, query: str) -> list[RetrievedPolicy]:
        hits = [RetrievedPolicy(p, round(s, 4)) for p, s in self.scores(query) if s >= self.threshold]
        return hits[: self.top_k]
