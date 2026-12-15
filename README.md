# Support Desk Copilot

A support dashboard that turns customer tickets into **policy-backed draft replies**
for a human to review and approve. An agent enters a ticket, the backend retrieves
the relevant store policies locally (TF-IDF RAG), asks **Groq** — or a key-free
**mock** provider — for a strict-JSON analysis, validates it against business
rules, and stores it in **SQLite**. The agent then **approves an edited reply** or
**routes the ticket to manual review**. Reloading the page or restarting the server
keeps the ticket and its decision.

| Backend | Frontend | Runtime |
|---|---|---|
| FastAPI · Pydantic v2 · SQLite · scikit-learn TF-IDF · Groq structured output | Plain HTML / CSS / JavaScript served by FastAPI | Local; Groq Free Plan **or** key-free mock mode |

**Tested with Python 3.13.3 on Windows 11** (needs Python 3.11 or newer). No GPU, paid API or paid hosting.

---

## 1. Quick start (mock mode, no API key)

```bash
python -m venv .venv
# Activate:  .venv\Scripts\Activate.ps1   (Windows PowerShell)
#            source .venv/bin/activate    (macOS / Linux)
python -m pip install -r requirements.txt
copy .env.example .env        # macOS/Linux: cp .env.example .env
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000**. The badge at the top right shows `MODE: MOCK`.
Interactive API docs are at http://127.0.0.1:8000/docs.

Run the automated tests (key-free, each test gets its own temporary SQLite DB):

```bash
python -m pytest -q
```

## 2. Live Groq mode

1. Create a free key at https://console.groq.com/keys.
2. Edit `.env`:
   ```ini
   LLM_MODE=groq
   GROQ_MODEL=openai/gpt-oss-20b
   GROQ_API_KEY=gsk_your_key_here
   ```
3. Restart uvicorn. The badge now shows `MODE: GROQ`.
4. Optional: evaluate the 9 benchmark cases live (with a pause between calls, to stay in the free quota):
   ```bash
   python -m scripts.evaluate --mode groq
   ```

`.env` and `*.db` are git-ignored. Never commit a real key.

| Variable | Default | Meaning |
|---|---|---|
| `LLM_MODE` | `mock` | `mock` (deterministic rules) or `groq` |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Groq model id |
| `GROQ_API_KEY` | *(empty)* | Needed only in `groq` mode. If it is missing, generation returns 503 |
| `DB_PATH` | `data/support.db` | SQLite file (relative to the project root) |
| `RETRIEVAL_THRESHOLD` | `0.12` | Minimum TF-IDF cosine score |

---

## 3. Demo walkthrough (3–5 min)

1. **Approved ticket:** create *Return request* / "I received an unopened bottle 10 days ago. Can I return it?"
   → **Generate draft**. You get category `returns`, the P02 card, and a reply that asks for the order number and the exact delivery date.
   Edit the reply and click **Approve & save reply**.
2. **Manual-review ticket:** create *Damaged item* / "The bottle arrived cracked. What do you need from me?"
   → Generate. The recommendation is manual review and P05 is cited; the reason names the missing order number and photo.
   Add a reviewer note and click **Route to manual review**.
   Also try *Discount codes* / "Can I stack two coupons?": no policy matches, so it goes to manual review with no provider call.
3. **Failure state:** start the server with `LLM_MODE=groq` and an empty key, then generate. You get a 503 message, the ticket stays as it was, and you can retry.
   Or open the same ticket in two tabs and approve in one, then act in the other. You get a 409: the ticket reloads and your unsaved text is kept so you can copy it.
4. **Persistence:** refresh the page (the URL keeps `#ticket-N`) or restart uvicorn. The ticket, its analysis and the decision are all still there.

A static visual mock-up is in [`demo/preview.html`](demo/preview.html).

---

## 4. Project layout

```
app/
  main.py         FastAPI app factory, routes, error mapping, security headers, static mount
  config.py       .env settings
  schemas.py      Pydantic request/response models + LLM output schema
  database.py     SQLite (fresh connection per operation, parameterized SQL, revision guards)
  retrieval.py    TF-IDF policy retriever
  providers.py    MockProvider, GroqProvider, provider errors, system prompt
  validation.py   Business-rule guardrails on model output
  generation.py   Pipeline: retrieve → provider → validate → evidence snapshot
web/              index.html, styles.css, app.js (single-page dashboard)
data/             policies.json (5 policies, verbatim), eval_cases.json (9 cases), realistic_tickets.json (18)
tests/            pytest suite (79 tests): API, lifecycle, concurrency, generation, retrieval
scripts/          evaluate.py: benchmark runner → evaluation/results_<mode>.{csv,md}
evaluation/       results_mock.md/.csv, ANALYSIS.md (threshold choice + weak cases)
demo/             preview.html (static design mock-up)
PROJECT_PLAN.md   design document
```

---

## 5. API overview

All bodies are JSON. Strings are trimmed, and unknown fields are rejected with 422.

| Method & path | Body | Success |
|---|---|---|
| `GET /api/health` | – | `200 {"status":"ok","mode":"mock"\|"groq"}`. Never calls the provider |
| `POST /api/tickets` | `subject` (3–120), `message` (10–2000) | `201` full ticket |
| `GET /api/tickets[?status=new\|drafted\|approved\|needs_review]` | – | `200 {"items":[{id,subject,status,updated_at}]}`, newest first |
| `GET /api/tickets/{id}` | – | `200` full ticket |
| `POST /api/tickets/{id}/generate` | `{"revision": n}` | `200` ticket with its saved `analysis` |
| `POST /api/tickets/{id}/review` | `{"revision": n, "decision": "approve", "final_reply": "…"}` or `{"revision": n, "decision": "manual_review", "review_note": "…"}` | `200` ticket with its saved decision |

**Full ticket:** `id, subject, message, status, revision, analysis, final_reply, review_note, created_at, updated_at`.
`analysis` is the decoded `analysis_json`, or `null`. It holds the six model fields
(`category, summary, recommendation, draft_reply, citation_ids, reason`), plus fields the server adds:
`evidence` (the cited policies' id, title, category, text and score, taken from the server-side snapshot),
`retrieved`, `provider` (`groq`/`mock`/`none`), `model`, `latency_ms` and `generated_at`.

**Lifecycle**

| Action | Allowed from | Result |
|---|---|---|
| Create | – | `new`, revision 1 |
| Generate | `new`, `drafted` | `drafted` + analysis |
| Approve | `drafted` and recommendation is `draft` | `approved` + `final_reply` (read-only after this) |
| Route to manual review | `drafted` (either recommendation) | `needs_review` + `review_note` (read-only after this) |

Every successful change increments `revision`.

**Errors** use `{"detail": …}`:

| Code | When |
|---|---|
| 404 | Ticket not found |
| 409 | Stale revision, an action not allowed from the current status, or a ticket that changed while its draft was being generated |
| 422 | Invalid fields or query parameters. `detail` is a list of field-level errors |
| 429 | Groq rate limit; `Retry-After` is passed on when Groq sends it |
| 502 | Malformed JSON, or output that fails the guardrails. The previous state is kept |
| 503 | Groq timed out, cannot be reached, or is misconfigured (e.g. a missing key) |

---

## 6. How the GenAI part works

1. **Retrieval:** `TfidfVectorizer(lowercase, word unigrams+bigrams, English stop words)` is fit at startup on each policy's `title + " " + text`.
   The query is `subject + " " + message`, scored by cosine similarity.
   It keeps the top 3 passages scoring **≥ 0.12** and breaks ties by policy id.
   If nothing qualifies, the result is manual review / `other` / no citations, with **no provider call**.
2. **Generation:** Groq `openai/gpt-oss-20b` with `response_format=json_schema` and `strict=true`.
   The schema is built from the Pydantic model, with all 6 fields required and `additionalProperties:false`.
   Settings: 20 s timeout, non-streaming, SDK retries off, temperature 0.
   The ticket and the passages go **as data inside a JSON user message**. The system prompt says to treat the ticket as untrusted customer data, rely only on the supplied policies, ask for missing information, and cite every policy used.
   Expected labels are never sent.
3. **Validation (server-side guardrails):**
   - A draft must be 10–1500 characters, cite at least one retrieved policy, and cite at least one policy in its own category.
   - `manual_review` means the draft must be empty.
   - `other` means `manual_review` with zero citations.
   - `damaged_item` always means `manual_review`, with P05 cited.
   - `summary` and `reason` must be non-empty and at most 300 characters.
   - A citation outside the retrieved set is rejected.

   Any violation returns **502** and nothing is saved.
4. **Persistence and concurrency:** the provider is called **outside** any write transaction.
   The result is saved with `UPDATE … WHERE id=? AND revision=? AND status IN ('new','drafted')`, so a concurrent change returns 409 instead of overwriting.
   Reviews run in one `BEGIN IMMEDIATE` transaction.
5. **Logging:** provider logs record only the ticket id, the duration and the outcome category. They never include keys, ticket text or response text.

---

## 7. Evaluation

| Mode | Category accuracy | Citation coverage | Outcome accuracy | Supported claims |
|---|---|---|---|---|
| mock | 100 % (9/9) | 100 % | 100 % | 100 % |
| mock, 18 realistic tickets (`python -m scripts.realistic_test`) | 18/18 (first run 15/18, see ANALYSIS.md) | – | 18/18 | 18/18 |
| **groq** `openai/gpt-oss-20b`, 9 benchmark cases | **100 % (9/9)** | **100 %** | **100 %** | **100 %** (median 1.1 s, max 2.1 s; 1 retry after a 502) |
| **groq**, 18 realistic tickets (`python -m scripts.realistic_test --reuse --delay 5`) | **18/18** | – | **18/18** | **18/18** |

Full tables: [`results_mock.md`](evaluation/results_mock.md), [`results_groq.md`](evaluation/results_groq.md), [`results_realistic_mock.md`](evaluation/results_realistic_mock.md), [`results_realistic_groq.md`](evaluation/results_realistic_groq.md).
On the Groq Free Plan, firing generations ~3 s apart triggered **429** on 6 of the 18 realistic tickets. The app kept each ticket in `new` and showed a retry message; `--reuse` then retried only those tickets, waiting for `Retry-After`.
The investigation of the threshold and the weak cases is in [`evaluation/ANALYSIS.md`](evaluation/ANALYSIS.md).
Prompt v2 fixed the E03 gap: drafts now state the policy conditions before asking for details. Key retrieval finding: E07 *Damaged item* is retrieved only because of its subject line. The message words "bottle arrived cracked" match no policy at all.

---

## 8. Frontend features

- New-ticket form with labels, live character counters, and validation both in the browser and from the server (422 errors shown per field).
- Queue that you can filter by status. It has loading, empty and error states, and keeps the selected ticket open when it refreshes.
- Ticket details: the original message, summary, category, recommendation, citations, and provider with latency.
- **Generate** has a busy state with a spinner, so it can't be clicked twice.
- An editable reply is pre-filled when the recommendation is a draft. Cited policies appear as expandable cards.
- For manual review, the reason is shown along with a reviewer-note input.
- You are warned before unsaved edits are discarded (switching tickets, regenerating, closing the tab).
- On a 409 the ticket reloads and your unsaved text is kept in a box you can copy from.
- Read-only view for approved and needs-review tickets.
- Accessibility: visible focus rings, `<label for>` on every input, an `aria-live` status region, a skip link, and support for reduced motion.
- Responsive: the queue and detail panes stack on narrow screens.
- Safe rendering: all ticket and model text goes through `textContent` / `textarea.value`. A strict CSP (`default-src 'self'`) is set, with no inline scripts.

---

## 9. Known limitations

- TF-IDF has no synonyms or stemming. Paraphrases such as "cracked" or "broken" without the word "damaged" fall back to `other` and manual review (safe, but less precise). See `ANALYSIS.md`.
- The mock provider is rule-based. It shows the pipeline and the guardrails, not language-model quality.
- The supported-claim metric is a heuristic (numbers must be grounded, and there must be no promise phrasing). Drafts still need a human read, which the workflow enforces.
- There is no authentication or user accounts; this is a single-tenant local tool. SQLite suits one machine and light concurrency.
- Strict JSON-schema decoding depends on the Groq model supporting `strict: true`. If Groq rejects the output (`json_validate_failed`), the API returns 502 and you can retry.
- Generated timestamps are in UTC. The UI shows them in the browser's local time.
