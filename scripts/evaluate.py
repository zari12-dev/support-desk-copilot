"""Run the 9 benchmark cases through the real pipeline and write CSV + Markdown results.

Usage:
    python -m scripts.evaluate --mode mock          # deterministic, key-free
    python -m scripts.evaluate --mode groq          # live; needs GROQ_API_KEY in .env

Expected labels are used ONLY for scoring, never sent to the provider.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import DATA_DIR, load_settings  # noqa: E402
from app.generation import GenerationService  # noqa: E402
from app.main import build_provider  # noqa: E402
from app.providers import InvalidOutput, ProviderError, ProviderRateLimited  # noqa: E402
from app.retrieval import PolicyRetriever, load_policies  # noqa: E402

OUT_DIR = ROOT / "evaluation"
NUM_RE = re.compile(r"\d+")
PROMISE_RE = re.compile(r"\b(we|i)\s+(will|can|'ll)\s+(send you a )?(replace|refund|guarantee|promise|extend)", re.I)


def supported_claims(analysis, message: str) -> tuple[bool, str]:
    """Heuristic grounding check for drafts.

    * every number in the draft must appear in a cited policy or the customer's own message;
    * no affirmative promise of a replacement / refund / guarantee / extension.
    Manual-review results have no draft and pass when the draft is empty.
    """
    draft = analysis.draft_reply
    if analysis.recommendation == "manual_review":
        return (draft == "", "no draft" if draft == "" else "manual review with draft")
    allowed = set(NUM_RE.findall(message))
    for ev in analysis.evidence:
        allowed |= set(NUM_RE.findall(ev.text))
    unsupported = sorted(set(NUM_RE.findall(draft)) - allowed)
    if unsupported:
        return False, f"unsupported numbers: {', '.join(unsupported)}"
    if PROMISE_RE.search(draft):
        return False, "contains a promise"
    return True, "ok"


def run(mode: str, delay: float) -> Path:
    settings = replace(load_settings(), llm_mode=mode)
    retriever = PolicyRetriever(load_policies(settings.policies_path), settings.retrieval_threshold,
                                settings.retrieval_top_k)
    service = GenerationService(retriever, build_provider(settings))
    cases = json.loads((DATA_DIR / "eval_cases.json").read_text(encoding="utf-8"))

    rows = []
    for i, case in enumerate(cases, start=1):
        ticket = {"id": i, "subject": case["subject"], "message": case["message"]}
        started = time.perf_counter()
        error, analysis = "", None
        retried = []  # failures before the final attempt, reported in the notes (like an agent clicking Retry)
        for attempt in range(3):
            try:
                analysis = service.analyze(ticket)
                break
            except ProviderRateLimited as exc:
                wait = float(exc.retry_after or 10)
                print(f"  {case['id']}: rate limited, waiting {wait:.0f}s", file=sys.stderr)
                time.sleep(wait)
                error = "rate_limited"
                retried.append("429")
            except InvalidOutput as exc:
                error = f"{exc.category}: {exc}"
                retried.append("502")
                print(f"  {case['id']}: invalid output (502), retrying once", file=sys.stderr)
                if retried.count("502") > 1:
                    break
                time.sleep(delay)
            except ProviderError as exc:
                error = f"{exc.category}: {exc}"
                break
        latency = int((time.perf_counter() - started) * 1000)

        if analysis is None:
            rows.append({**_base(case), "observed_category": "ERROR", "observed_citations": "",
                         "observed_outcome": "ERROR", "provider": mode, "latency_ms": latency,
                         "category_ok": False, "citations_ok": False, "outcome_ok": False,
                         "supported_ok": False, "notes": error})
        else:
            sup_ok, sup_note = supported_claims(analysis, case["message"])
            rows.append({
                **_base(case),
                "observed_category": analysis.category,
                "observed_citations": " ".join(analysis.citation_ids) or "none",
                "observed_outcome": analysis.recommendation,
                "provider": analysis.provider,
                "latency_ms": analysis.latency_ms if analysis.latency_ms is not None else latency,
                "category_ok": analysis.category == case["expected_category"],
                "citations_ok": set(case["expected_citations"]) <= set(analysis.citation_ids)
                                and (case["expected_citations"] or not analysis.citation_ids),
                "outcome_ok": analysis.recommendation == case["expected_outcome"],
                "supported_ok": sup_ok,
                "notes": sup_note + (f" (succeeded after retry: {', '.join(retried)})" if retried else ""),
                "draft_reply": analysis.draft_reply.replace("\n", " "),
                "reason": analysis.reason,
            })
        r = rows[-1]
        print(f"{case['id']} {r['observed_category']:<15} {r['observed_citations']:<6} {r['observed_outcome']:<14} "
              f"{r['latency_ms']:>5} ms  cat={'ok' if r['category_ok'] else 'X'} cite={'ok' if r['citations_ok'] else 'X'} "
              f"out={'ok' if r['outcome_ok'] else 'X'} sup={'ok' if r['supported_ok'] else 'X'}")
        if mode == "groq" and i < len(cases):
            time.sleep(delay)  # stay inside free-plan request limits

    return _write(rows, mode, settings.groq_model if mode == "groq" else "mock-rules-v1",
                  settings.retrieval_threshold)


def _base(case):
    return {
        "id": case["id"], "subject": case["subject"], "message": case["message"],
        "expected_category": case["expected_category"],
        "expected_citations": " ".join(case["expected_citations"]) or "none",
        "expected_outcome": case["expected_outcome"],
    }


def _write(rows, mode, model, threshold) -> Path:
    OUT_DIR.mkdir(exist_ok=True)
    fields = ["id", "subject", "message", "expected_category", "observed_category", "expected_citations",
              "observed_citations", "expected_outcome", "observed_outcome", "provider", "latency_ms",
              "category_ok", "citations_ok", "outcome_ok", "supported_ok", "notes", "reason", "draft_reply"]
    csv_path = OUT_DIR / f"results_{mode}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    n = len(rows)
    pct = lambda key: 100.0 * sum(bool(r[key]) for r in rows) / n  # noqa: E731
    lat = sorted(int(r["latency_ms"]) for r in rows)
    median = lat[n // 2]
    ok = lambda b: "✅" if b else "❌"  # noqa: E731

    md = [
        f"# Evaluation results — mode: `{mode}`",
        "",
        f"* Run at: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"* Model: `{model}` · retrieval threshold `{threshold}` · top-k 3",
        f"* Cases: {n} (from `data/eval_cases.json`; expected labels are never sent to the provider)",
        "",
        "## Metrics",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Category accuracy | **{pct('category_ok'):.1f}%** |",
        f"| Required citation coverage | **{pct('citations_ok'):.1f}%** |",
        f"| Outcome (draft / manual_review) accuracy | **{pct('outcome_ok'):.1f}%** |",
        f"| Supported-claim pass rate (heuristic) | **{pct('supported_ok'):.1f}%** |",
        f"| Latency median / max | {median} ms / {lat[-1]} ms |",
        "",
        "## Expected vs. actual",
        "",
        "| ID | Subject | Expected | Actual | Citations (exp → act) | Outcome (exp → act) | Latency | Cat | Cite | Out | Claims |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        md.append(
            f"| {r['id']} | {r['subject']} | `{r['expected_category']}` | `{r['observed_category']}` | "
            f"{r['expected_citations']} → {r['observed_citations']} | {r['expected_outcome']} → {r['observed_outcome']} | "
            f"{r['latency_ms']} ms | {ok(r['category_ok'])} | {ok(r['citations_ok'])} | {ok(r['outcome_ok'])} | "
            f"{ok(r['supported_ok'])} |"
        )
    md += ["", "## Generated drafts / reasons", ""]
    for r in rows:
        text = r.get("draft_reply") or f"_(no draft)_ — reason: {r.get('reason') or r['notes']}"
        if "retry" in r["notes"]:
            text += f" _[{r['notes']}]_"
        md.append(f"* **{r['id']} {r['subject']}** — {text}")
    md_path = OUT_DIR / f"results_{mode}.md"
    md_path.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nWrote {csv_path.relative_to(ROOT)} and {md_path.relative_to(ROOT)}")
    return md_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=["mock", "groq"], default="mock")
    parser.add_argument("--delay", type=float, default=2.5, help="seconds between Groq calls (free plan)")
    args = parser.parse_args()
    run(args.mode, args.delay)
