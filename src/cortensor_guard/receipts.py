"""Receipt storage helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def runs_dir(path: str | Path | None = None) -> Path:
    import os

    return Path(path or os.environ.get("GUARD_RUNS_DIR", "runs")).resolve()


def list_receipts(directory: str | Path | None = None, limit: int = 100) -> list[dict[str, Any]]:
    root = runs_dir(directory)
    log_path = root / "receipts.jsonl"
    if not log_path.exists():
        return []
    lines = log_path.read_text(encoding="utf-8").splitlines()
    records: list[dict[str, Any]] = []
    for line in reversed(lines):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
        if len(records) >= limit:
            break
    return records


def load_receipt(receipt_id: str, directory: str | Path | None = None) -> dict[str, Any]:
    root = runs_dir(directory)
    path = root / f"{receipt_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"receipt not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def latest_receipts(directory: str | Path | None = None, limit: int = 5) -> list[dict[str, Any]]:
    records = list_receipts(directory, limit=limit)
    full: list[dict[str, Any]] = []
    for record in records:
        try:
            full.append(load_receipt(str(record["receipt_id"]), directory))
        except (FileNotFoundError, KeyError, json.JSONDecodeError):
            continue
    return full
