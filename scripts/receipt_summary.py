#!/usr/bin/env python3
"""Reduce `python -m cortensor_guard demo` JSON Lines to a readable trace.

Every value printed here is copied from the receipt that the demo just wrote;
nothing is recomputed or invented. Used by the demo video and by anyone who
wants the evidence without 700 lines of JSON.

Usage:
    python -m cortensor_guard demo | python3 scripts/receipt_summary.py
    python3 scripts/receipt_summary.py --receipt runs/<id>.json
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any


def fmt_cost(value: float) -> str:
    if not value:
        return "$0"
    return "$" + f"{value:.8f}".rstrip("0")


def attempts_trace(receipt: dict[str, Any]) -> str:
    parts = []
    for attempt in receipt.get("attempts") or []:
        validation = attempt.get("validation") or {}
        mark = "ok" if validation.get("passed") else "fail"
        parts.append(f"#{attempt.get('number')} {attempt.get('model')} {mark}")
    return " -> ".join(parts) or "(no attempts)"


def print_receipt(label: str, receipt: dict[str, Any]) -> None:
    print(f"scenario={label}  task={receipt.get('task_id')}  mode={receipt.get('mode')}")
    print(
        f"  status={receipt.get('status')}  attempts={len(receipt.get('attempts') or [])}  "
        f"recovered_by={receipt.get('recovered_by') or 'none'}  "
        f"final_model={receipt.get('final_model') or '-'}"
    )
    print(f"  trace={attempts_trace(receipt)}")
    for attempt in receipt.get("attempts") or []:
        validation = attempt.get("validation") or {}
        if validation.get("passed"):
            continue
        errors = "; ".join(validation.get("errors") or []) or "unknown"
        print(f"    attempt {attempt.get('number')} rejected: {errors}")
    print(
        f"  tokens={receipt.get('total_tokens', 0)}  "
        f"latency={receipt.get('duration_ms')}ms  est_cost={fmt_cost(receipt.get('total_cost_usd', 0))}"
    )
    attempts = receipt.get("attempts") or []
    if attempts:
        judge = attempts[-1].get("judge") or {}
        print(
            f"  judge={receipt.get('judge_provider')} status={judge.get('status')} "
            f"provider={judge.get('provider')}"
        )
    if receipt.get("error"):
        print(f"  error={receipt.get('error')}")
    print(f"  receipt={receipt.get('receipt_id')}")
    print(f"  hash={receipt.get('receipt_hash')}")
    print()


def print_openminion(path: str) -> int:
    with open(path, encoding="utf-8") as handle:
        receipt = json.load(handle)
    block = receipt.get("openminion") or {}
    attempts = receipt.get("attempts") or []
    judge = (attempts[-1].get("judge") if attempts else {}) or {}
    diagnostics = judge.get("diagnostics") or {}
    stats = block.get("stats") or diagnostics.get("stats") or {}
    print(f"receipt={receipt.get('receipt_id')}  status={receipt.get('status')}")
    print(f"  openminion={block.get('openminion_version')}  agent={block.get('agent_id')}")
    print(f"  session={block.get('session_id')}")
    print(f"  run_id={block.get('run_id')}  run_state={block.get('run_state')}")
    print(
        f"  llm_calls={stats.get('llm_calls')}  tool_calls={stats.get('tool_calls')}  "
        f"openminion_ms={stats.get('duration_ms')}"
    )
    print(
        f"  tools={(block.get('tools') or [])}  forced={block.get('tool_forced')}  "
        f"semantic_stage={block.get('semantic_stage')}"
    )
    print(
        f"  judge provider={judge.get('provider')} status={judge.get('status')} "
        f"latency_ms={judge.get('latency_ms')}"
    )
    print(f"  run_duration_ms={receipt.get('duration_ms')}  judge_provider={receipt.get('judge_provider')}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", help="print the OpenMinion block of one saved receipt")
    args = parser.parse_args()
    if args.receipt:
        return print_openminion(args.receipt)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        envelope = json.loads(line)
        if envelope.get("receipt"):
            print_receipt(envelope.get("scenario", "?"), envelope["receipt"])
            continue
        # The last envelope is the mock/live switch.
        mock = envelope.get("mock") or {}
        live = envelope.get("live") or {}
        receipt = live.get("receipt") or {}
        print(f"scenario={envelope.get('scenario')}")
        print(f"  mock={mock.get('mode')} endpoint={mock.get('endpoint')}")
        print(
            f"  live={live.get('mode')} endpoint={live.get('endpoint')} "
            f"has_api_key={str(live.get('has_api_key')).lower()} called={str(live.get('called')).lower()}"
        )
        print(f"  live_status={receipt.get('status')}  detail={receipt.get('error') or '-'}")
        print(f"  receipt={receipt.get('receipt_id')}  hash={receipt.get('receipt_hash')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
