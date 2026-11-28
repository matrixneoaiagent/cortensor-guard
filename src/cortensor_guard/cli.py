"""Command line interface for Cortensor Guard."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from . import __version__
from .cost import CostModel
from .cortensor import CortensorClient, CortensorConfig, config_from_env
from .engine import GuardEngine
from .judge import Judge, MockJudge, UnavailableJudge
from .mock_server import MockCortensorServer
from .models import Receipt, TaskSpec
from .receipts import list_receipts, load_receipt
from .tasks import load_task, load_tasks


# ---------------------------------------------------------------------- helpers
def build_judge(provider: str) -> Judge:
    provider = provider.strip().lower()
    if provider in {"mock", "none", "off"}:
        return MockJudge()
    if provider in {"openminion", "pollinations", "real"}:
        from .openminion_judge import OpenMinionJudge

        return OpenMinionJudge(agent_id=os.environ.get("OPENMINION_AGENT_ID", "guard-judge"))
    if provider == "ollama":
        from .openminion_judge import OpenMinionJudge

        return OpenMinionJudge(
            agent_id="guard-judge-ollama", timeout_seconds=300, force_tool=False
        )
    if provider in {"cortensor-portal", "portal"}:
        from .openminion_judge import OpenMinionJudge

        return OpenMinionJudge(
            agent_id="guard-judge-cortensor", timeout_seconds=480, force_tool=False
        )
    if provider in {"cortensor-router", "router"}:
        from .openminion_judge import OpenMinionJudge

        return OpenMinionJudge(
            agent_id="guard-judge-router", timeout_seconds=300, force_tool=False
        )
    raise SystemExit(
        f"unknown judge provider {provider!r}; expected mock, openminion, ollama, "
        "cortensor-portal or cortensor-router"
    )


@contextmanager
def mock_client_if_needed(
    config: CortensorConfig,
) -> Iterator[tuple[CortensorClient, MockCortensorServer | None]]:
    server: MockCortensorServer | None = None
    if config.mode == "mock" and not config.base_url:
        server = MockCortensorServer()
        config.base_url = server.start()
    try:
        yield CortensorClient(config), server
    finally:
        if server is not None:
            server.stop()


def _print_receipt(receipt: Receipt, *, compact: bool) -> None:
    payload = receipt.to_dict()
    if compact:
        print(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
    else:
        print(json.dumps(payload, indent=2, ensure_ascii=False))


def _exit_code(receipt: Receipt) -> int:
    if receipt.status == "success":
        return 0
    if receipt.status in {"blocked", "budget_exceeded"}:
        return 2
    return 1


def _engine(
    client: CortensorClient,
    judge: Judge,
    *,
    budget: float,
    runs_dir: str,
    require_judge: bool,
) -> GuardEngine:
    return GuardEngine(
        client,
        judge,
        cost_model=CostModel(),
        runs_dir=runs_dir,
        budget_usd=budget,
        require_judge=require_judge,
    )


# ---------------------------------------------------------------------- commands
def cmd_run(args: argparse.Namespace) -> int:
    task = load_task(args.task, _tasks_dir(args))
    config = config_from_env(args.mode)
    if args.base_url:
        config.base_url = args.base_url
    if args.model:
        config.model = args.model
    if args.escalation_model:
        config.escalation_model = args.escalation_model
    if args.session_id is not None:
        config.session_id = args.session_id
    if config.mode != "mock":
        # Task fixtures use direct-router model names. Portal uses aliases
        # such as oss-20b / oss-120b, so live runs take the configured names.
        task.primary_model = config.model
        task.escalation_model = config.escalation_model
    else:
        if args.model:
            task.primary_model = args.model
        if args.escalation_model:
            task.escalation_model = args.escalation_model
    judge = build_judge(args.judge)
    with mock_client_if_needed(config) as (client, _server):
        engine = _engine(
            client,
            judge,
            budget=args.budget,
            runs_dir=args.runs_dir,
            require_judge=args.require_judge,
        )
        receipt = engine.run(
            task,
            scenario=args.scenario,
            save=not args.no_save,
        )
    _print_receipt(receipt, compact=args.compact)
    return _exit_code(receipt)


def cmd_demo(args: argparse.Namespace) -> int:
    tasks = load_tasks(_tasks_dir(args))
    scenarios = [
        ("success", "invoice-extract", "success"),
        ("retry", "support-triage", "retry"),
        ("escalation", "refund-math", "escalate"),
    ]
    judge = build_judge(args.judge)
    output_lines: list[str] = []

    server = MockCortensorServer(tasks=tasks)
    server.start()
    try:
        config = CortensorConfig(
            mode="mock",
            base_url=server.base_url,
            session_id=68,
            model="oss-20b",
            escalation_model="oss-120b",
        )
        engine = _engine(
            CortensorClient(config),
            judge,
            budget=args.budget,
            runs_dir=args.runs_dir,
            require_judge=args.require_judge,
        )
        for label, task_id, scenario in scenarios:
            task = tasks[task_id]
            receipt = engine.run(task, scenario=scenario, save=not args.no_save)
            envelope = {
                "scenario": label,
                "task_id": task_id,
                "mock_scenario": scenario,
                "receipt": receipt.to_dict(),
            }
            output_lines.append(
                json.dumps(envelope, separators=(",", ":"), ensure_ascii=False)
                if not args.pretty
                else json.dumps(envelope, indent=2, ensure_ascii=False)
            )
    finally:
        server.stop()

    # Mock vs live switch: show the live configuration and a fail-closed
    # receipt when credentials are absent. Never spend by default.
    live_config = config_from_env("portal")
    live_info: dict[str, Any] = {
        "scenario": "mock_vs_live",
        "mock": {
            "mode": "mock",
            "endpoint": "local MockCortensorServer",
            "contract": "Cortensor router / Portal shapes from docs",
        },
        "live": {
            "mode": "portal",
            "endpoint": live_config.resolved_base_url(),
            "has_api_key": bool(live_config.resolved_key()),
            "called": False,
        },
    }
    if args.live_demo:
        with mock_client_if_needed(live_config) as (client, _server):
            engine = _engine(
                client,
                build_judge(args.judge),
                budget=args.budget,
                runs_dir=args.runs_dir,
                require_judge=args.require_judge,
            )
            blocked = engine.run(
                tasks["invoice-extract"], scenario="success", save=not args.no_save
            )
            live_info["live"]["called"] = True
            live_info["live"]["receipt"] = blocked.to_dict()
            live_info["live"]["status"] = blocked.status
    elif not live_config.resolved_key():
        # Fail closed without touching the network: this is a real receipt
        # proving the live path refuses to invent a result without credentials.
        engine = _engine(
            CortensorClient(live_config),
            build_judge(args.judge),
            budget=args.budget,
            runs_dir=args.runs_dir,
            require_judge=args.require_judge,
        )
        blocked = engine.run(
            tasks["invoice-extract"], scenario="success", save=not args.no_save
        )
        live_info["live"]["receipt"] = blocked.to_dict()
        live_info["live"]["status"] = blocked.status
    else:
        live_info["live"]["status"] = "configured (not called; pass --live-demo)"
    output_lines.append(
        json.dumps(live_info, separators=(",", ":"), ensure_ascii=False)
        if not args.pretty
        else json.dumps(live_info, indent=2, ensure_ascii=False)
    )

    print("\n".join(output_lines))
    failures = 0
    for line in output_lines:
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        receipt = parsed.get("receipt")
        if receipt and receipt.get("status") != "success":
            failures += 1
    return 1 if failures else 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .web import serve

    return serve(
        host=args.host,
        port=args.port,
        mode=args.mode,
        judge_provider=args.judge,
        runs_dir=args.runs_dir,
        budget=args.budget,
    )


def cmd_mock_server(args: argparse.Namespace) -> int:
    server = MockCortensorServer(host=args.host, port=args.port)
    url = server.start()
    print(f"mock Cortensor listening on {url}")
    print("  GET  /health")
    print("  GET  /api/v1/ping")
    print("  GET  /v1/models            (Authorization: Bearer mock-key)")
    print("  POST /v1/chat/completions  (Authorization: Bearer mock-key)")
    print("  POST /v1/completions       (Authorization: Bearer mock-key)")
    print("  POST /api/v3/completions/68 (Authorization: Bearer mock-key)")
    print("  POST /api/v2/validate      (Authorization: Bearer mock-key)")
    print("Press Ctrl-C to stop.")
    try:
        while True:
            import time

            time.sleep(3600)
    except KeyboardInterrupt:
        print("\nstopping")
    finally:
        server.stop()
    return 0


def cmd_list_tasks(args: argparse.Namespace) -> int:
    tasks = load_tasks(_tasks_dir(args))
    if args.json:
        print(
            json.dumps(
                [
                    {
                        "id": task.id,
                        "title": task.title,
                        "mock_scenario": task.mock_scenario,
                        "primary_model": task.primary_model,
                        "escalation_model": task.escalation_model,
                    }
                    for task in tasks.values()
                ],
                indent=2,
            )
        )
        return 0
    for task in tasks.values():
        print(f"{task.id:22} {task.title}")
        print(
            f"{'':22} primary={task.primary_model} "
            f"escalation={task.escalation_model} scenario={task.mock_scenario}"
        )
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail})

    add("python", sys.version_info >= (3, 12), sys.version.split()[0])
    add("cortensor_guard", True, __version__)
    try:
        import openminion

        add(
            "openminion",
            str(getattr(openminion, "__version__", "")) == "0.1.24",
            str(getattr(openminion, "__version__", "unknown")),
        )
    except Exception as exc:  # noqa: BLE001
        add("openminion", False, f"import failed: {exc}")

    config_path = Path(os.environ.get("OPENMINION_CONFIG", ".openminion/agents.json"))
    add(
        "openminion_config",
        config_path.exists(),
        str(config_path.resolve()) if config_path.exists() else f"missing: {config_path}",
    )
    add(
        "cortensor_api_key",
        bool(os.environ.get("CORTENSOR_API_KEY")),
        "set" if os.environ.get("CORTENSOR_API_KEY") else "not set (mock mode only)",
    )

    if not args.offline:
        try:
            gateway = _http_json("https://api.cortensor.app/health", timeout=10)
            add(
                "cortensor_gateway_health",
                gateway.get("status") == "ok",
                f"status={gateway.get('status')} pools={gateway.get('router_pools')}",
            )
        except Exception as exc:  # noqa: BLE001
            add("cortensor_gateway_health", False, f"unreachable: {exc}")

        try:
            ollama = _http_json("http://127.0.0.1:11434/api/tags", timeout=3)
            models = [item.get("name") for item in ollama.get("models", [])]
            add("ollama", True, f"models={models[:5]}")
        except Exception as exc:  # noqa: BLE001
            add("ollama", False, f"not reachable: {exc}")
    else:
        add("network", True, "skipped (--offline)")

    # Mock contract self-test: no network, always runnable.
    try:
        with MockCortensorServer() as server:
            health = _http_json(f"{server.base_url}/health", timeout=3)
            models = _http_json(
                f"{server.base_url}/v1/models",
                timeout=3,
                headers={"Authorization": "Bearer mock-key"},
            )
            add(
                "mock_contract",
                health.get("status") == "ok" and bool(models.get("data")),
                f"{server.base_url} models={len(models.get('data', []))}",
            )
    except Exception as exc:  # noqa: BLE001
        add("mock_contract", False, f"failed: {exc}")

    core_ok = all(
        check["ok"]
        for check in checks
        if check["name"] in {"python", "cortensor_guard", "openminion", "mock_contract"}
    )
    payload = {"ok": core_ok, "checks": checks, "offline": bool(args.offline)}
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0 if core_ok else 1


def cmd_replay(args: argparse.Namespace) -> int:
    receipt = load_receipt(args.receipt_id, args.runs_dir)
    print(json.dumps(receipt, indent=2, ensure_ascii=False))
    return 0 if receipt.get("status") == "success" else 1


def cmd_receipts(args: argparse.Namespace) -> int:
    records = list_receipts(args.runs_dir, limit=args.limit)
    print(json.dumps(records, indent=2, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------------- parser
def _tasks_dir(args: argparse.Namespace) -> str | None:
    return getattr(args, "tasks_dir", None)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cortensor-guard",
        description=(
            "Verifiable inference routing for Cortensor: deterministic "
            "validation, retry, escalation and auditable receipts."
        ),
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run one guarded task")
    run.add_argument("--task", required=True)
    run.add_argument(
        "--mode",
        default=os.environ.get("GUARD_MODE", "mock"),
        choices=["mock", "portal", "router", "live"],
    )
    run.add_argument(
        "--judge",
        default=os.environ.get("GUARD_JUDGE", "mock"),
        choices=[
            "mock",
            "openminion",
            "ollama",
            "cortensor-portal",
            "cortensor-router",
        ],
    )
    run.add_argument("--scenario", default=None)
    run.add_argument("--budget", type=float, default=float(os.environ.get("GUARD_BUDGET_USD", "0.01")))
    run.add_argument("--runs-dir", default=os.environ.get("GUARD_RUNS_DIR", "runs"))
    run.add_argument("--tasks-dir", default=os.environ.get("GUARD_TASKS_DIR"))
    run.add_argument("--base-url", default=None)
    run.add_argument("--model", default=None)
    run.add_argument("--escalation-model", default=None)
    run.add_argument("--session-id", type=int, default=None)
    run.add_argument("--require-judge", action="store_true")
    run.add_argument("--no-save", action="store_true")
    run.add_argument("--compact", action="store_true")
    run.set_defaults(func=cmd_run)

    demo = sub.add_parser("demo", help="run success, retry, escalation and mock/live switch")
    demo.add_argument(
        "--judge",
        default=os.environ.get("GUARD_JUDGE", "mock"),
        choices=[
            "mock",
            "openminion",
            "ollama",
            "cortensor-portal",
            "cortensor-router",
        ],
    )
    demo.add_argument("--budget", type=float, default=float(os.environ.get("GUARD_BUDGET_USD", "0.01")))
    demo.add_argument("--runs-dir", default=os.environ.get("GUARD_RUNS_DIR", "runs"))
    demo.add_argument("--tasks-dir", default=os.environ.get("GUARD_TASKS_DIR"))
    demo.add_argument("--live-demo", action="store_true", help="actually call the live Portal endpoint")
    demo.add_argument("--require-judge", action="store_true")
    demo.add_argument("--no-save", action="store_true")
    demo.add_argument("--pretty", action="store_true")
    demo.set_defaults(func=cmd_demo)

    serve = sub.add_parser("serve", help="serve the run-log web UI")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8088)
    serve.add_argument("--mode", default="mock", choices=["mock"])
    serve.add_argument(
        "--judge",
        default=os.environ.get("GUARD_JUDGE", "mock"),
        choices=["mock", "openminion", "ollama"],
    )
    serve.add_argument("--runs-dir", default=os.environ.get("GUARD_RUNS_DIR", "runs"))
    serve.add_argument("--budget", type=float, default=float(os.environ.get("GUARD_BUDGET_USD", "0.01")))
    serve.set_defaults(func=cmd_serve)

    mock = sub.add_parser("mock-server", help="run the mock Cortensor HTTP server")
    mock.add_argument("--host", default="127.0.0.1")
    mock.add_argument("--port", type=int, default=5010)
    mock.set_defaults(func=cmd_mock_server)

    tasks = sub.add_parser("list-tasks", help="list task fixtures")
    tasks.add_argument("--tasks-dir", default=os.environ.get("GUARD_TASKS_DIR"))
    tasks.add_argument("--json", action="store_true")
    tasks.set_defaults(func=cmd_list_tasks)

    doctor = sub.add_parser("doctor", help="check Python, OpenMinion, Cortensor and mock")
    doctor.add_argument("--offline", action="store_true")
    doctor.add_argument("--json", action="store_true", help="print JSON (the default)")
    doctor.set_defaults(func=cmd_doctor)

    replay = sub.add_parser("replay", help="print a saved receipt")
    replay.add_argument("receipt_id")
    replay.add_argument("--runs-dir", default=os.environ.get("GUARD_RUNS_DIR", "runs"))
    replay.set_defaults(func=cmd_replay)

    receipts = sub.add_parser("receipts", help="list recent receipts")
    receipts.add_argument("--runs-dir", default=os.environ.get("GUARD_RUNS_DIR", "runs"))
    receipts.add_argument("--limit", type=int, default=20)
    receipts.set_defaults(func=cmd_receipts)

    return parser


def _http_json(
    url: str, *, timeout: int = 10, headers: dict[str, str] | None = None
) -> dict[str, Any]:
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", **(headers or {})}, method="GET"
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raw = exc.read()
    parsed = json.loads(raw.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"non-object JSON from {url}")
    return parsed


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        return 0
    except (FileNotFoundError, KeyError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
