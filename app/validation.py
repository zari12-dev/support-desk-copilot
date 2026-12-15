"""Backend guardrails applied to every provider response before it can be persisted."""
from __future__ import annotations

import json
from typing import Sequence

from pydantic import ValidationError

from .providers import InvalidOutput
from .retrieval import RetrievedPolicy
from .schemas import DRAFT_MAX, DRAFT_MIN, REASON_MAX, SUMMARY_MAX, LLMAnalysis

DAMAGED_POLICY_ID = "P05"


def parse_and_validate(raw: str, retrieved: Sequence[RetrievedPolicy]) -> LLMAnalysis:
    """Parse the provider's JSON and enforce the business rules. Raises ``InvalidOutput`` (HTTP 502)."""
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        raise InvalidOutput("The AI response was not valid JSON.") from None

    try:
        result = LLMAnalysis.model_validate(data)
    except ValidationError as exc:
        fields = sorted({".".join(str(p) for p in e["loc"]) or "root" for e in exc.errors()})
        raise InvalidOutput(f"The AI response did not match the schema ({', '.join(fields)}).") from None

    # Normalise whitespace and de-duplicate citations (order preserved).
    result = result.model_copy(update={
        "summary": result.summary.strip(),
        "reason": result.reason.strip(),
        "draft_reply": result.draft_reply.strip(),
        "citation_ids": list(dict.fromkeys(c.strip() for c in result.citation_ids)),
    })
    problems = check_rules(result, retrieved)
    if problems:
        raise InvalidOutput("The AI response failed validation: " + "; ".join(problems) + ".")
    return result


def check_rules(result: LLMAnalysis, retrieved: Sequence[RetrievedPolicy]) -> list[str]:
    problems: list[str] = []
    allowed = {r.id: r.policy for r in retrieved}

    if not result.summary:
        problems.append("summary is empty")
    elif len(result.summary) > SUMMARY_MAX:
        problems.append(f"summary exceeds {SUMMARY_MAX} characters")
    if not result.reason:
        problems.append("reason is empty")
    elif len(result.reason) > REASON_MAX:
        problems.append(f"reason exceeds {REASON_MAX} characters")

    unknown = [c for c in result.citation_ids if c not in allowed]
    if unknown:
        problems.append(f"citations outside the retrieved set: {', '.join(unknown)}")

    if result.category == "other":
        if result.recommendation != "manual_review":
            problems.append("category 'other' requires manual_review")
        if result.citation_ids:
            problems.append("category 'other' must have zero citations")

    if result.category == "damaged_item":
        if result.recommendation != "manual_review":
            problems.append("damaged_item must be routed to manual_review")
        if DAMAGED_POLICY_ID not in result.citation_ids:
            problems.append(f"damaged_item must cite {DAMAGED_POLICY_ID}")

    if result.recommendation == "manual_review":
        if result.draft_reply:
            problems.append("manual_review requires an empty draft_reply")
    else:  # draft
        if not DRAFT_MIN <= len(result.draft_reply) <= DRAFT_MAX:
            problems.append(f"draft_reply must be {DRAFT_MIN}-{DRAFT_MAX} characters")
        cited = [allowed[c] for c in result.citation_ids if c in allowed]
        if not cited:
            problems.append("a draft needs at least one retrieved citation")
        elif not any(p.category == result.category for p in cited):
            problems.append("a draft needs a cited policy matching its category")
    return problems
