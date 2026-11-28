from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _env(**overrides):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    env.pop("CORTENSOR_API_KEY", None)
    env.pop("GUARD_MODE", None)
    env.pop("GUARD_JUDGE", None)
    env.update(overrides)
    return env


def _run(*args, **env_overrides):
    return subprocess.run(
        [sys.executable, "-m", "cortensor_guard", *args],
        cwd=ROOT,
        env=_env(**env_overrides),
        text=True,
        capture_output=True,
        timeout=120,
    )


def test_demo_prints_four_receipts(tmp_path):
    result = _run("demo", "--judge", "mock", "--no-save", "--runs-dir", str(tmp_path))
    assert result.returncode == 0, result.stderr
    lines = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    assert [line["scenario"] for line in lines] == [
        "success",
        "retry",
        "escalation",
        "mock_vs_live",
    ]
    success, retry, escalation, switch = lines
    assert success["receipt"]["status"] == "success"
    assert len(success["receipt"]["attempts"]) == 1
    assert retry["receipt"]["recovered_by"] == "retry"
    assert len(retry["receipt"]["attempts"]) == 2
    assert escalation["receipt"]["escalated"] is True
    assert escalation["receipt"]["recovered_by"] == "escalation"
    assert escalation["receipt"]["final_model"] == "gemma3:27b-gpu"
    assert switch["live"]["called"] is False
    assert switch["live"]["has_api_key"] is False
    assert switch["live"]["receipt"]["status"] == "blocked"
    assert "CORTENSOR_API_KEY" in switch["live"]["receipt"]["error"]


def test_demo_saves_receipts(tmp_path):
    result = _run("demo", "--judge", "mock", "--runs-dir", str(tmp_path))
    assert result.returncode == 0, result.stderr
    files = list(tmp_path.glob("rcpt_*.json"))
    assert len(files) == 4
    assert (tmp_path / "receipts.jsonl").exists()


def test_live_mode_without_key_returns_blocked(tmp_path):
    result = _run(
        "run",
        "--task",
        "invoice-extract",
        "--mode",
        "portal",
        "--judge",
        "mock",
        "--no-save",
        "--runs-dir",
        str(tmp_path),
    )
    assert result.returncode == 2
    receipt = json.loads(result.stdout)
    assert receipt["status"] == "blocked"
    assert "CORTENSOR_API_KEY" in receipt["error"]


def test_list_tasks_json():
    result = _run("list-tasks", "--json")
    assert result.returncode == 0, result.stderr
    tasks = json.loads(result.stdout)
    assert {task["id"] for task in tasks} == {
        "invoice-extract",
        "support-triage",
        "refund-math",
    }


def test_doctor_offline_core_checks():
    result = _run("doctor", "--offline")
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    checks = {check["name"]: check for check in payload["checks"]}
    assert checks["python"]["ok"] is True
    assert checks["mock_contract"]["ok"] is True
