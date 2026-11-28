"""OpenMinion-backed semantic judge.

This is the real SDK integration:

- ``Agent`` runs the judgement, with a durable session id per task.
- ``@tool(min_scope="READ_ONLY", idempotent=True)`` exposes the task rubric and
  expected contract as a read-only tool, so the default action policy can run
  it without a confirmation.
- ``output_type=SemanticVerdict`` makes the result typed and validated by the
  SDK; invalid model output is an explicit failure, not a silent pass.
- ``subagent`` provides an optional second opinion (delegation).
- Run ids, stats and session ids are copied into the receipt for diagnostics.

The runtime can use any configured OpenMinion provider. The shipped example
config includes a free public OpenAI-compatible judge, a local Ollama judge,
and Cortensor Portal / direct-router judge profiles.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from .models import JudgeVerdict, TaskSpec, ValidationResult

try:  # Imported lazily by the CLI, but keep the module importable for docs.
    from openminion import Agent, AgentOutputValidationError, ProviderError, subagent, tool
    from openminion import TurnTimeoutError
except Exception:  # pragma: no cover - only hit when the optional dep is absent
    Agent = object  # type: ignore[assignment]
    AgentOutputValidationError = Exception  # type: ignore[assignment]
    ProviderError = Exception  # type: ignore[assignment]
    TurnTimeoutError = Exception  # type: ignore[assignment]
    subagent = None  # type: ignore[assignment]
    tool = None  # type: ignore[assignment]


class SemanticVerdict(BaseModel):
    verdict: Literal["pass", "fail", "needs_spec"]
    reasons: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class GuardAgent(Agent):  # type: ignore[misc, valid-type]
    """Agent subclass that keeps the per-turn tool allowlist small.

    OpenMinion 0.1.24 exposes ``allowed_tools`` on the runtime payload but not
    on the public ``Agent`` constructor. Without it the runtime injects the
    full built-in tool catalogue into the prompt, which pushed the request over
    a 16k-character provider limit in testing. This subclass sets the payload
    key the runtime already understands.
    """

    allowed_tools: list[str] = []

    def _build_payload(self, message: str, **kwargs: Any) -> dict[str, Any]:
        payload = super()._build_payload(message, **kwargs)
        payload["allowed_tools"] = list(self.allowed_tools)
        return payload


class OpenMinionJudge:
    name = "openminion"

    def __init__(
        self,
        *,
        agent_id: str | None = None,
        config_path: str | Path | None = None,
        timeout_seconds: int = 180,
        force_tool: bool = False,
        second_opinion: bool = False,
        model: str | None = None,
        model_label: str | None = None,
    ) -> None:
        self.agent_id = agent_id or os.environ.get(
            "OPENMINION_AGENT_ID", "guard-judge"
        )
        self.config_path = str(
            config_path
            or os.environ.get("OPENMINION_CONFIG", ".openminion/agents.json")
        )
        self.timeout_seconds = timeout_seconds
        self.force_tool = force_tool
        self.second_opinion = second_opinion
        self.model = model or os.environ.get("OPENMINION_MODEL", "").strip() or None
        self.model_label = model_label or _default_model_label(self.agent_id)
        self.last_diagnostics: dict[str, Any] = {}

    # ------------------------------------------------------------------ public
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
                provider="openminion",
                model="none",
            )

        started = time.perf_counter()
        rubric_tool = _make_rubric_tool(task)
        tools = [rubric_tool]
        forced = [rubric_tool.tool_decl.name] if self.force_tool else []
        instructions = (
            "You are a strict semantic validation judge for a Cortensor "
            "inference guard. Compare the candidate against the rubric and the "
            "exact expected values. Return only the structured verdict. A "
            "candidate that is merely plausible must fail; it must satisfy the "
            "rubric and the task's exact values."
        )
        prompt = _judge_prompt(task, candidate_text, deterministic)
        session_id = f"cortensor-guard-{task.id}"
        try:
            agent = GuardAgent(
                agent_id=self.agent_id,
                config_path=self.config_path,
                instructions=instructions,
                tools=tools,
                forced_tools=forced,
                output_type=SemanticVerdict,
                session_id=session_id,
                model=self.model,
            )
            agent.allowed_tools = [rubric_tool.tool_decl.name]
            with agent as running:
                result = running.run(prompt, timeout_seconds=self.timeout_seconds)
            output: SemanticVerdict = result.output
            diagnostics = {
                "openminion_version": _openminion_version(),
                "agent_id": self.agent_id,
                "config_path": self.config_path,
                "session_id": result.session_id,
                "run_id": result.run_id,
                "run_state": result.run_state,
                "stats": result.stats,
                "metadata_keys": sorted(result.metadata)[:20],
                "tools": [rubric_tool.tool_decl.name],
                "tool_forced": self.force_tool,
                "semantic_stage": "openminion",
            }
            self.last_diagnostics = diagnostics
            return JudgeVerdict(
                status=output.verdict,
                reasons=list(output.reasons),
                confidence=float(output.confidence),
                provider="openminion",
                model=self.model_label or _diagnostic_model(result.metadata, self.model),
                latency_ms=int((time.perf_counter() - started) * 1000),
                diagnostics=diagnostics,
            )
        except AgentOutputValidationError as exc:
            return self._unavailable(
                f"structured output did not validate: {exc}", started
            )
        except ProviderError as exc:
            return self._unavailable(
                f"provider failed: {getattr(exc, 'code', 'provider_error')}: {exc}",
                started,
            )
        except TurnTimeoutError as exc:
            return self._unavailable(f"turn timed out: {exc}", started)
        except Exception as exc:  # noqa: BLE001 - report, never silently pass
            return self._unavailable(f"{type(exc).__name__}: {exc}", started)

    def second_opinion(
        self,
        task: TaskSpec,
        candidate_text: str,
        first: JudgeVerdict,
        *,
        model: str | None = None,
    ) -> JudgeVerdict:
        """Ask a bounded OpenMinion subagent for an independent verdict."""

        if subagent is None:
            return JudgeVerdict(
                status="unavailable",
                reasons=["openminion subagent is unavailable"],
                provider="openminion",
            )
        started = time.perf_counter()
        rubric_tool = _make_rubric_tool(task)
        try:
            with GuardAgent(
                name="guard-coordinator",
                agent_id=self.agent_id,
                config_path=self.config_path,
                instructions="Coordinate a second-opinion review.",
            ) as parent:
                parent.allowed_tools = [rubric_tool.tool_decl.name]
                reviewer = subagent(
                    parent,
                    name="second-opinion",
                    instructions=(
                        "Independently review the candidate against the rubric. "
                        "Return only the structured verdict."
                    ),
                    tools=[rubric_tool],
                    output_type=SemanticVerdict,
                    timeout_seconds=min(self.timeout_seconds, 120),
                    model=model or self.model,
                )
                # ``subagent`` returns a plain Agent in 0.1.24; apply the same
                # prompt-size workaround used by GuardAgent.
                _original_build = reviewer._build_payload

                def _build_with_allowlist(message: str, **kwargs: Any) -> dict[str, Any]:
                    payload = _original_build(message, **kwargs)
                    payload["allowed_tools"] = [rubric_tool.tool_decl.name]
                    return payload

                reviewer._build_payload = _build_with_allowlist  # type: ignore[method-assign]
                result = reviewer.run(
                    _judge_prompt(task, candidate_text, first_as_validation(first)),
                    timeout_seconds=min(self.timeout_seconds, 120),
                )
            output: SemanticVerdict = result.output
            return JudgeVerdict(
                status=output.verdict,
                reasons=[f"second opinion: {reason}" for reason in output.reasons],
                confidence=float(output.confidence),
                provider="openminion-subagent",
                model=_diagnostic_model(result.metadata, model or self.model),
                latency_ms=int((time.perf_counter() - started) * 1000),
                diagnostics={
                    "openminion_version": _openminion_version(),
                    "subagent": "second-opinion",
                    "session_id": result.session_id,
                    "run_id": result.run_id,
                },
            )
        except Exception as exc:  # noqa: BLE001
            return JudgeVerdict(
                status="unavailable",
                reasons=[f"subagent review failed: {type(exc).__name__}: {exc}"],
                provider="openminion-subagent",
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

    # ----------------------------------------------------------------- helpers
    def _unavailable(self, reason: str, started: float) -> JudgeVerdict:
        self.last_diagnostics = {
            "openminion_version": _openminion_version(),
            "agent_id": self.agent_id,
            "config_path": self.config_path,
            "semantic_stage": "unavailable",
            "error": reason,
        }
        return JudgeVerdict(
            status="unavailable",
            reasons=[reason],
            provider="openminion",
            latency_ms=int((time.perf_counter() - started) * 1000),
            diagnostics=dict(self.last_diagnostics),
        )


def _make_rubric_tool(task: TaskSpec):
    if tool is None:  # pragma: no cover
        raise RuntimeError("openminion is not installed")

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_task_spec(task_id: str) -> str:
        """Return the task prompt, rubric, and exact expected contract."""

        if task_id != task.id:
            return json.dumps({"error": f"unknown task {task_id}", "task_id": task.id})
        return json.dumps(
            {
                "task_id": task.id,
                "title": task.title,
                "prompt": task.prompt,
                "rubric": task.rubric,
                "expected": task.expected,
            },
            ensure_ascii=False,
        )

    return read_task_spec


def _judge_prompt(
    task: TaskSpec, candidate_text: str, deterministic: ValidationResult
) -> str:
    return (
        f"TASK ID: {task.id}\n"
        f"TASK:\n{task.prompt}\n\n"
        f"CANDIDATE:\n{candidate_text}\n\n"
        f"RUBRIC:\n{task.rubric}\n\n"
        f"DETERMINISTIC CHECKS: {'passed' if deterministic.passed else 'failed'}\n"
        f"EXPECTED CONTRACT:\n{json.dumps(task.expected, ensure_ascii=False)}\n\n"
        "Decide whether the candidate satisfies the rubric and the exact "
        "contract. Return JSON only: "
        '{"verdict":"pass|fail|needs_spec","reasons":["..."],"confidence":0.0}'
    )


def first_as_validation(verdict: JudgeVerdict) -> ValidationResult:
    return ValidationResult(
        passed=verdict.passed,
        errors=list(verdict.reasons),
        checks=[],
    )


def _diagnostic_model(metadata: dict[str, Any], fallback: str | None) -> str:
    for key in ("model", "model_id", "provider_model"):
        value = metadata.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return fallback or "configured-model"


def _default_model_label(agent_id: str) -> str:
    return {
        "guard-judge": "openai (Pollinations free endpoint)",
        "guard-judge-ollama": "qwen2.5:1.5b (Ollama local)",
        "guard-judge-cortensor": "oss-20b (Cortensor Portal)",
        "guard-judge-router": "qwen3:8b-gpu (Cortensor router)",
    }.get(agent_id, "configured-model")


def _openminion_version() -> str:
    try:
        import openminion

        return str(getattr(openminion, "__version__", "unknown"))
    except Exception:  # pragma: no cover
        return "not-installed"


__all__ = ["GuardAgent", "OpenMinionJudge", "SemanticVerdict"]
