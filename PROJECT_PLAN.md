# Support Desk Copilot — Project Plan & Design Document

> GenAI Capstone · A support dashboard that turns customer tickets into
> **policy-backed draft replies** that a human agent reviews and approves.

---

## 1. Goal (one paragraph)

A fictional online retailer needs a small internal tool for its support agents.
An agent enters a customer ticket, the backend **retrieves the relevant store
policies locally (TF-IDF RAG)**, asks **Groq** (or a key-free **mock** provider)
for a **strict JSON** analysis, validates it against business rules, and stores
it in **SQLite**. The agent then either **approves an edited reply** or **routes
the ticket to manual review**. Reloading the page (or restarting the server)
preserves the ticket and its review decision.

---

## 2. Tech Stack

| Layer      | Choice                                                          |
|------------|-----------------------------------------------------------------|
| Backend    | FastAPI, Pydantic v2, SQLite (stdlib `sqlite3`)                 |
| Retrieval  | scikit-learn `TfidfVectorizer` (1–2 grams, English stop words) + cosine |
| LLM        | Groq `openai/gpt-oss-20b`, `json_schema` strict output, 20 s timeout, no retries |
| Mock mode  | Deterministic rule-based provider (no key, no network)          |
| Frontend   | Plain HTML + CSS + JavaScript (`fetch`), served by FastAPI      |
| Tests      | pytest + FastAPI `TestClient` + temp SQLite DB                  |

---

## 3. Folder Structure

```
GenAI_Capstone/
├── app/
│   ├── __init__.py
│   ├── main.py          # FastAPI app, routes, static mount, error handlers
│   ├── config.py        # .env settings (LLM_MODE, GROQ_MODEL, GROQ_API_KEY, DB_PATH)
│   ├── schemas.py       # Pydantic request/response + LLM output models
│   ├── database.py      # SQLite schema, parameterized queries, revision checks
│   ├── retrieval.py     # TF-IDF policy retriever
│   ├── providers.py     # MockProvider + GroqProvider + provider errors
│   ├── validation.py    # Business-rule guardrails on model output
│   └── generation.py    # Pipeline: retrieve -> provider -> validate -> snapshot
├── web/
│   ├── index.html       # Single-page dashboard
│   ├── styles.css
│   └── app.js
├── data/
│   ├── policies.json    # 5 starter policies (verbatim)
│   └── eval_cases.json  # 9 benchmark cases
├── tests/
│   ├── conftest.py
│   ├── test_api.py
│   ├── test_generation.py
│   └── test_retrieval.py
├── scripts/
│   └── evaluate.py      # Runs eval cases, writes evaluation/results.csv + .md
├── evaluation/
│   └── results_mock.md  # Expected vs actual table
├── demo/
│   └── preview.html     # Static visual mock-up of the dashboard
├── .env.example
├── .gitignore
├── requirements.txt
├── PROJECT_PLAN.md      # (this file)
└── README.md
```

---

## 4. Data Model

### `data/policies.json`
Array of `{id, title, category, text}` — P01 shipping, P02 returns, P03 refund,
P04 address_change, P05 damaged_item (text copied verbatim from the brief).

### `tickets` table

| Column          | Type / Rule                                                     |
|-----------------|-----------------------------------------------------------------|
| `id`            | INTEGER PRIMARY KEY AUTOINCREMENT                               |
| `subject`       | TEXT NOT NULL                                                   |
| `message`       | TEXT NOT NULL                                                   |
| `status`        | TEXT NOT NULL, CHECK IN (`new`,`drafted`,`approved`,`needs_review`) |
| `revision`      | INTEGER NOT NULL DEFAULT 1, +1 on every successful change       |
| `analysis_json` | TEXT NULL — validated analysis + evidence snapshot + metadata   |
| `final_reply`   | TEXT NULL                                                       |
| `review_note`   | TEXT NULL                                                       |
| `created_at`    | TEXT (UTC ISO 8601)                                             |
| `updated_at`    | TEXT (UTC ISO 8601)                                             |

Queue order: `created_at DESC, id DESC`.

---

## 5. Ticket Lifecycle (state machine)

```
            create                generate (new|drafted)
  (input) ─────────► [new] ───────────────────────────► [drafted] ◄──┐
                                                          │  │       │ regenerate
                                                          │  └───────┘
                     approve (recommendation == draft)    │
                 ┌────────────────────────────────────────┤
                 ▼                                        ▼ manual_review (any rec.)
           [approved]  (read-only)                 [needs_review]  (read-only)
```

Any other transition → **409**.

---

## 6. API Contract

| Method & Path                     | Body                                   | Success                     |
|-----------------------------------|----------------------------------------|-----------------------------|
| `GET  /api/health`                | –                                      | `200 {"status":"ok","mode":"mock"\|"groq"}` |
| `POST /api/tickets`               | `subject` (3–120), `message` (10–2000) | `201` full ticket           |
| `GET  /api/tickets?status=…`      | optional status filter                 | `200 {"items":[{id,subject,status,updated_at}]}` |
| `GET  /api/tickets/{id}`          | –                                      | `200` full ticket           |
| `POST /api/tickets/{id}/generate` | `revision`                             | `200` ticket + analysis     |
| `POST /api/tickets/{id}/review`   | `revision`, `decision`, `final_reply` **or** `review_note` | `200` ticket |

### Errors

| Code      | When                                                     | Browser action                       |
|-----------|----------------------------------------------------------|--------------------------------------|
| 404 / 409 | Missing ticket, stale revision, illegal transition       | Reload ticket / back to queue        |
| 422       | Invalid fields / query params                            | Show field-level errors              |
| 429 / 503 | Groq rate limit / unavailable / timeout / misconfigured  | Keep ticket, allow retry (`Retry-After`) |
| 502       | Malformed or invalid model output                        | Keep last valid state, offer retry   |

---

## 7. GenAI Pipeline

```
 subject + message
        │
        ▼
 ┌───────────────┐   no passage ≥ 0.12   ┌──────────────────────────────┐
 │ TF-IDF top-3  │ ────────────────────► │ manual_review / other / []   │  provider = "none"
 │  (≥ 0.12)     │                       │ zero provider calls          │
 └──────┬────────┘                       └──────────────────────────────┘
        │ evidence snapshot (id, title, text, score)
        ▼
 ┌───────────────┐  JSON user message: {"ticket": {...}, "policies": [...]}
 │ Provider      │  Groq strict json_schema  |  Mock deterministic rules
 └──────┬────────┘
        ▼
 ┌───────────────┐  Pydantic parse + business guardrails
 │ Validation    │  fail → 502 (previous analysis kept)
 └──────┬────────┘
        ▼
  persist only if revision unchanged & status ∈ {new, drafted}
```

### Guardrails
- `draft` → reply 10–1500 chars, ≥1 citation, ≥1 cited policy matches category.
- `manual_review` → empty draft.
- `other` → `manual_review` + zero citations.
- `damaged_item` → always `manual_review` with `P05` cited.
- `summary`, `reason` → non-empty, ≤ 300 chars.
- Every citation ID must be in the retrieved set; source cards come from the
  server snapshot, never from model text.

### Stored analysis
`category, summary, recommendation, draft_reply, citation_ids, reason`
+ server-added `evidence`, `provider` (`groq`/`mock`/`none`), `generated_at`
(+ `model`, `latency_ms`, `retrieval` scores for transparency).

---

## 8. Frontend Layout (see `demo/preview.html`)

```
┌──────────────────────────────────────────────────────────────────────┐
│  ◆ Support Desk Copilot                           ● Mode: MOCK       │
├───────────────────────┬──────────────────────────────────────────────┤
│  NEW TICKET           │  TICKET #12  · Return request   [drafted]    │
│  Subject  [_______]   │  Customer message (read-only)                │
│  Message  [_______]   │  ┌ Analysis ────────────────────────────┐    │
│  [Create ticket]      │  │ Category: returns  Rec: draft        │    │
│                       │  │ Summary …                            │    │
│  QUEUE  [All ▾] [↻]   │  └──────────────────────────────────────┘    │
│  ▸ #12 Return… drafted│  [⚡ Generate draft]                          │
│  ▸ #11 Damaged… review│  Draft reply (editable textarea)             │
│  ▸ #10 Tracking… appr.│  ▸ P02 Return eligibility  (expandable card) │
│                       │  [✓ Approve reply]   [⚑ Route to manual]     │
└───────────────────────┴──────────────────────────────────────────────┘
```

- Narrow screens: queue stacks above details.
- Visible focus rings, `<label for>`, `aria-live` status region.
- All ticket/model text rendered via `textContent` / `textarea.value`.
- Unsaved-edit warning (`beforeunload` + switching tickets).
- 409 → reload ticket, keep the unsaved text in a "copy your text" box.

---

## 9. Milestones

| # | Milestone      | Done when                                                      |
|---|----------------|----------------------------------------------------------------|
| 1 | API & Data     | Policies load, SQLite init, create/list/get, survives restart  |
| 2 | Generation     | TF-IDF, mock + Groq providers, validation, snapshot persisted  |
| 3 | Review & UI    | Dashboard wired, approve + manual paths, refresh-safe          |
| 4 | Evaluation     | pytest green (key-free), eval table for 9 cases, demo script   |

---

## 10. Testing Plan

pytest with isolated temp DB covers: generation, both review paths, 422,
404, 409 (stale revision + illegal transition), zero-retrieval fallback
(provider not called), invalid JSON / invalid citation → 502, rate limit → 429
(+ `Retry-After`), timeout → 503, and state preservation after failures.

## 11. Grading Map

| Area                   | Pts | Where it lives                                  |
|------------------------|-----|-------------------------------------------------|
| Backend & Persistence  | 25  | `app/main.py`, `app/database.py`, `app/schemas.py` |
| GenAI & Grounding      | 30  | `app/retrieval.py`, `app/providers.py`, `app/validation.py`, `app/generation.py` |
| Frontend Workspace     | 25  | `web/`                                          |
| Testing & Evaluation   | 15  | `tests/`, `scripts/evaluate.py`, `evaluation/`  |
| Setup & Demo           | 5   | `README.md`, `.env.example`, `.gitignore`       |
