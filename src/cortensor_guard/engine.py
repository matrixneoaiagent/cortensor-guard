"""The guarded inference engine.

Flow:

    task -> Cortensor attempt -> deterministic validator
         -> optional semantic judge
         -> pass: receipt
         -> fail: repair prompt, retry
         -> primary exhausted: escalate to a stronger model
         -> budget/credentials exhausted: honest blocked/failed receipt

The engine is deliberately deterministic. The model does inference and the
optional semantic judgement; Python owns the control flow, budget and audit
trail.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

from .cost import CostModel
from .cortensor import CortensorClient, CortensorError
from .jsonutil import extract_json
from .judge import Judge
from .models import (
    Attempt,
    JudgeVerdict,
    Receipt,
    TaskSpec,
    Usage,
    utc_now,
)
from .validators import validate_task


class GuardEngine:
    def __init__(
        self,
        client: CortensorClient,
        judge: Judge,
        *,
        cost_model: CostModel | None = None,
        runs_dir: str | Path | None = None,
        budget_usd: float = 0.01,
        require_judge: bool = False,
    ) -> None:
        self.client = client
        self.judge = judge
        self.cost_model = cost_model or CostModel()
        self.runs_dir = Path(
            runs_dir or os.environ.get("GUARD_RUNS_DIR", "runs")
        ).resolve()
        self.budget_usd = budget_usd
        self.require_judge = require_judge

    # ------------------------------------------------------------------ public
    def run(
        self,
        task: TaskSpec,
        *,
        scenario: str | None = None,
        save: bool = True,
    ) -> Receipt:
        started = time.perf_counter()
        started_at = utc_now()
        receipt = Receipt(
            receipt_id=_receipt_id(task.id),
            task_id=task.id,
            task_title=task.title,
            mode=self.client.config.mode,
            status="failed",
            started_at=started_at,
            finished_at=started_at,
            duration_ms=0,
            budget_usd=self.budget_usd,
            judge_provider=self.judge.name,
            cortensor={
                **self.client.config.to_dict(),
                "mock": self.client.config.mode == "mock",
                "request_ids": [],
            },
        )

        try:
            self.client.config.validate()
        except CortensorError as exc:
            receipt.status = "blocked"
            receipt.error = str(exc)
            receipt.finished_at = utc_now()
            receipt.duration_ms = int((time.perf_counter() - started) * 1000)
            receipt.sign()
            if save:
                self.save(receipt)
            return receipt

        scenario_name = scenario or task.mock_scenario
        total_cost = 0.0
        total_tokens = 0
        global_attempt = 0
        previous: Attempt | None = None
        final_attempt: Attempt | None = None
        budget_hit = False
        blocked_error = ""
        last_error = ""

        phases = [
            ("primary", task.primary_model, task.primary_attempts),
            ("escalation", task.escalation_model, task.escalation_attempts),
        ]

        for phase_name, model, max_attempts in phases:
            if max_attempts <= 0 or budget_hit:
                continue
            if phase_name == "escalation":
                receipt.escalated = True

            for _local_attempt in range(max_attempts):
                if total_cost >= self.budget_usd and receipt.attempts:
                    budget_hit = True
                    break

                global_attempt += 1
                prompt = (
                    task.prompt
                    if previous is None
                    else build_repair_prompt(task, previous)
                )
                attempt = Attempt(
                    number=global_attempt,
                    phase=phase_name,  # type: ignore[arg-type]
                    model=model,
                    prompt=prompt,
                )
                receipt.attempts.append(attempt)

                try:
                    response = self.client.complete(
                        prompt,
                        model=model,
                        session_id=self.client.config.session_id,
                        extra_headers=self._mock_headers(
                            task, scenario_name, global_attempt, phase_name
                        ),
                    )
                except CortensorError as exc:
                    attempt.error = f"{exc.code}: {exc}"
                    last_error = attempt.error
                    if exc.code == "missing_api_key":
                        blocked_error = str(exc)
                        receipt.status = "blocked"
                        receipt.error = blocked_error
                        break
                    if not exc.retryable:
                        break
                    previous = attempt
                    continue

                attempt.response_text = response.text
                attempt.response_model = response.model
                attempt.request_id = response.request_id
                attempt.latency_ms = response.latency_ms
                attempt.usage = response.usage
                attempt.cost_usd = self.cost_model.estimate(response.usage)
                total_cost += attempt.cost_usd
                total_tokens += response.usage.total_tokens
                receipt.cortensor["request_ids"].append(response.request_id)

                parsed = extract_json(response.text)
                attempt.parsed = parsed
                validation = validate_task(task, parsed)
                attempt.validation = validation

                if validation.passed:
                    verdict = self.judge.evaluate(
                        task, response.text, parsed, validation
                    )
                    attempt.judge = verdict
                    receipt.openminion = dict(verdict.diagnostics or {})
                    if verdict.passed:
                        receipt.status = "success"
                        receipt.final_answer = parsed
                        receipt.final_model = response.model
                        final_attempt = attempt
                        break
                    if verdict.status == "unavailable":
                        if self.require_judge:
                            last_error = "semantic judge unavailable"
                            attempt.error = last_error
                            previous = attempt
                            continue
                        # Deterministic contract passed; accept with an
                        # explicit "unvalidated semantically" marker.
                        receipt.status = "success"
                        receipt.final_answer = parsed
                        receipt.final_model = response.model
                        final_attempt = attempt
                        break
                    last_error = "; ".join(verdict.reasons) or f"judge {verdict.status}"
                    attempt.error = f"judge_{verdict.status}: {last_error}"
                else:
                    attempt.judge = JudgeVerdict(
                        status="not_run",
                        reasons=["deterministic validation failed"],
                        provider=self.judge.name,
                        model="none",
                    )
                    last_error = "; ".join(validation.errors)
                    attempt.error = f"validation_failed: {last_error}"

                previous = attempt

            if receipt.status in {"success", "blocked"}:
                break
            if budget_hit:
                break

        if blocked_error:
            receipt.status = "blocked"
            receipt.error = blocked_error
        elif budget_hit:
            receipt.status = "budget_exceeded"
            receipt.error = (
                f"budget ${self.budget_usd:.8f} reached after "
                f"{len(receipt.attempts)} attempt(s)"
            )
        elif receipt.status != "success":
            receipt.status = "failed"
            receipt.error = last_error or "no attempt succeeded"

        receipt.total_cost_usd = round(total_cost, 10)
        receipt.total_tokens = total_tokens
        if receipt.status == "success":
            if final_attempt is not None:
                if len(receipt.attempts) == 1:
                    receipt.recovered_by = "none"
                elif final_attempt.phase == "escalation":
                    receipt.recovered_by = "escalation"
                else:
                    receipt.recovered_by = "retry"
        receipt.finished_at = utc_now()
        receipt.duration_ms = int((time.perf_counter() - started) * 1000)
        receipt.sign()
        if save:
            self.save(receipt)
        return receipt

    # ------------------------------------------------------------------ helpers
    def _mock_headers(
        self, task: TaskSpec, scenario: str, attempt: int, phase: str
    ) -> dict[str, str]:
        if self.client.config.mode != "mock":
            return {}
        return {
            "X-Mock-Scenario": scenario,
            "X-Mock-Attempt": str(attempt),
            "X-Mock-Phase": phase,
            "X-Mock-Task": task.id,
        }

    def save(self, receipt: Receipt) -> Path:
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        path = self.runs_dir / f"{receipt.receipt_id}.json"
        rendered = json.dumps(receipt.to_dict(), indent=2, ensure_ascii=False)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(rendered + "\n", encoding="utf-8")
        tmp.replace(path)
        log_path = self.runs_dir / "receipts.jsonl"
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(
                    {
                        "receipt_id": receipt.receipt_id,
                        "task_id": receipt.task_id,
                        "status": receipt.status,
                        "mode": receipt.mode,
                        "attempts": len(receipt.attempts),
                        "escalated": receipt.escalated,
                        "cost_usd": receipt.total_cost_usd,
                        "duration_ms": receipt.duration_ms,
                        "created_at": receipt.finished_at,
                    },
                    separators=(",", ":"),
                )
                + "\n"
            )
        return path


def build_repair_prompt(task: TaskSpec, previous: Attempt) -> str:
    """Feed the validator/judge errors back into a bounded repair prompt."""

    errors: list[str] = []
    if previous.validation and previous.validation.errors:
        errors.extend(previous.validation.errors)
    if previous.judge and previous.judge.reasons:
        errors.extend(previous.judge.reasons)
    if previous.error and not errors:
        errors.append(previous.error)
    rendered_errors = "\n".join(f"- {item}" for item in errors) or "- unknown failure"

    required = task.expected.get("required", [])
    required_text = ", ".join(required) if required else "(see task)"
    return (
        "Repair the previous answer. Your last response failed validation.\n\n"
        f"TASK ID: {task.id}\n"
        f"TASK:\n{task.prompt}\n\n"
        f"PREVIOUS ANSWER:\n{previous.response_text}\n\n"
        f"VALIDATION ERRORS:\n{rendered_errors}\n\n"
        f"RUBRIC:\n{task.rubric}\n\n"
        f"Required keys: {required_text}\n"
        "Return only the corrected JSON object. Do not add prose, markdown "
        "fences, or fields that were not requested. Copy exact values from the "
        "task text; do not approximate."
    )


def _receipt_id(task_id: str) -> str:
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    return f"rcpt_{stamp}_{task_id}_{uuid.uuid4().hex[:6]}"


def load_receipt(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


__all__ = ["GuardEngine", "build_repair_prompt", "load_receipt", "Usage"]
