"""Minimal web UI: run log, metrics and one-click guarded runs."""

from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .cost import CostModel
from .cortensor import CortensorClient, CortensorConfig
from .engine import GuardEngine
from .judge import Judge, MockJudge
from .mock_server import MockCortensorServer
from .receipts import latest_receipts, list_receipts, load_receipt
from .tasks import load_tasks

STATIC_DIR = Path(__file__).resolve().parent / "static"


class GuardWebApp:
    def __init__(
        self,
        *,
        mode: str = "mock",
        judge_provider: str = "mock",
        runs_dir: str = "runs",
        budget: float = 0.01,
    ) -> None:
        self.mode = mode
        self.judge_provider = judge_provider
        self.runs_dir = str(Path(runs_dir).resolve())
        self.budget = budget
        self.tasks = load_tasks()
        self.mock_server: MockCortensorServer | None = None
        self._lock = threading.Lock()
        if mode == "mock":
            self.mock_server = MockCortensorServer(tasks=self.tasks)
            self.mock_server.start()

    @property
    def endpoint(self) -> str:
        return self.mock_server.base_url if self.mock_server else "https://api.cortensor.app/v1"

    def close(self) -> None:
        if self.mock_server is not None:
            self.mock_server.stop()
            self.mock_server = None

    def judge(self) -> Judge:
        if self.judge_provider == "mock":
            return MockJudge()
        from .openminion_judge import OpenMinionJudge

        agent = {
            "openminion": "guard-judge",
            "ollama": "guard-judge-ollama",
        }.get(self.judge_provider, "guard-judge")
        return OpenMinionJudge(agent_id=agent)

    def run(self, task_id: str, scenario: str | None = None) -> dict[str, Any]:
        if task_id not in self.tasks:
            raise KeyError(f"unknown task {task_id!r}")
        config = CortensorConfig(
            mode=self.mode,
            base_url=self.endpoint if self.mode == "mock" else "",
            api_key=os.environ.get("CORTENSOR_API_KEY", ""),
            session_id=68,
        )
        with self._lock:
            engine = GuardEngine(
                CortensorClient(config),
                self.judge(),
                cost_model=CostModel(),
                runs_dir=self.runs_dir,
                budget_usd=self.budget,
            )
            receipt = engine.run(self.tasks[task_id], scenario=scenario)
        return receipt.to_dict()

    def metrics(self) -> dict[str, Any]:
        records = list_receipts(self.runs_dir, limit=500)
        total = len(records)
        success = sum(1 for item in records if item.get("status") == "success")
        escalated = sum(1 for item in records if item.get("escalated"))
        retried = sum(1 for item in records if int(item.get("attempts", 0)) > 1)
        cost = sum(float(item.get("cost_usd", 0.0)) for item in records)
        durations = [int(item.get("duration_ms", 0)) for item in records]
        return {
            "runs": total,
            "success": success,
            "success_rate": round(success / total, 3) if total else 0.0,
            "retried": retried,
            "escalated": escalated,
            "total_cost_usd": round(cost, 8),
            "avg_duration_ms": int(sum(durations) / len(durations)) if durations else 0,
            "mode": self.mode,
            "judge": self.judge_provider,
            "endpoint": self.endpoint,
        }


class _Handler(BaseHTTPRequestHandler):
    server_version = "CortensorGuardWeb/0.1"

    def log_message(self, *_args: object) -> None:
        return

    @property
    def app(self) -> GuardWebApp:
        return self.server.app  # type: ignore[attr-defined]

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in {"/", "/index.html"}:
            return self._static("index.html")
        if path == "/api/health":
            return self._json(
                200,
                {
                    "ok": True,
                    "mode": self.app.mode,
                    "judge": self.app.judge_provider,
                    "endpoint": self.app.endpoint,
                },
            )
        if path == "/api/tasks":
            return self._json(
                200,
                [
                    {
                        "id": task.id,
                        "title": task.title,
                        "mock_scenario": task.mock_scenario,
                        "primary_model": task.primary_model,
                        "escalation_model": task.escalation_model,
                        "tags": task.tags,
                    }
                    for task in self.app.tasks.values()
                ],
            )
        if path == "/api/metrics":
            return self._json(200, self.app.metrics())
        if path == "/api/receipts":
            return self._json(200, list_receipts(self.app.runs_dir, limit=100))
        if path.startswith("/api/receipts/"):
            receipt_id = path.rsplit("/", 1)[-1]
            try:
                return self._json(200, load_receipt(receipt_id, self.app.runs_dir))
            except FileNotFoundError:
                return self._json(404, {"error": "receipt not found"})
        if path == "/api/latest":
            return self._json(200, latest_receipts(self.app.runs_dir, limit=3))
        return self._json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path != "/api/run":
            return self._json(404, {"error": "not found"})
        payload = self._read_json()
        if payload is None:
            return self._json(400, {"error": "body must be JSON"})
        task_id = str(payload.get("task_id") or "").strip()
        scenario = payload.get("scenario")
        try:
            receipt = self.app.run(task_id, str(scenario) if scenario else None)
        except KeyError as exc:
            return self._json(404, {"error": str(exc)})
        return self._json(200, receipt)

    # ---------------------------------------------------------------- helpers
    def _static(self, name: str) -> None:
        path = (STATIC_DIR / name).resolve()
        if STATIC_DIR.resolve() not in path.parents or not path.exists():
            return self._json(404, {"error": "not found"})
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if length <= 0:
            return {}
        try:
            parsed = json.loads(self.rfile.read(length).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        return parsed if isinstance(parsed, dict) else None

    def _json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(
    *,
    host: str = "127.0.0.1",
    port: int = 8088,
    mode: str = "mock",
    judge_provider: str = "mock",
    runs_dir: str = "runs",
    budget: float = 0.01,
) -> int:
    app = GuardWebApp(
        mode=mode,
        judge_provider=judge_provider,
        runs_dir=runs_dir,
        budget=budget,
    )
    server = ThreadingHTTPServer((host, port), _Handler)
    server.app = app  # type: ignore[attr-defined]
    server.daemon_threads = True
    print(f"Cortensor Guard UI: http://{host}:{port}")
    print(f"  mode={mode} judge={judge_provider}")
    print(f"  mock endpoint: {app.endpoint}")
    print("Press Ctrl-C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping")
    finally:
        server.server_close()
        app.close()
    return 0


__all__ = ["GuardWebApp", "serve"]
