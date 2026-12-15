"""Pydantic models: HTTP contracts, LLM structured output, stored analysis."""
from __future__ import annotations

from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------
Status = Literal["new", "drafted", "approved", "needs_review"]
STATUSES: tuple[str, ...] = ("new", "drafted", "approved", "needs_review")

PolicyCategory = Literal["shipping", "returns", "refund", "address_change", "damaged_item"]
Category = Literal["shipping", "returns", "refund", "address_change", "damaged_item", "other"]
CATEGORIES: tuple[str, ...] = ("shipping", "returns", "refund", "address_change", "damaged_item", "other")

Recommendation = Literal["draft", "manual_review"]
Decision = Literal["approve", "manual_review"]
ProviderName = Literal["groq", "mock", "none"]

# Length limits shared by backend validation and the browser UI.
SUBJECT_MIN, SUBJECT_MAX = 3, 120
MESSAGE_MIN, MESSAGE_MAX = 10, 2000
FINAL_REPLY_MIN, FINAL_REPLY_MAX = 10, 1500
REVIEW_NOTE_MIN, REVIEW_NOTE_MAX = 5, 500
DRAFT_MIN, DRAFT_MAX = 10, 1500
SUMMARY_MAX = REASON_MAX = 300

Revision = Annotated[int, Field(gt=0, strict=True, description="Current ticket revision (positive integer)")]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    category: PolicyCategory
    text: str


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------
class TicketCreate(_Request):
    subject: Annotated[str, StringConstraints(min_length=SUBJECT_MIN, max_length=SUBJECT_MAX)]
    message: Annotated[str, StringConstraints(min_length=MESSAGE_MIN, max_length=MESSAGE_MAX)]


class GenerateRequest(_Request):
    revision: Revision


class ReviewRequest(_Request):
    revision: Revision
    decision: Decision
    final_reply: Optional[str] = None
    review_note: Optional[str] = None

    def field_errors(self) -> list[dict[str, Any]]:
        """Cross-field rules, returned in FastAPI's 422 error shape (field-level ``loc``)."""
        errors: list[dict[str, Any]] = []

        def err(field: str, msg: str, value: Any) -> None:
            errors.append({"loc": ("body", field), "msg": msg, "type": "value_error", "input": value})

        if self.decision == "approve":
            required, low, high = "final_reply", FINAL_REPLY_MIN, FINAL_REPLY_MAX
            unused = "review_note"
        else:
            required, low, high = "review_note", REVIEW_NOTE_MIN, REVIEW_NOTE_MAX
            unused = "final_reply"

        value = getattr(self, required)
        if value is None or value == "":
            err(required, f"{required} is required when decision is '{self.decision}'", value)
        elif not low <= len(value) <= high:
            err(required, f"{required} must be {low}-{high} characters (got {len(value)})", value)

        if getattr(self, unused) is not None:
            err(unused, f"{unused} must not be sent when decision is '{self.decision}'", getattr(self, unused))
        return errors


# ---------------------------------------------------------------------------
# LLM structured output (the six model fields)
# ---------------------------------------------------------------------------
class LLMAnalysis(BaseModel):
    """Exact JSON object the provider must return. ``additionalProperties: false``."""

    model_config = ConfigDict(extra="forbid", title="SupportAnalysis")

    category: Category
    summary: str
    recommendation: Recommendation
    draft_reply: str
    citation_ids: list[str]
    reason: str


def llm_json_schema() -> dict[str, Any]:
    """JSON schema sent to Groq with ``strict=true`` (all fields required, no extras)."""
    schema = LLMAnalysis.model_json_schema()
    schema["additionalProperties"] = False
    schema["required"] = list(LLMAnalysis.model_fields.keys())
    return schema


# ---------------------------------------------------------------------------
# Stored analysis
# ---------------------------------------------------------------------------
class Evidence(BaseModel):
    id: str
    title: str
    category: str
    text: str
    score: float


class RetrievalHit(BaseModel):
    id: str
    score: float


class Analysis(LLMAnalysis):
    model_config = ConfigDict(extra="ignore", title="Analysis")

    evidence: list[Evidence] = Field(default_factory=list, description="Cited policies from the server snapshot")
    retrieved: list[RetrievalHit] = Field(default_factory=list, description="All passages passed to the provider")
    provider: ProviderName
    model: Optional[str] = None
    latency_ms: Optional[int] = None
    generated_at: str


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------
class HealthOut(BaseModel):
    status: Literal["ok"] = "ok"
    mode: Literal["mock", "groq"]


class TicketOut(BaseModel):
    id: int
    subject: str
    message: str
    status: Status
    revision: int
    analysis: Optional[Analysis] = None
    final_reply: Optional[str] = None
    review_note: Optional[str] = None
    created_at: str
    updated_at: str


class TicketSummary(BaseModel):
    id: int
    subject: str
    status: Status
    updated_at: str


class TicketList(BaseModel):
    items: list[TicketSummary]


class ErrorOut(BaseModel):
    detail: str
