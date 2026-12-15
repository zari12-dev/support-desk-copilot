"""Application settings loaded from environment variables / .env."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
WEB_DIR = BASE_DIR / "web"

DEFAULT_MODEL = "openai/gpt-oss-20b"
DEFAULT_THRESHOLD = 0.12
VALID_MODES = ("mock", "groq")


@dataclass(frozen=True)
class Settings:
    llm_mode: str = "mock"
    groq_model: str = DEFAULT_MODEL
    groq_api_key: str = ""
    db_path: Path = DATA_DIR / "support.db"
    policies_path: Path = DATA_DIR / "policies.json"
    retrieval_threshold: float = DEFAULT_THRESHOLD
    retrieval_top_k: int = 3
    groq_timeout_seconds: float = 20.0


def _resolve(path_value: str) -> Path:
    path = Path(path_value)
    return path if path.is_absolute() else BASE_DIR / path


def load_settings() -> Settings:
    """Read settings from the process environment (``.env`` never overrides real env vars)."""
    load_dotenv(BASE_DIR / ".env", override=False)

    mode = os.getenv("LLM_MODE", "mock").strip().lower() or "mock"
    if mode not in VALID_MODES:
        raise ValueError(f"LLM_MODE must be one of {VALID_MODES}, got {mode!r}")

    try:
        threshold = float(os.getenv("RETRIEVAL_THRESHOLD", str(DEFAULT_THRESHOLD)))
    except ValueError as exc:  # pragma: no cover - defensive
        raise ValueError("RETRIEVAL_THRESHOLD must be a number") from exc

    return Settings(
        llm_mode=mode,
        groq_model=os.getenv("GROQ_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
        groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
        db_path=_resolve(os.getenv("DB_PATH", "data/support.db").strip() or "data/support.db"),
        retrieval_threshold=threshold,
    )
