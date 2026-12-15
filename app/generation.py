"""RAG pipeline: retrieve -> provider (outside any DB transaction) -> validate -> analysis snapshot."""
from __future__ import annotations

import time
from typing import Any

from .database import utc_now
from .providers import Provider
from .retrieval import PolicyRetriever
from .schemas import Analysis, Evidence, RetrievalHit
from .validation import parse_and_validate


class GenerationService:
    def __init__(self, retriever: PolicyRetriever, provider: Provider) -> None:
        self.retriever = retriever
        self.provider = provider

    def analyze(self, ticket: dict[str, Any]) -> Analysis:
        """Build a validated analysis for ``ticket``. Raises ``ProviderError`` subclasses on failure."""
        query = f"{ticket['subject']} {ticket['message']}"
        hits = self.retriever.retrieve(query)
        retrieved = [RetrievalHit(id=h.id, score=h.score) for h in hits]

        if not hits:
            # Zero-retrieval fallback: manual review, category other, NO provider call.
            return Analysis(
                category="other",
                summary="No store policy matched this ticket.",
                recommendation="manual_review",
                draft_reply="",
                citation_ids=[],
                reason=(f"No policy passage reached the retrieval threshold ({self.retriever.threshold:.2f}); "
                        "a human must handle this request."),
                evidence=[],
                retrieved=[],
                provider="none",
                model=None,
                latency_ms=0,
                generated_at=utc_now(),
            )

        policies = [h.policy.model_dump() for h in hits]
        started = time.perf_counter()
        raw = self.provider.generate(
            ticket["id"], {"subject": ticket["subject"], "message": ticket["message"]}, policies
        )
        latency_ms = int((time.perf_counter() - started) * 1000)

        result = parse_and_validate(raw, hits)

        # Source cards come from the server-side snapshot, never from model text.
        by_id = {h.id: h for h in hits}
        evidence = [
            Evidence(id=cid, title=by_id[cid].policy.title, category=by_id[cid].policy.category,
                     text=by_id[cid].policy.text, score=by_id[cid].score)
            for cid in result.citation_ids
        ]
        return Analysis(
            **result.model_dump(),
            evidence=evidence,
            retrieved=retrieved,
            provider=self.provider.name,  # type: ignore[arg-type]
            model=self.provider.model,
            latency_ms=latency_ms,
            generated_at=utc_now(),
        )
