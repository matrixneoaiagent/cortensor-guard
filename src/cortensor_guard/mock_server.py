"""A faithful local mock of Cortensor's documented HTTP surfaces.

Why this exists: the hosted Cortensor gateway is reachable but requires a
Portal API key, and a direct router needs a `cortensord` node plus a
dashboard-created session. Neither is available in this environment. The mock
therefore implements the request shapes from the docs and the response
envelopes that OpenMinion's own Cortensor adapter consumes, so the same client
code can switch between mock and live with one flag.

It is explicitly a mock: every response carries ``router_pool: "mock"`` and
``X-Mock-Cortensor: true``.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from .models import TaskSpec
from .tasks import load_tasks

MODEL_ALIASES = ["oss-20b", "oss-120b", "gemma4", "qwen"]
ROUTER_MODELS = ["qwen3:8b-gpu", "gemma3:27b-gpu", "gpt-oss:20b-gpu"]
MOCK_KEY = "mock-key"
DEV_TOKEN = "default-dev-token"


class MockCortensorServer:
    """Threaded HTTP server implementing the Cortensor mock contract."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 0,
        *,
        tasks: dict[str, TaskSpec] | None = None,
    ) -> None:
        self._tasks = tasks or load_tasks()
        self._server = ThreadingHTTPServer((host, port), _Handler)
        self._server.daemon_threads = True
        self._server.allow_reuse_address = True
        self._server.guard_tasks = self._tasks  # type: ignore[attr-defined]
        self._thread: threading.Thread | None = None

    @property
    def host(self) -> str:
        return str(self._server.server_address[0])

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> str:
        if self._thread is None:
            self._thread = threading.Thread(
                target=self._server.serve_forever,
                name="cortensor-mock",
                daemon=True,
            )
            self._thread.start()
        return self.base_url

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def __enter__(self) -> "MockCortensorServer":
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()


class _Handler(BaseHTTPRequestHandler):
    server_version = "CortensorMock/0.1"

    def log_message(self, *_args: object) -> None:
        return

    # ------------------------------------------------------------------ HTTP
    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/health":
            return self._json(
                200,
                {
                    "status": "ok",
                    "service": "cortensor-api-gateway-mock",
                    "environment": "mock",
                    "maintenance_mode": "off",
                    "router_pools": ["mock"],
                    "models": [
                        {
                            "alias": alias,
                            "router_pool": "mock",
                            "routes": ["mock-route-1"],
                            "session_count": 1,
                            "capacity_state": "active_capacity",
                        }
                        for alias in MODEL_ALIASES
                    ],
                },
            )
        if path == "/public/stats/summary":
            return self._json(
                200,
                {
                    "generated_at": _now(),
                    "window": {"label": "Last 24 hours", "range": "24h"},
                    "status": {"state": "mock", "headline": "Mock router"},
                    "summary": {
                        "requests_total": 0,
                        "requests_completed": 0,
                        "requests_failed": 0,
                        "success_rate": 0,
                        "p50_latency_ms": 0,
                    },
                },
            )
        if path == "/api/v1/ping":
            return self._json(200, {"status": "ok", "service": "cortensor-router-mock"})
        if path == "/api/v1/about":
            return self._json(
                200,
                {
                    "name": "cortensor-router-mock",
                    "version": "0.1.0",
                    "docs": "https://docs-v2.cortensor.network/getting-started/web2-api-reference/",
                    "mock": True,
                },
            )
        if path == "/v1/models":
            if not self._authorized():
                return self._openai_error(401, "missing_api_key", "Bearer API key is required.")
            return self._json(
                200,
                {
                    "object": "list",
                    "data": [
                        {"id": model, "object": "model", "owned_by": "cortensor-mock"}
                        for model in [*MODEL_ALIASES, *ROUTER_MODELS]
                    ],
                },
            )
        if path == "/api/v1/info":
            if not self._authorized():
                return self._gateway_error(401, "missing_api_key", "Bearer API key is required.")
            return self._json(
                200,
                {
                    "service": "cortensor-router-mock",
                    "session_id": 68,
                    "mock": True,
                    "models": [*MODEL_ALIASES, *ROUTER_MODELS],
                },
            )
        if path == "/api/v1/status":
            if not self._authorized():
                return self._gateway_error(401, "missing_api_key", "Bearer API key is required.")
            return self._json(
                200,
                {
                    "status": "ok",
                    "session_id": 68,
                    "miners_connected": 3,
                    "mock": True,
                },
            )
        if path == "/api/v1/miners":
            if not self._authorized():
                return self._gateway_error(401, "missing_api_key", "Bearer API key is required.")
            return self._json(
                200,
                {
                    "miners": [
                        {"id": "mock-miner-1", "model": "qwen3:8b-gpu", "status": "ready"},
                        {"id": "mock-miner-2", "model": "gemma3:27b-gpu", "status": "ready"},
                    ]
                },
            )
        return self._json(404, {"error": {"code": "not_found", "message": path}})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        payload = self._read_json()
        if payload is None:
            return self._openai_error(400, "invalid_json", "Request body must be JSON.")

        if path == "/v1/chat/completions":
            if not self._authorized():
                return self._openai_error(401, "missing_api_key", "Bearer API key is required.")
            return self._chat_completion(payload, envelope=False)

        if path == "/v1/completions":
            if not self._authorized():
                return self._gateway_error(401, "missing_api_key", "Bearer API key is required.")
            return self._chat_completion(payload, envelope=True)

        if path.startswith("/api/v3/completions/") or path.startswith(
            "/api/v2/completions/"
        ):
            if not self._authorized():
                return self._gateway_error(401, "missing_api_key", "Bearer API key is required.")
            return self._router_completion(path, payload)

        if path in {"/api/v2/validate", "/api/v1/validate"}:
            if not self._authorized():
                return self._gateway_error(401, "missing_api_key", "Bearer API key is required.")
            return self._validate(payload)

        return self._json(404, {"error": {"code": "not_found", "message": path}})

    # ------------------------------------------------------------- endpoints
    def _chat_completion(self, payload: dict[str, Any], *, envelope: bool) -> None:
        prompt = _prompt_from_chat(payload)
        model = str(payload.get("model") or "oss-20b")
        text, index = self._scripted(prompt, model)
        usage = _usage(prompt, text)
        request_id = f"req_mock_{uuid.uuid4().hex[:12]}"
        choice = {
            "index": 0,
            "message": {"role": "assistant", "content": text},
            "finish_reason": "stop",
        }
        if envelope:
            body = {
                "request_id": request_id,
                "status": "ok",
                "model": model,
                "router_pool": "mock",
                "data": {
                    "choices": [choice],
                    "usage": usage,
                    "mock_attempt": index,
                },
                "error": None,
            }
        else:
            body = {
                "id": f"chatcmpl-mock-{uuid.uuid4().hex[:12]}",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": model,
                "choices": [choice],
                "usage": usage,
                "x_mock_cortensor": True,
            }
        self._json(200, body)

    def _router_completion(self, path: str, payload: dict[str, Any]) -> None:
        session_id = _session_id_from_path(path)
        prompt = str(payload.get("prompt") or _prompt_from_chat(payload))
        model = str(payload.get("model") or "qwen3:8b-gpu")
        text, index = self._scripted(prompt, model)
        usage = _usage(prompt, text)
        request_id = f"req_mock_{uuid.uuid4().hex[:12]}"
        choice = {
            "index": 0,
            "message": {"role": "assistant", "content": text},
            "finish_reason": "stop",
        }
        body = {
            "request_id": request_id,
            "status": "ok",
            "model": model,
            "router_pool": "mock",
            "session_id": session_id,
            "data": {
                "choices": [choice],
                "usage": usage,
                "task_id": f"mock-task-{uuid.uuid4().hex[:8]}",
                "mock_attempt": index,
            },
            # OpenMinion's direct-router adapter reads choices at the top level.
            "choices": [choice],
            "usage": usage,
            "x_mock_cortensor": True,
        }
        self._json(200, body)

    def _validate(self, payload: dict[str, Any]) -> None:
        claim = payload.get("claim") or {}
        output = str(claim.get("output") or "") if isinstance(claim, dict) else ""
        verdict = "VALID" if output.strip() else "NEEDS_SPEC"
        self._json(
            200,
            {
                "request_id": f"req_mock_{uuid.uuid4().hex[:12]}",
                "verdict": verdict,
                "confidence": 0.9 if verdict == "VALID" else 0.4,
                "reasons": ["mock validator: non-empty output"] if verdict == "VALID" else ["empty output"],
                "advice": "mock response; use the local deterministic validators for the real decision",
                "evidence": [{"source": "mock", "note": "not a network consensus result"}],
                "x_mock_cortensor": True,
            },
        )

    # ---------------------------------------------------------------- helpers
    def _scripted(self, prompt: str, model: str) -> tuple[str, int]:
        headers = self.headers
        scenario = (headers.get("X-Mock-Scenario") or "success").strip() or "success"
        try:
            index = max(1, int(headers.get("X-Mock-Attempt") or "1"))
        except ValueError:
            index = 1
        task = None
        task_id = (headers.get("X-Mock-Task") or "").strip()
        if task_id:
            task = self.server.guard_tasks.get(task_id)  # type: ignore[attr-defined]
        if task is None:
            task = _match_task(self.server.guard_tasks, prompt)  # type: ignore[attr-defined]
        candidates: list[str] = []
        if task is not None:
            candidates = list(task.mock.get(scenario) or [])
            if not candidates:
                candidates = list(task.mock.get("success") or [])
        if not candidates:
            candidates = [
                '{"status":"ok","note":"mock Cortensor response"}'
            ]
        selected = candidates[min(index - 1, len(candidates) - 1)]
        # A tiny delay makes latency metrics non-zero without slowing tests.
        time.sleep(0.005)
        return selected, index

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return False
        token = header.removeprefix("Bearer ").strip()
        return token in {MOCK_KEY, DEV_TOKEN}

    def _read_json(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        return parsed if isinstance(parsed, dict) else None

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Mock-Cortensor", "true")
        self.end_headers()
        self.wfile.write(body)

    def _openai_error(self, status: int, code: str, message: str) -> None:
        self._json(
            status,
            {"error": {"message": message, "type": "authentication_error", "code": code}},
        )

    def _gateway_error(self, status: int, code: str, message: str) -> None:
        self._json(
            status,
            {
                "request_id": f"gw-{uuid.uuid4().hex[:12]}",
                "status": "failed",
                "gateway_instance_id": "mock",
                "error": {"code": code, "message": message},
            },
        )


def _match_task(tasks: dict[str, TaskSpec], prompt: str) -> TaskSpec | None:
    best: TaskSpec | None = None
    best_len = 0
    for task in tasks.values():
        marker = task.id
        if marker in prompt and len(marker) > best_len:
            best = task
            best_len = len(marker)
    if best is not None:
        return best
    # Fall back to distinctive substrings from the prompt.
    for task in tasks.values():
        probe = task.prompt.split("\n", 1)[0][:60]
        if probe and probe in prompt:
            return task
    return None


def _prompt_from_chat(payload: dict[str, Any]) -> str:
    messages = payload.get("messages")
    if isinstance(messages, list):
        parts = []
        for message in messages:
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str):
                    parts.append(content)
        if parts:
            return "\n".join(parts)
    return str(payload.get("prompt") or "")


def _usage(prompt: str, text: str) -> dict[str, int]:
    prompt_tokens = max(1, len(prompt) // 4)
    completion_tokens = max(1, len(text) // 4)
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
    }


def _session_id_from_path(path: str) -> int:
    tail = path.rstrip("/").rsplit("/", 1)[-1]
    try:
        return int(tail)
    except ValueError:
        return 68


def _now() -> str:
    from .models import utc_now

    return utc_now()
