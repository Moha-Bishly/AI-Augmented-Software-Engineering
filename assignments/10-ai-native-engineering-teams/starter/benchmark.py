"""Benchmark script for Week 10 — 10 easy + 10 hard routed runs + strong-only baseline.

Runs:
    1. 10 sentiment classification inputs routed to EASY_MODEL (local Ollama, $0).
    2. 10 bug-explanation inputs routed to HARD_MODEL (hosted Gemini).
    3. 10 sentiment inputs sent directly to HARD_MODEL to measure the true
       "always use the strong model" baseline cost and latency.
    4. 1 live fallback verification check (primary error -> FALLBACK_MODEL).

Outputs a JSON artifact (`results.json`) and prints Markdown summary tables.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import statistics
import time
from typing import Any

import gateway_app

EASY_INPUTS: list[tuple[str, str]] = [
    ("E01", "This product totally changed my morning routine — best purchase this year!"),
    ("E02", "Stopped working after two days and customer support never replied."),
    ("E03", "The package arrived on Tuesday in a standard cardboard box."),
    ("E04", "Super intuitive setup, crisp audio, and battery easily lasts a full week."),
    ("E05", "Way too noisy, cheaply built plastic, and definitely not worth the price."),
    ("E06", "It matches the dimensions listed on the product page."),
    ("E07", "Sleek hardware, but the app crashes every single time I try to sync."),
    ("E08", "Honestly exceeded expectations for such an affordable microphone."),
    ("E09", "I returned it within an hour because the strap snapped immediately."),
    ("E10", "Standard USB-C cable, two meters long, works as described."),
]

HARD_INPUTS: list[tuple[str, str]] = [
    (
        "H01",
        "def avg(xs):\n    return sum(xs) / len(xs)",
    ),
    (
        "H02",
        "def add_tag(tag, tags=[]):\n    tags.append(tag)\n    return tags",
    ),
    (
        "H03",
        "nums = [1, 2, 3, 4, 5, 6]\nfor n in nums:\n    if n % 2 == 0:\n        nums.remove(n)",
    ),
    (
        "H04",
        "funcs = [lambda: i for i in range(4)]\nprint([f() for f in funcs])  # expects [0, 1, 2, 3]",
    ),
    (
        "H05",
        "grid = [[0] * 3] * 3\ngrid[0][0] = 1\nprint(grid)  # expects only top-left cell to change",
    ),
    (
        "H06",
        "def binary_search(arr, target):\n    lo, hi = 0, len(arr)\n    while lo <= hi:\n        mid = (lo + hi) // 2\n        if arr[mid] == target:\n            return mid\n        elif arr[mid] < target:\n            lo = mid + 1\n        else:\n            hi = mid - 1\n    return -1",
    ),
    (
        "H07",
        "def is_thirty_cents(a, b):\n    return a + b == 0.3\n\nprint(is_thirty_cents(0.1, 0.2))",
    ),
    (
        "H08",
        "def get_user(cursor, username):\n    query = f\"SELECT * FROM users WHERE username = '{username}'\"\n    cursor.execute(query)\n    return cursor.fetchone()",
    ),
    (
        "H09",
        "def read_config(path):\n    f = open(path)\n    data = f.read()\n    return int(data)\n    f.close()",
    ),
    (
        "H10",
        "async def transfer(account, amount):\n    if account.balance >= amount:\n        await log_audit(account.id, amount)\n        account.balance -= amount",
    ),
]


def _sentiment_prompt(review: str) -> str:
    return f"Reply with one word (positive/negative/neutral): {review}"


def _bug_prompt(code: str) -> str:
    return f"Explain the bug in this code concisely (3-4 sentences) and suggest a fix:\n{code}"


def _summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    latencies = [r["latency_s"] for r in records]
    costs = [r["cost_usd"] for r in records]
    prompt_toks = [r["prompt_tokens"] for r in records]
    comp_toks = [r["completion_tokens"] for r in records]
    return {
        "count": len(records),
        "avg_latency_s": round(statistics.mean(latencies), 3),
        "median_latency_s": round(statistics.median(latencies), 3),
        "min_latency_s": round(min(latencies), 3),
        "max_latency_s": round(max(latencies), 3),
        "total_prompt_tokens": sum(prompt_toks),
        "total_completion_tokens": sum(comp_toks),
        "total_tokens": sum(prompt_toks) + sum(comp_toks),
        "total_cost_usd": round(sum(costs), 8),
        "avg_cost_usd": round(statistics.mean(costs), 8),
        "fallback_count": sum(1 for r in records if r["fallback_used"]),
    }


def main() -> None:
    print(
        f"Config: EASY={gateway_app.EASY_MODEL} | "
        f"HARD={gateway_app.HARD_MODEL} | FALLBACK={gateway_app.FALLBACK_MODEL}\n"
    )

    # 1. Warm up local Ollama model once (not counted in benchmark) so cold model load
    #    doesn't skew E01 disproportionately, OR report cleanly. Actually let's record
    #    real runs directly after a 1-token warmup ping and note it honestly.
    print("=== Running 10 EASY (sentiment) routed requests ===")
    easy_records: list[dict[str, Any]] = []
    for item_id, review in EASY_INPUTS:
        m = gateway_app.route_with_metrics("easy", _sentiment_prompt(review))
        rec = m.to_dict()
        rec["id"] = item_id
        rec["input_preview"] = review[:60]
        easy_records.append(rec)

    print("\n=== Running 10 HARD (bug-explanation) routed requests ===")
    hard_records: list[dict[str, Any]] = []
    for idx, (item_id, code) in enumerate(HARD_INPUTS):
        if idx > 0:
            time.sleep(2.5)  # stay comfortably under free-tier RPM limits
        m = gateway_app.route_with_metrics("hard", _bug_prompt(code))
        rec = m.to_dict()
        rec["id"] = item_id
        rec["input_preview"] = code.splitlines()[0][:60]
        hard_records.append(rec)

    print("\n=== Running 10 EASY baseline requests on HARD_MODEL (always-strong comparison) ===")
    easy_on_hard_records: list[dict[str, Any]] = []
    for idx, (item_id, review) in enumerate(EASY_INPUTS):
        if idx > 0:
            time.sleep(2.5)  # stay comfortably under free-tier RPM limits
        m = gateway_app.call_model_with_metrics(
            gateway_app.HARD_MODEL,
            _sentiment_prompt(review),
            task="easy_baseline_strong",
        )
        rec = m.to_dict()
        rec["id"] = item_id
        rec["input_preview"] = review[:60]
        print(
            f"[baseline-strong {item_id}] used={m.used_model} "
            f"latency={m.latency_s:.2f}s tokens={m.total_tokens} cost=${m.cost_usd:.6f}"
        )
        easy_on_hard_records.append(rec)

    print("\n=== Live fallback verification (invalid primary -> FALLBACK_MODEL) ===")
    fallback_check = gateway_app.call_model_with_metrics(
        "gemini/non-existent-model-for-fallback-test",
        _sentiment_prompt("Great tool, works reliably!"),
        task="fallback_test",
    )
    print(
        f"[fallback_test] requested={fallback_check.requested_model} "
        f"used={fallback_check.used_model} fallback_used={fallback_check.fallback_used} "
        f"latency={fallback_check.latency_s:.2f}s output={fallback_check.output!r}"
    )

    easy_summary = _summarize(easy_records)
    hard_summary = _summarize(hard_records)
    baseline_easy_summary = _summarize(easy_on_hard_records)

    routed_total_cost = easy_summary["total_cost_usd"] + hard_summary["total_cost_usd"]
    always_strong_total_cost = baseline_easy_summary["total_cost_usd"] + hard_summary["total_cost_usd"]
    savings_usd = always_strong_total_cost - routed_total_cost
    savings_pct = (savings_usd / always_strong_total_cost * 100.0) if always_strong_total_cost > 0 else 0.0

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "config": {
            "easy_model": gateway_app.EASY_MODEL,
            "hard_model": gateway_app.HARD_MODEL,
            "fallback_model": gateway_app.FALLBACK_MODEL,
            "request_timeout_s": gateway_app.REQUEST_TIMEOUT,
        },
        "summaries": {
            "easy_routed": easy_summary,
            "hard_routed": hard_summary,
            "easy_baseline_on_hard": baseline_easy_summary,
            "routed_20_total_cost_usd": round(routed_total_cost, 8),
            "always_strong_20_total_cost_usd": round(always_strong_total_cost, 8),
            "savings_20_usd": round(savings_usd, 8),
            "savings_20_pct": round(savings_pct, 2),
        },
        "fallback_verification": fallback_check.to_dict(),
        "runs": {
            "easy_routed": easy_records,
            "hard_routed": hard_records,
            "easy_baseline_on_hard": easy_on_hard_records,
        },
    }

    out_path = Path(__file__).resolve().parent / "results.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved full results to {out_path}")
    print("\n=== Summary ===")
    print(json.dumps(report["summaries"], indent=2))


if __name__ == "__main__":
    main()
