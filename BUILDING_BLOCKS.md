# Building Blocks Tested — OpenMinion 0.1.24

This is the hackathon's required "what I used, what worked, what did not" note.
Everything below was observed in this repository on 2026-11-28 UTC with:

- OpenMinion `0.1.24` (PyPI), Python `3.13.18`, Linux, 4 vCPU, no GPU.
- `openminion setup --list-providers --json` (catalog inspection).
- `Agent` runs through the `guard-judge` profile against a public
  OpenAI-compatible endpoint, and through the mock Cortensor server for the
  default demo.
- `python -m cortensor_guard run --task invoice-extract --judge openminion`.

The point of the project is not to hide these rough edges. They are part of
the submission.

---

## 1. What worked

### Agent + typed output

```python
class SemanticVerdict(BaseModel):
    verdict: Literal["pass", "fail", "needs_spec"]
    reasons: list[str]
    confidence: float

agent = GuardAgent(
    agent_id="guard-judge",
    output_type=SemanticVerdict,
    tools=[read_task_spec],
    forced_tools=["read_task_spec"],
    session_id="cortensor-guard-invoice-extract",
)
result = agent.run(prompt)
assert isinstance(result.output, SemanticVerdict)
```

Observed on a real run:

```json
{
  "status": "success",
  "judge": {
    "status": "pass",
    "confidence": 1.0,
    "provider": "openminion",
    "model": "openai (Pollinations free endpoint)"
  },
  "openminion": {
    "openminion_version": "0.1.24",
    "session_id": "cortensor-guard-invoice-extract",
    "run_id": "d0eec189c6be42d38f2560de2410c471",
    "run_state": "completed",
    "stats": {
      "input_tokens": 3744,
      "output_tokens": 256,
      "llm_calls": 3,
      "tool_calls": 0,
      "duration_ms": 24315
    }
  }
}
```

The typed output is validated by the SDK. When the model returned prose
instead of the schema, `AgentOutputValidationError` was raised and the guard
marked the semantic stage `unavailable` — it did **not** silently pass. That
is the right failure mode for a validation product.

### READ_ONLY tool registration

`@tool(min_scope="READ_ONLY", idempotent=True)` on `read_task_spec` registered
the tool and exposed its schema to the model. The default action policy ran it
without a confirmation prompt (it is a read). The tool name appeared in the
model-facing contract:

```text
Available tools:
- read_task_spec: Return the rubric for a task id.
```

### Sessions and diagnostics

`Agent(session_id=...)` returned stable `session_id`, `run_id`, `run_state`,
`stats` and a metadata dictionary. These were copied into the receipt, so a
reviewer can correlate the guard receipt with an OpenMinion run.

### Provider presets

`openminion setup --list-providers --json` exposes:

- `cortensor-portal` — `https://api.cortensor.app/v1`, model `oss-20b`,
  `CORTENSOR_API_KEY`;
- `cortensor-router` — `http://127.0.0.1:8080/api/v2/completions`, model
  `gpt-oss-20b`, `CORTENSOR_API_KEY`.

This is a genuinely useful integration point: a builder can move the judge
from a generic provider to Cortensor without changing the guard code. The
shipped `.openminion/agents.example.json` includes both profiles.

### Subagent API

`subagent(parent, name="second-opinion", output_type=SemanticVerdict, ...)`
constructs a bounded child with its own run context and shares the parent
runtime. The code path is in `OpenMinionJudge.second_opinion()` and is
disabled by default because the free judge endpoint has a per-IP rate limit.
It was not exercised end-to-end in the recorded demo; do not claim otherwise.

---

## 2. Rough edges (reproducible)

### R1. The default prompt is larger than a free provider's limit

The first `Agent` run sent **18,468 characters** in the `messages` array
(19,063-byte request), of which 17,139 characters were one system message.
The provider rejected it with HTTP 413 (16,000-character free limit).

What consumed the space:

- the runtime's task-update contract;
- a serialized `active_state_full` block;
- a `Runtime Grounding` list of every enabled built-in tool
  (`agent.get`, `browser`, `code.*`, `exec.*`, `file.*`, `git.*`, ...);
- the tool-calling contract.

Workaround used here: a `GuardAgent` subclass injects the runtime's existing
`allowed_tools` payload key, which narrows the model-facing tool list to
`read_task_spec`. The successful request was **8,562 characters**.

Suggested product fix: expose `allowed_tools` on `Agent` and `subagent`, or
add a preflight "prompt too large for this provider" check with the estimated
size and the top contributing blocks. A 413 from the provider is a late,
expensive way to learn this.

### R2. `Agent` has no public `allowed_tools` parameter

`Agent.__init__` accepts `tools` and `forced_tools`, but not a per-turn
allowlist. The runtime understands `payload["allowed_tools"]` (see
`services/runtime/ingress/payloads.py`), so the only way to use it from the
public Python API is a subclass or payload patch.

Our workaround:

```python
class GuardAgent(Agent):
    allowed_tools: list[str]

    def _build_payload(self, message, **kwargs):
        payload = super()._build_payload(message, **kwargs)
        payload["allowed_tools"] = list(self.allowed_tools)
        return payload
```

This is a small, safe feature request: add `allowed_tools: list[str] | None`
to `Agent` and pass it through. It would make the SDK usable with providers
that cap prompt size.

### R3. `forced_tools` did not force a tool call in the tested run

With:

```python
tools=[read_task_spec],
forced_tools=["read_task_spec"],
output_type=SemanticVerdict,
```

the run completed with `tool_calls: 0`. The tool was registered and visible in
the prompt, but the model answered directly and the runtime accepted it. The
receipt still passed because the deterministic contract passed; the semantic
stage did not actually exercise the tool.

This may be provider-dependent (fallback tool-calling strategy, no native tool
calls), but the SDK result is misleading: `forced_tools` reads as a hard
requirement. Suggested fix: either enforce it, or report
`tool_forced=true, tool_calls=0` as a typed warning/error, and document the
provider caveat.

### R4. Native tool strategy produced an invalid structured output

Setting `tool_call_strategy="native"` on the same profile produced a prose
reply ("I could not...") and `AgentOutputValidationError`. The guard recorded
`judge.status=unavailable`, which is correct, but the raw text was not
recoverable as JSON. A repair turn or a schema-repair hint would help.

Suggested fix: when `output_type` is set, include a compact schema-only
instruction and a bounded retry with the validation error, or expose the raw
text in the exception in a machine-readable field. The exception currently
contains `raw_text`, so an application can implement the retry itself; the
SDK could make this a first-class option.

### R5. Provider model label is internal

`result.metadata` did not contain the public provider model; the guard's first
receipt showed `model: "brain-orchestrator"`. We now use a profile label
(`openai (Pollinations free endpoint)`, `oss-20b (Cortensor Portal)`, etc.).
Suggested fix: put the configured provider/model in run metadata, not only the
internal orchestrator name.

### R6. Cortensor response envelope needs a normalizer

Cortensor exposes an OpenAI-style body and a gateway envelope
(`{request_id, status, model, router_pool, data, error}`). The direct-router
body is not fully printed in the docs. OpenMinion's adapter expects
`choices[0]`; our client accepts both top-level `choices` and
`data.choices`, plus `text` / `data.response`.

Suggested fix: publish one canonical response schema for `/api/v3/completions`
and add it to the OpenMinion provider docs. This would let builders stop
guessing where the text lives.

---

## 3. What this project tested, by block

| Block | Tested? | Evidence |
|---|---|---|
| Agent execution | Yes | real `Agent.run`, 3 LLM calls, completed |
| Models/providers | Yes | `openai` public endpoint; catalog inspected for `cortensor-portal` / `cortensor-router` / `ollama` |
| Tools | Partial | tool registered and schema exposed; `tool_calls=0` in the tested fallback run |
| Permissions | Yes (read path) | READ_ONLY tool, no approval prompt; default policy untouched |
| Sessions | Yes | stable session id, run id, state |
| Memory | No (disabled) | `runtime.memory_enabled=false` to keep the prompt small |
| Skills | No | not needed for this workflow |
| Tasks | No | guard has its own task fixtures |
| Delegation | Code path only | `subagent` call exists; not exercised in the recorded demo due to rate limits |
| Diagnostics | Yes | stats, metadata, run id, doctor checks |
| Structured output | Yes | pass and explicit validation failure |
| Cortensor provider | Wired, not live-tested | no `CORTENSOR_API_KEY` / router |

---

## 4. Suggested next experiments

1. Run the same guard against `guard-judge-cortensor` with a Portal key and
   compare latency, token usage and verdict quality with the generic provider.
2. Run `guard-judge-router` against a real router session and record the exact
   `/api/v3/completions/{id}` JSON. Replace the one inferred field in the mock
   with the observed body.
3. Enable `memory_enabled=true` and measure whether task continuity improves
   repair quality enough to justify the extra prompt tokens.
4. Exercise `subagent` with a local Ollama model where there is no per-IP rate
   limit, and compare the second opinion with the first.
5. Add a schema-repair retry around `AgentOutputValidationError` and measure
   how often it converts an invalid semantic verdict into a valid one.

---

## 5. Bug-report candidates

These are candidates, not filed reports. The hackathon requires the team to
acknowledge a report and confirm a fix is in scope before a fix PR qualifies
for the bonus. No GitHub credentials were used in this session.

| Candidate | Severity | Reproduction |
|---|---|---|
| `forced_tools` accepted but not enforced (`tool_calls=0`) | Medium | `Agent(tools=[read_task_spec], forced_tools=["read_task_spec"], output_type=V)` on a fallback-tool provider; inspect `result.stats["tool_calls"]` |
| No public `allowed_tools` on `Agent`; prompt can exceed provider limits | Medium | default profile against a 16k-char provider; observe HTTP 413 and 18k-char request |
| `result.metadata` lacks the public provider/model label | Low | inspect metadata keys after a run; `model` is absent or internal |
| Direct-router response schema not documented | Low | compare `/api/v3/completions` docs with `choices` parsing in the adapter |

A concrete fix for the first two would be a small `Agent(allowed_tools=...)`
parameter plus a `tool_forced_not_called` warning. The guard's workaround is
in `openminion_judge.py` and is intentionally isolated.
