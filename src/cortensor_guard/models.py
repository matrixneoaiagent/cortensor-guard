"""Data contracts for Cortensor Guard.

Everything is a dataclass so the core loop has no runtime dependency on
Pydantic; Pydantic is only needed by the optional OpenMinion judge.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

Status = Literal["success", "failed", "blocked", "budget_exceeded"]
Phase = Literal["primary", "escalation"]
JudgeStatus = Literal["pass", "fail", "needs_spec", "unavailable", "not_run"]


def utc_now() -> str:
    """Return an RFC3339 UTC timestamp with millisecond precision."""

    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


def canonical_json(value: Any) -> str:
    """Stable JSON used for hashing receipts."""

    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass
class ValidationResult:
    """Deterministic validator output."""

    passed: bool
    errors: list[str] = field(default_factory=list)
    checks: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class JudgeVerdict:
    """Semantic judge output. ``unavailable`` is honest, not a pass."""

    status: JudgeStatus
    reasons: list[str] = field(default_factory=list)
    confidence: float = 0.0
    provider: str = "mock"
    model: str = ""
    latency_ms: int = 0
    diagnostics: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.status == "pass"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CortensorResponse:
    """Normalized response from any Cortensor transport."""

    text: str
    model: str
    request_id: str
    latency_ms: int
    usage: Usage
    raw: dict[str, Any] = field(default_factory=dict)
    transport: str = "mock"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ValidationCheck:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class Attempt:
    number: int
    phase: Phase
    model: str
    prompt: str
    response_text: str = ""
    parsed: dict[str, Any] | None = None
    response_model: str = ""
    request_id: str = ""
    latency_ms: int = 0
    usage: Usage = field(default_factory=Usage)
    cost_usd: float = 0.0
    validation: ValidationResult | None = None
    judge: JudgeVerdict | None = None
    error: str = ""

    def to_dict(self, *, include_prompt: bool = True) -> dict[str, Any]:
        payload = {
            "number": self.number,
            "phase": self.phase,
            "model": self.model,
            "response_text": self.response_text,
            "parsed": self.parsed,
            "response_model": self.response_model,
            "request_id": self.request_id,
            "latency_ms": self.latency_ms,
            "usage": self.usage.to_dict(),
            "cost_usd": self.cost_usd,
            "validation": self.validation.to_dict() if self.validation else None,
            "judge": self.judge.to_dict() if self.judge else None,
            "error": self.error,
        }
        if include_prompt:
            payload["prompt"] = self.prompt
        return payload


@dataclass
class Receipt:
    """Auditable record of one guarded run."""

    receipt_id: str
    task_id: str
    task_title: str
    mode: str
    status: Status
    started_at: str
    finished_at: str
    duration_ms: int
    attempts: list[Attempt] = field(default_factory=list)
    final_answer: dict[str, Any] | None = None
    final_model: str = ""
    recovered_by: str = ""
    escalated: bool = False
    total_cost_usd: float = 0.0
    total_tokens: int = 0
    budget_usd: float = 0.0
    judge_provider: str = "mock"
    cortensor: dict[str, Any] = field(default_factory=dict)
    openminion: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    receipt_hash: str = ""

    def to_dict(self, *, include_prompts: bool = True) -> dict[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "task_id": self.task_id,
            "task_title": self.task_title,
            "mode": self.mode,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": self.duration_ms,
            "attempts": [
                attempt.to_dict(include_prompt=include_prompts)
                for attempt in self.attempts
            ],
            "final_answer": self.final_answer,
            "final_model": self.final_model,
            "recovered_by": self.recovered_by,
            "escalated": self.escalated,
            "total_cost_usd": self.total_cost_usd,
            "total_tokens": self.total_tokens,
            "budget_usd": self.budget_usd,
            "judge_provider": self.judge_provider,
            "cortensor": self.cortensor,
            "openminion": self.openminion,
            "error": self.error,
            "receipt_hash": self.receipt_hash,
        }

    def sign(self) -> str:
        payload = self.to_dict(include_prompts=True)
        payload.pop("receipt_hash", None)
        self.receipt_hash = sha256_text(canonical_json(payload))
        return self.receipt_hash


@dataclass
class TaskSpec:
    """A repeatable, verifiable inference task."""

    id: str
    title: str
    prompt: str
    validator: str
    expected: dict[str, Any]
    rubric: str
    primary_model: str = "qwen3:8b-gpu"
    escalation_model: str = "gemma3:27b-gpu"
    primary_attempts: int = 2
    escalation_attempts: int = 1
    mock_scenario: str = "success"
    tags: list[str] = field(default_factory=list)
    notes: str = ""
    mock: dict[str, list[str]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
