"""FastAPI application: HTTP contracts, error mapping, static dashboard."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import database as db
from .config import WEB_DIR, Settings, load_settings
from .generation import GenerationService
from .providers import (
    GroqProvider,
    InvalidOutput,
    MockProvider,
    Provider,
    ProviderRateLimited,
    ProviderUnavailable,
)
from .retrieval import PolicyRetriever, load_policies
from .schemas import (
    ErrorOut,
    GenerateRequest,
    HealthOut,
    ReviewRequest,
    Status,
    TicketCreate,
    TicketList,
    TicketOut,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("support_desk")

ERROR_RESPONSES = {
    404: {"model": ErrorOut, "description": "Ticket not found"},
    409: {"model": ErrorOut, "description": "Stale revision or invalid state transition"},
}
GENERATE_ERRORS = {
    **ERROR_RESPONSES,
    429: {"model": ErrorOut, "description": "Provider rate limit (Retry-After forwarded when known)"},
    502: {"model": ErrorOut, "description": "Malformed or invalid generated output"},
    503: {"model": ErrorOut, "description": "Provider unavailable, timed out, or misconfigured"},
}


def build_provider(settings: Settings) -> Provider:
    if settings.llm_mode == "groq":
        return GroqProvider(settings.groq_api_key, settings.groq_model, settings.groq_timeout_seconds)
    return MockProvider()


def create_app(settings: Optional[Settings] = None, provider: Optional[Provider] = None) -> FastAPI:
    settings = settings or load_settings()
    policies = load_policies(settings.policies_path)
    retriever = PolicyRetriever(policies, settings.retrieval_threshold, settings.retrieval_top_k)
    service = GenerationService(retriever, provider or build_provider(settings))
    db_path = settings.db_path

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        db.init_db(db_path)
        logger.info("Support Desk Copilot ready: mode=%s db=%s policies=%d", settings.llm_mode, db_path.name,
                    len(policies))
        yield

    app = FastAPI(
        title="Support Desk Copilot",
        version="1.0.0",
        description="Policy-backed draft replies for human review (FastAPI + SQLite + TF-IDF RAG + Groq).",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.service = service

    # -- security headers --------------------------------------------------
    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if not request.url.path.startswith(("/docs", "/redoc", "/openapi")):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
            )
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    # -- error mapping -----------------------------------------------------
    @app.exception_handler(db.TicketNotFound)
    async def _not_found(_: Request, exc: db.TicketNotFound):
        return JSONResponse(status_code=404, content={"detail": f"Ticket {exc.args[0]} was not found."})

    @app.exception_handler(db.TicketConflict)
    async def _conflict(_: Request, exc: db.TicketConflict):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(ProviderRateLimited)
    async def _rate_limited(_: Request, exc: ProviderRateLimited):
        headers = {"Retry-After": exc.retry_after} if exc.retry_after else None
        return JSONResponse(status_code=429, content={"detail": str(exc)}, headers=headers)

    @app.exception_handler(ProviderUnavailable)
    async def _unavailable(_: Request, exc: ProviderUnavailable):
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.exception_handler(InvalidOutput)
    async def _invalid_output(_: Request, exc: InvalidOutput):
        return JSONResponse(status_code=502, content={"detail": f"{exc} The previous state was kept; please retry."})

    # -- routes ------------------------------------------------------------
    @app.get("/api/health", response_model=HealthOut, tags=["system"])
    def health() -> HealthOut:
        """Liveness + active mode. Never calls the provider."""
        return HealthOut(status="ok", mode=settings.llm_mode)  # type: ignore[arg-type]

    @app.post("/api/tickets", response_model=TicketOut, status_code=status.HTTP_201_CREATED, tags=["tickets"])
    def create_ticket(body: TicketCreate) -> TicketOut:
        return TicketOut(**db.create_ticket(db_path, body.subject, body.message))

    @app.get("/api/tickets", response_model=TicketList, tags=["tickets"])
    def list_tickets(status_filter: Optional[Status] = Query(None, alias="status")) -> TicketList:
        return TicketList(items=db.list_tickets(db_path, status_filter))

    @app.get("/api/tickets/{ticket_id}", response_model=TicketOut, responses=ERROR_RESPONSES, tags=["tickets"])
    def get_ticket(ticket_id: int) -> TicketOut:
        return TicketOut(**db.get_ticket(db_path, ticket_id))

    @app.post("/api/tickets/{ticket_id}/generate", response_model=TicketOut, responses=GENERATE_ERRORS,
              tags=["tickets"])
    def generate(ticket_id: int, body: GenerateRequest) -> TicketOut:
        # 1) read ticket + revision (short read, no write lock held)
        ticket = db.get_ticket(db_path, ticket_id)
        if ticket["revision"] != body.revision:
            raise db.TicketConflict(
                f"Stale revision: you submitted {body.revision} but the ticket is at {ticket['revision']}. "
                "Reload the ticket."
            )
        if ticket["status"] not in db.GENERATABLE:
            raise db.TicketConflict(f"A ticket in status '{ticket['status']}' is read-only.")
        # 2) retrieve + call the provider OUTSIDE any write transaction; failures leave the row untouched
        analysis = service.analyze(ticket)
        # 3) persist only if revision and state are unchanged
        saved = db.save_analysis(db_path, ticket_id, body.revision, analysis.model_dump())
        return TicketOut(**saved)

    @app.post("/api/tickets/{ticket_id}/review", response_model=TicketOut, responses=ERROR_RESPONSES,
              tags=["tickets"])
    def review(ticket_id: int, body: ReviewRequest) -> TicketOut:
        errors = body.field_errors()
        if errors:
            raise RequestValidationError(errors)
        saved = db.apply_review(db_path, ticket_id, body.revision, body.decision, body.final_reply,
                                body.review_note)
        return TicketOut(**saved)

    # -- frontend ----------------------------------------------------------
    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html", media_type="text/html")

    return app


app = create_app()
