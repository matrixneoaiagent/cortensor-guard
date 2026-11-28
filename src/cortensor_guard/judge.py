"""Semantic judges.

The deterministic validator decides whether the *shape and facts* are right.
A judge is the optional second stage for the parts a schema cannot express
(does the summary actually answer the question, is a classification justified,
etc.). The judge is never allowed to turn a deterministic failure into a pass.
"""

from __future__ import annotations

from typing import Any, Protocol

from .models import JudgeVerdict, TaskSpec, ValidationResult


class Judge(Protocol):
    name: str

    def evaluate(
        self,
        task: TaskSpec,
        candidate_text: str,
        parsed: dict[str, Any] | None,
        deterministic: ValidationResult,
    ) -> JudgeVerdict:
        """Return a semantic verdict for a candidate."""


class MockJudge:
    """Deterministic, offline judge used by tests and the default demo.

    This is intentionally not an LLM. It records that the semantic stage was
    mocked and passes only when the deterministic contract already passed.
    """

    name = "mock"

    def evaluate(
        self,
        task: TaskSpec,
        candidate_text: str,
        parsed: dict[str, Any] | None,
        deterministic: ValidationResult,
    ) -> JudgeVerdict:
        if not deterministic.passed:
            return JudgeVerdict(
                status="not_run",
                reasons=["deterministic validation failed"],
                confidence=0.0,
                provider="mock",
                model="none",
            )
        return JudgeVerdict(
            status="pass",
            reasons=[
                "deterministic contract satisfied; semantic stage is mocked",
                f"rubric: {task.rubric}",
            ],
            confidence=1.0,
            provider="mock",
            model="none",
        )


class ScriptedJudge:
    """Test helper: return a fixed sequence of verdicts."""

    name = "scripted"

    def __init__(self, verdicts: list[JudgeVerdict]) -> None:
        self._verdicts = list(verdicts)
        self.calls = 0

    def evaluate(
        self,
        task: TaskSpec,
        candidate_text: str,
        parsed: dict[str, Any] | None,
        deterministic: ValidationResult,
    ) -> JudgeVerdict:
        self.calls += 1
        if not self._verdicts:
            return JudgeVerdict(status="pass", provider="scripted", model="scripted")
        return self._verdicts.pop(0)


class UnavailableJudge:
    """A judge that always reports unavailability (e.g. provider down)."""

    name = "unavailable"

    def evaluate(
        self,
        task: TaskSpec,
        candidate_text: str,
        parsed: dict[str, Any] | None,
        deterministic: ValidationResult,
    ) -> JudgeVerdict:
        return JudgeVerdict(
            status="unavailable",
            reasons=["no semantic judge configured"],
            provider="none",
            model="none",
        )
