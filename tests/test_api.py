"""HTTP contract, lifecycle, validation and concurrency tests (key-free, mock mode)."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import database as db
from app.config import Settings
from app.main import create_app


# --------------------------------------------------------------------- basics
def test_health_reports_mode_without_provider_call(client, provider):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "mode": "mock"}
    assert provider.calls == 0


def test_dashboard_and_static_assets_are_served(client):
    page = client.get("/")
    assert page.status_code == 200 and "Support Desk Copilot" in page.text
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/styles.css").status_code == 200


def test_create_ticket_returns_complete_object(client):
    res = client.post("/api/tickets", json={"subject": "  Return request  ", "message": "  Can I return it please?  "})
    assert res.status_code == 201
    t = res.json()
    assert t["subject"] == "Return request"            # trimmed
    assert t["message"] == "Can I return it please?"
    assert t["status"] == "new" and t["revision"] == 1
    assert t["analysis"] is None and t["final_reply"] is None and t["review_note"] is None
    assert t["created_at"].endswith("+00:00") and t["created_at"] == t["updated_at"]
    assert set(t) == {"id", "subject", "message", "status", "revision", "analysis", "final_reply",
                      "review_note", "created_at", "updated_at"}


def test_list_is_newest_first_and_filterable(client, make_ticket, drafted):
    a = make_ticket(subject="First ticket")
    b = drafted(subject="Second ticket")
    c = make_ticket(subject="Third ticket")
    items = client.get("/api/tickets").json()["items"]
    assert [i["id"] for i in items] == [c["id"], b["id"], a["id"]]
    assert set(items[0]) == {"id", "subject", "status", "updated_at"}

    only_drafted = client.get("/api/tickets", params={"status": "drafted"}).json()["items"]
    assert [i["id"] for i in only_drafted] == [b["id"]]
    assert client.get("/api/tickets", params={"status": "approved"}).json()["items"] == []


def test_get_missing_ticket_is_404(client):
    res = client.get("/api/tickets/9999")
    assert res.status_code == 404
    assert "9999" in res.json()["detail"]


def test_persistence_across_restart(db_path: Path, provider, drafted, client):
    t = drafted()
    approved = client.post(f"/api/tickets/{t['id']}/review", json={
        "revision": t["revision"], "decision": "approve", "final_reply": t["analysis"]["draft_reply"]}).json()
    # brand-new app instance on the same DB file == server restart
    app2 = create_app(Settings(llm_mode="mock", db_path=db_path), provider=provider)
    with TestClient(app2) as c2:
        again = c2.get(f"/api/tickets/{t['id']}").json()
    assert again == approved
    assert again["status"] == "approved" and again["analysis"]["citation_ids"] == ["P02"]


# ------------------------------------------------------------------ validation
@pytest.mark.parametrize("payload, field", [
    ({"subject": "Hi", "message": "A valid message here"}, "subject"),
    ({"subject": "x" * 121, "message": "A valid message here"}, "subject"),
    ({"subject": "Valid subject", "message": "too short"}, "message"),
    ({"subject": "Valid subject", "message": "y" * 2001}, "message"),
    ({"subject": "   ", "message": "A valid message here"}, "subject"),
    ({"message": "A valid message here"}, "subject"),
    ({"subject": "Valid subject", "message": "A valid message here", "extra": 1}, "extra"),
])
def test_create_validation_422_is_field_level(client, payload, field):
    res = client.post("/api/tickets", json=payload)
    assert res.status_code == 422
    assert field in {e["loc"][-1] for e in res.json()["detail"]}


def test_invalid_status_filter_is_422(client):
    assert client.get("/api/tickets", params={"status": "closed"}).status_code == 422


@pytest.mark.parametrize("revision", [0, -1, "1", 1.5, True, None])
def test_revision_must_be_positive_integer(client, make_ticket, revision):
    t = make_ticket()
    assert client.post(f"/api/tickets/{t['id']}/generate", json={"revision": revision}).status_code == 422


@pytest.mark.parametrize("body, bad_field", [
    ({"decision": "approve"}, "final_reply"),
    ({"decision": "approve", "final_reply": "too short"}, "final_reply"),
    ({"decision": "approve", "final_reply": "z" * 1501}, "final_reply"),
    ({"decision": "approve", "final_reply": "A perfectly fine reply.", "review_note": "note!"}, "review_note"),
    ({"decision": "manual_review"}, "review_note"),
    ({"decision": "manual_review", "review_note": "abc"}, "review_note"),
    ({"decision": "manual_review", "review_note": "n" * 501}, "review_note"),
    ({"decision": "manual_review", "review_note": "Valid note", "final_reply": "A perfectly fine reply."}, "final_reply"),
    ({"decision": "reject", "review_note": "Valid note"}, "decision"),
])
def test_review_validation_422(client, drafted, body, bad_field):
    t = drafted()
    res = client.post(f"/api/tickets/{t['id']}/review", json={"revision": t["revision"], **body})
    assert res.status_code == 422
    assert bad_field in {e["loc"][-1] for e in res.json()["detail"]}
    assert client.get(f"/api/tickets/{t['id']}").json()["status"] == "drafted"  # unchanged


# ------------------------------------------------------------------- lifecycle
def test_generate_then_approve_path(client, make_ticket):
    t = make_ticket(subject="Return request", message="I received an unopened bottle 10 days ago. Can I return it?")
    g = client.post(f"/api/tickets/{t['id']}/generate", json={"revision": 1})
    assert g.status_code == 200
    d = g.json()
    assert d["status"] == "drafted" and d["revision"] == 2
    a = d["analysis"]
    assert a["category"] == "returns" and a["recommendation"] == "draft" and a["citation_ids"] == ["P02"]
    assert a["provider"] == "mock" and a["generated_at"]
    assert a["evidence"][0]["id"] == "P02" and a["evidence"][0]["title"] == "Return eligibility"
    assert "order number" in a["draft_reply"] and "delivery date" in a["draft_reply"]

    edited = a["draft_reply"] + " (edited by agent)"
    r = client.post(f"/api/tickets/{t['id']}/review",
                    json={"revision": 2, "decision": "approve", "final_reply": edited})
    assert r.status_code == 200
    done = r.json()
    assert done["status"] == "approved" and done["revision"] == 3
    assert done["final_reply"] == edited and done["review_note"] is None


def test_manual_review_path_for_draft_recommendation(client, drafted):
    t = drafted()
    r = client.post(f"/api/tickets/{t['id']}/review",
                    json={"revision": t["revision"], "decision": "manual_review", "review_note": "Customer is VIP."})
    assert r.status_code == 200
    assert r.json()["status"] == "needs_review" and r.json()["review_note"] == "Customer is VIP."


def test_damaged_item_routes_to_manual_review_and_cannot_be_approved(client, drafted):
    t = drafted(subject="Damaged item", message="The bottle arrived cracked. What do you need from me?")
    a = t["analysis"]
    assert a["category"] == "damaged_item" and a["recommendation"] == "manual_review"
    assert a["citation_ids"] == ["P05"] and a["draft_reply"] == ""
    assert "order number" in a["reason"] and "photo" in a["reason"]

    bad = client.post(f"/api/tickets/{t['id']}/review",
                      json={"revision": t["revision"], "decision": "approve", "final_reply": "We will replace it."})
    assert bad.status_code == 409
    ok = client.post(f"/api/tickets/{t['id']}/review",
                     json={"revision": t["revision"], "decision": "manual_review", "review_note": "Request photo."})
    assert ok.status_code == 200 and ok.json()["status"] == "needs_review"


def test_regenerate_from_drafted_increments_revision(client, drafted):
    t = drafted()
    r = client.post(f"/api/tickets/{t['id']}/generate", json={"revision": t["revision"]})
    assert r.status_code == 200 and r.json()["revision"] == t["revision"] + 1


def test_review_requires_drafted_status(client, make_ticket):
    t = make_ticket()
    r = client.post(f"/api/tickets/{t['id']}/review",
                    json={"revision": 1, "decision": "manual_review", "review_note": "Too early"})
    assert r.status_code == 409


@pytest.mark.parametrize("decision, extra", [
    ("approve", {"final_reply": "Thanks, here is your reply."}),
    ("manual_review", {"review_note": "Needs a human."}),
])
def test_terminal_tickets_are_read_only(client, drafted, decision, extra):
    t = drafted()
    done = client.post(f"/api/tickets/{t['id']}/review",
                       json={"revision": t["revision"], "decision": decision, **extra}).json()
    rev = done["revision"]
    assert client.post(f"/api/tickets/{t['id']}/generate", json={"revision": rev}).status_code == 409
    again = client.post(f"/api/tickets/{t['id']}/review",
                        json={"revision": rev, "decision": "manual_review", "review_note": "Another note"})
    assert again.status_code == 409
    assert client.get(f"/api/tickets/{t['id']}").json() == done


def test_actions_on_missing_ticket_are_404(client):
    assert client.post("/api/tickets/404/generate", json={"revision": 1}).status_code == 404
    assert client.post("/api/tickets/404/review", json={
        "revision": 1, "decision": "manual_review", "review_note": "nobody"}).status_code == 404


# ----------------------------------------------------------------- concurrency
def test_stale_revision_on_generate_is_409(client, make_ticket, provider):
    t = make_ticket()
    r = client.post(f"/api/tickets/{t['id']}/generate", json={"revision": 7})
    assert r.status_code == 409 and "Stale revision" in r.json()["detail"]
    assert provider.calls == 0


def test_stale_revision_on_review_is_409(client, drafted):
    t = drafted()
    client.post(f"/api/tickets/{t['id']}/generate", json={"revision": t["revision"]})  # someone regenerates
    r = client.post(f"/api/tickets/{t['id']}/review",
                    json={"revision": t["revision"], "decision": "approve", "final_reply": "My old edited reply."})
    assert r.status_code == 409
    assert client.get(f"/api/tickets/{t['id']}").json()["status"] == "drafted"


def test_ticket_changed_during_generation_is_not_overwritten(client, make_ticket, provider, db_path):
    """Provider runs outside the write transaction; a concurrent change makes the save fail with 409."""
    t = make_ticket()
    inner = provider.behaviour
    concurrent = {
        "category": "other", "summary": "written by a concurrent request", "recommendation": "manual_review",
        "draft_reply": "", "citation_ids": [], "reason": "concurrent", "evidence": [], "retrieved": [],
        "provider": "none", "model": None, "latency_ms": 0, "generated_at": "2026-01-01T00:00:00+00:00",
    }

    def racing(ticket_id, ticket, policies):
        # While the provider is "thinking", another request saves a newer analysis (revision 1 -> 2).
        db.save_analysis(db_path, ticket_id, 1, concurrent)
        return inner(ticket_id, ticket, policies)

    provider.behaviour = racing
    r = client.post(f"/api/tickets/{t['id']}/generate", json={"revision": 1})
    assert r.status_code == 409
    current = client.get(f"/api/tickets/{t['id']}").json()
    assert current["revision"] == 2  # the concurrent write was NOT overwritten
    assert current["analysis"]["summary"] == "written by a concurrent request"
