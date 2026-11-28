from __future__ import annotations

from pathlib import Path

from cortensor_guard.web import GuardWebApp


def test_web_app_runs_task_and_reports_metrics(tmp_path: Path):
    app = GuardWebApp(mode="mock", judge_provider="mock", runs_dir=str(tmp_path))
    try:
        receipt = app.run("invoice-extract", "success")
        assert receipt["status"] == "success"
        assert receipt["mode"] == "mock"
        metrics = app.metrics()
        assert metrics["runs"] == 1
        assert metrics["success"] == 1
        assert metrics["success_rate"] == 1.0
        assert metrics["total_cost_usd"] > 0
        assert metrics["judge"] == "mock"
        assert metrics["endpoint"].startswith("http://127.0.0.1:")
    finally:
        app.close()
