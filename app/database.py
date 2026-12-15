"""SQLite persistence.

Rules (brief, Section 2):
* a fresh connection for every operation, parameterized SQL only;
* every successful change increments ``revision``;
* writes are guarded by the submitted revision + allowed status (optimistic locking);
* the generation provider call happens *outside* any write transaction.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    subject       TEXT    NOT NULL CHECK (length(trim(subject)) > 0),
    message       TEXT    NOT NULL CHECK (length(trim(message)) > 0),
    status        TEXT    NOT NULL DEFAULT 'new'
                          CHECK (status IN ('new', 'drafted', 'approved', 'needs_review')),
    revision      INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    analysis_json TEXT    NULL,
    final_reply   TEXT    NULL,
    review_note   TEXT    NULL,
    created_at    TEXT    NOT NULL,
    updated_at    TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tickets_queue  ON tickets (created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets (status);
"""

GENERATABLE = ("new", "drafted")


class TicketNotFound(Exception):
    """The ticket id does not exist."""


class TicketConflict(Exception):
    """Stale revision or a transition not allowed from the current state (HTTP 409)."""


def utc_now() -> str:
    """UTC ISO 8601 timestamp with fixed width, so text order == time order."""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


@contextmanager
def connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open a fresh connection, yield it, always close it."""
    conn = sqlite3.connect(str(db_path), timeout=10, isolation_level=None)  # autocommit; explicit BEGIN
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout = 10000")
        yield conn
    finally:
        conn.close()


@contextmanager
def write_transaction(db_path: Path) -> Iterator[sqlite3.Connection]:
    """``BEGIN IMMEDIATE`` takes the write lock up front; commit on success, rollback on error."""
    with connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    raw = data.pop("analysis_json")
    data["analysis"] = json.loads(raw) if raw else None
    return data


def _fetch(conn: sqlite3.Connection, ticket_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------
def create_ticket(db_path: Path, subject: str, message: str) -> dict[str, Any]:
    now = utc_now()
    with write_transaction(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO tickets (subject, message, status, revision, created_at, updated_at) "
            "VALUES (?, ?, 'new', 1, ?, ?)",
            (subject, message, now, now),
        )
        row = _fetch(conn, int(cur.lastrowid))
    return _row_to_dict(row)


def get_ticket(db_path: Path, ticket_id: int) -> dict[str, Any]:
    with connect(db_path) as conn:
        row = _fetch(conn, ticket_id)
    if row is None:
        raise TicketNotFound(ticket_id)
    return _row_to_dict(row)


def list_tickets(db_path: Path, status: Optional[str] = None) -> list[dict[str, Any]]:
    sql = "SELECT id, subject, status, updated_at FROM tickets"
    params: tuple[Any, ...] = ()
    if status is not None:
        sql += " WHERE status = ?"
        params = (status,)
    sql += " ORDER BY created_at DESC, id DESC"
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def save_analysis(db_path: Path, ticket_id: int, expected_revision: int, analysis: dict[str, Any]) -> dict[str, Any]:
    """Persist a *validated* analysis only if the ticket is unchanged and still generatable."""
    payload = json.dumps(analysis, ensure_ascii=False)
    with write_transaction(db_path) as conn:
        cur = conn.execute(
            "UPDATE tickets SET status = 'drafted', analysis_json = ?, revision = revision + 1, updated_at = ? "
            "WHERE id = ? AND revision = ? AND status IN ('new', 'drafted')",
            (payload, utc_now(), ticket_id, expected_revision),
        )
        if cur.rowcount == 0:
            if _fetch(conn, ticket_id) is None:
                raise TicketNotFound(ticket_id)
            raise TicketConflict("The ticket changed while the draft was being generated. Reload and try again.")
        row = _fetch(conn, ticket_id)
    return _row_to_dict(row)


def apply_review(
    db_path: Path,
    ticket_id: int,
    revision: int,
    decision: str,
    final_reply: Optional[str],
    review_note: Optional[str],
) -> dict[str, Any]:
    """Approve or route to manual review in ONE transaction, guarded by revision and state."""
    with write_transaction(db_path) as conn:
        row = _fetch(conn, ticket_id)
        if row is None:
            raise TicketNotFound(ticket_id)
        if row["revision"] != revision:
            raise TicketConflict(
                f"Stale revision: you submitted {revision} but the ticket is at {row['revision']}. Reload the ticket."
            )
        if row["status"] != "drafted":
            raise TicketConflict(f"A ticket in status '{row['status']}' cannot be reviewed.")

        if decision == "approve":
            analysis = json.loads(row["analysis_json"]) if row["analysis_json"] else {}
            if analysis.get("recommendation") != "draft":
                raise TicketConflict("Only tickets with a 'draft' recommendation can be approved; route it instead.")
            sql = ("UPDATE tickets SET status = 'approved', final_reply = ?, review_note = NULL, "
                   "revision = revision + 1, updated_at = ? WHERE id = ? AND revision = ? AND status = 'drafted'")
            params = (final_reply, utc_now(), ticket_id, revision)
        else:
            sql = ("UPDATE tickets SET status = 'needs_review', review_note = ?, final_reply = NULL, "
                   "revision = revision + 1, updated_at = ? WHERE id = ? AND revision = ? AND status = 'drafted'")
            params = (review_note, utc_now(), ticket_id, revision)

        if conn.execute(sql, params).rowcount == 0:  # pragma: no cover - guarded by the lock above
            raise TicketConflict("The ticket changed. Reload and try again.")
        row = _fetch(conn, ticket_id)
    return _row_to_dict(row)
