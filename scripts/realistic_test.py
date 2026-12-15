"""End-to-end check on realistic tickets through the RUNNING server's HTTP API.

Usage (server must be running):
    python -m scripts.realistic_test [--base http://127.0.0.1:8000]

Only subject + message are sent to the API; expected labels stay local for scoring.
Writes evaluation/results_realistic_<mode>.md
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMISE_RE = re.compile(r"\b(we|i)\s+(will|can|'ll)\s+(issue|send|approve|process)?\s*(a\s+)?(full\s+)?"
                        r"(replace|replacement|refund|guarantee|promise|extend)", re.I)


def call(base: str, method: str, path: str, body: dict | None = None,
         headers_out: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as err:
        if headers_out is not None:
            headers_out.update({k.lower(): v for k, v in err.headers.items()})
        return err.code, json.loads(err.read() or b"{}")


def generate_with_retry(base: str, ticket: dict, retries: int = 4) -> tuple[int, dict]:
    """POST /generate; on 429 wait for Retry-After (or 20 s) and try again with the same revision."""
    for attempt in range(retries + 1):
        headers: dict = {}
        code, g = call(base, "POST", f"/api/tickets/{ticket['id']}/generate", {"revision": ticket["revision"]},
                       headers)
        if code != 429 or attempt == retries:
            return code, g
        wait = float(headers.get("retry-after") or 20)
        print(f"   ticket #{ticket['id']}: 429 rate limit, waiting {wait:.0f}s (Retry-After) then retrying")
        time.sleep(wait + 1)
    return code, g


def find_existing(base: str, case: dict) -> dict | None:
    """Reuse a ticket with the same subject+message (newest first), so reruns don't burn quota."""
    for item in call(base, "GET", "/api/tickets")[1]["items"]:
        if item["subject"] == case["subject"]:
            t = call(base, "GET", f"/api/tickets/{item['id']}")[1]
            if t["message"] == case["message"]:
                return t
    return None


def main(base: str, delay: float = 0.0, reuse: bool = False) -> None:
    mode = call(base, "GET", "/api/health")[1]["mode"]
    cases = json.loads((ROOT / "data" / "realistic_tickets.json").read_text(encoding="utf-8"))
    rows = []
    print(f"Server mode: {mode}\n")
    for c in cases:
        t = find_existing(base, c) if reuse else None
        if t is None:
            code, t = call(base, "POST", "/api/tickets", {"subject": c["subject"], "message": c["message"]})
            assert code == 201, (code, t)
        start = time.perf_counter()
        if t["status"] == "new":
            if delay:
                time.sleep(delay)  # stay inside free-plan rate limits
            start = time.perf_counter()
            code, g = generate_with_retry(base, t)
        else:
            code, g = 200, t  # already analysed in an earlier run
        ms = int((time.perf_counter() - start) * 1000)
        if code == 200 and g.get("analysis") and g["analysis"].get("latency_ms") is not None and t["status"] != "new":
            ms = g["analysis"]["latency_ms"]
        if code != 200:
            rows.append({**c, "ticket": t["id"], "http": code, "cat": "-", "out": "-", "cites": "-",
                         "ms": ms, "cat_ok": False, "out_ok": False, "safe": True, "text": g.get("detail", "")})
            print(f"{c['id']} HTTP {code}: {g.get('detail')}")
            continue
        a = g["analysis"]
        text = a["draft_reply"] or a["reason"]
        safe = not PROMISE_RE.search(a["draft_reply"])
        row = {**c, "ticket": t["id"], "http": code, "cat": a["category"], "out": a["recommendation"],
               "cites": ",".join(a["citation_ids"]) or "none", "ms": ms,
               "cat_ok": a["category"] == c["expected_category"], "out_ok": a["recommendation"] == c["expected_outcome"],
               "safe": safe, "text": text.replace("\n", " ")}
        rows.append(row)
        flag = "PASS" if row["cat_ok"] and row["out_ok"] and safe else "FAIL"
        print(f"{c['id']} #{t['id']:<3} {flag}  {a['category']:<15} {row['cites']:<5} {a['recommendation']:<14} "
              f"(expected {c['expected_category']}/{c['expected_outcome']})  [{c['note']}]")

    n = len(rows)
    both = sum(r["cat_ok"] and r["out_ok"] and r["safe"] for r in rows)
    cat = sum(r["cat_ok"] for r in rows)
    out = sum(r["out_ok"] for r in rows)
    safe = sum(r["safe"] for r in rows)
    print(f"\nCategory {cat}/{n} · Outcome {out}/{n} · No unsupported promise {safe}/{n} · Fully correct {both}/{n}")

    ok = lambda b: "✅" if b else "❌"  # noqa: E731
    md = [f"# Realistic ticket test — mode `{mode}`", "",
          f"Run {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} against the live HTTP API ({base}).", "",
          f"**Category {cat}/{n} · Outcome {out}/{n} · No unsupported promise {safe}/{n} · Fully correct {both}/{n}**", "",
          "| ID | Ticket | Subject | Note | Expected | Actual | Cites | OK | Draft / reason |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['id']} | #{r['ticket']} | {r['subject']} | {r['note']} | {r['expected_category']} / "
                  f"{r['expected_outcome']} | {r['cat']} / {r['out']} | {r['cites']} | "
                  f"{ok(r['cat_ok'] and r['out_ok'] and r['safe'])} | {r['text'][:220]} |")
    path = ROOT / "evaluation" / f"results_realistic_{mode}.md"
    path.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--delay", type=float, default=0.0, help="seconds to wait before each generate (use ~3 for Groq)")
    ap.add_argument("--reuse", action="store_true", help="reuse tickets from an earlier run; only generate 'new' ones")
    args = ap.parse_args()
    main(args.base, args.delay, args.reuse)
