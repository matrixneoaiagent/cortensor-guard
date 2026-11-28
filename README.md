# Cortensor Guard

**Verifiable inference routing for [Cortensor](https://cortensor.network): deterministic checks first, an OpenMinion semantic judge second, then retry or escalate — with an auditable JSON receipt for every run.**

Submission for **Cortensor Hackathon #5** (DoraHacks id `2418`), the builder round for Cortensor Mainnet Full Alpha.

**Repo:** <https://github.com/matrixneoaiagent/cortensor-guard> ·
**Demo video (1:22):** <https://matrixneoaiagent.github.io/cortensor-guard/> ·
**Landing page:** <https://matrixneoaiagent.github.io/cortensor-guard/>

> Default demo status: **mock Cortensor, deterministic judge, no network spend.**
> A real OpenMinion model-backed judge run is included and labelled. Live
> Cortensor inference is **wired but not executed** here because no
> `CORTENSOR_API_KEY` is available in this environment. See
> [Real vs mocked](#real-vs-mocked).

---

## The problem

Cortensor routes inference across a network of miners and validators. A router
or Portal response can be late, malformed, numerically wrong, or subtly
unfaithful to the task. A single model call is not a workflow you can audit.

Cortensor Guard is a small reliability layer for that gap:

1. send a task to Cortensor through its documented HTTP API;
2. parse and validate the answer against an **exact, deterministic contract**
   (schema, enum, integer arithmetic, required fields);
3. ask an **OpenMinion agent** for a typed semantic verdict when the contract
   passes but judgement still matters;
4. feed validation/judge errors into a bounded **repair prompt**, retry, then
   **escalate** to a stronger model;
5. emit a hash-signed receipt with every attempt, validator check, judge
   verdict, token count, latency and estimated cost.

The deterministic layer is the authority. A model is never allowed to turn a
failed contract into a pass.

---

## Quickstart

```bash
git clone https://github.com/matrixneoaiagent/cortensor-guard
cd cortensor-guard
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"

pytest -q                 # 38 tests in this environment
python -m cortensor_guard demo
```

One command after install:

```bash
./scripts/run_demo.sh
```

The demo prints **JSON Lines** — one envelope per scenario:

- `success` — one attempt passes;
- `retry` — validator rejects a decimal-vs-cents error, the repair prompt fixes it;
- `escalation` — primary model fails twice, the stronger model recovers;
- `mock_vs_live` — shows the mock endpoint and the live Portal configuration,
  and refuses to fake a live run without a key.

Pretty output:

```bash
python -m cortensor_guard demo --pretty
```

Web UI with run log, metrics and receipt inspection:

```bash
python -m cortensor_guard serve --port 8088
# open http://127.0.0.1:8088
```

Readable one-screen trace of the same four receipts:

```bash
python -m cortensor_guard demo | python3 scripts/receipt_summary.py
```

**Demo video (1:22, 1280×720 H.264):**
<https://matrixneoaiagent.github.io/cortensor-guard/> — shows `pytest -q`,
the real OpenMinion judge receipt, success / retry / escalation, the
`blocked` live receipt and the web UI. The recorder is
[`docs/record_demo.py`](docs/record_demo.py); the terminal text in it is
captured stdout, labelled as replayed.

---

## What a receipt looks like

Trimmed from a real demo run:

```json
{
  "scenario": "escalation",
  "receipt": {
    "receipt_id": "rcpt_20261128T090316Z_refund-math_...",
    "task_id": "refund-math",
    "mode": "mock",
    "status": "success",
    "attempts": [
      {"number": 1, "phase": "primary", "model": "qwen3:8b-gpu",
       "validation": {"passed": false, "errors": ["response is not valid JSON object"]}},
      {"number": 2, "phase": "primary", "model": "qwen3:8b-gpu",
       "validation": {"passed": false, "errors": ["missing required field: reason_code"]}},
      {"number": 3, "phase": "escalation", "model": "gemma3:27b-gpu",
       "validation": {"passed": true}}
    ],
    "final_model": "gemma3:27b-gpu",
    "recovered_by": "escalation",
    "escalated": true,
    "total_cost_usd": 0.0000672,
    "receipt_hash": "..."
  }
}
```

`attempts[].prompt` contains the exact repair prompt. `receipt_hash` is
SHA-256 over canonical JSON with the hash field removed.

---

## Architecture

```
                         ┌──────────────────────────────┐
  task JSON  ──────────► │        GuardEngine           │
  (prompt, expected,     │  budget · retry · escalation │
   rubric, models)       └───────┬───────────────┬──────┘
                                 │               │
                     ┌───────────▼──────┐   ┌────▼─────────────────────┐
                     │ CortensorClient  │   │  OpenMinion Judge        │
                     │ portal / router  │   │  Agent + READ_ONLY tool  │
                     │ / mock           │   │  + structured output     │
                     └───────┬──────────┘   └────┬─────────────────────┘
                             │                   │
                 ┌───────────▼──────────┐        │
                 │ Cortensor HTTP API   │        │  semantic verdict
                 │ /v1/chat/completions │        │  pass | fail | needs_spec
                 │ /api/v3/completions  │        │
                 └───────────┬──────────┘        │
                             │ candidate         │
                     ┌───────▼──────────┐        │
                     │ Deterministic    │        │
                     │ validator        │────────┘
                     └───────┬──────────┘
                             │ fail → repair prompt → retry
                             │ exhausted → stronger model
                     ┌───────▼──────────┐
                     │ Receipt + hash   │
                     │ runs/*.json      │
                     └──────────────────┘
```

The web UI reads the same receipt log:

```
browser ──► /api/run ──► GuardEngine ──► mock Cortensor (default)
        ◄── /api/receipts ── runs/receipts.jsonl
```

---

## Cortensor integration (verified facts)

Every endpoint and model name below comes from a page or source file that was
opened while building this. Dates are UTC.

| Fact | Source |
|---|---|
| Hackathon `2418`: `$1,150` pool, prizes `$500/$300/$200/$100/$50`, deadline **2026-12-19 07:59 UTC**, 201 hackers at check time. | <https://dorahacks.io/hackathon/2418/detail> |
| Main build path is the **OpenMinion 0.1 Python SDK**; submission needs a public repo, a working example, a 1–5 min video, a **Building Blocks Tested** note and a **What We Learned** note. | <https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5> |
| 50% of each prize is liquid `$COR`; 50% is allocated to a Cortensor staking pool under the winner's address with a **one-month lock**. Awards are discretionary. | <https://dorahacks.io/hackathon/2418/detail> |
| "Cortensor may require identity or eligibility checks for prize distribution." This is a *payout* condition, not a build-time KYC step. | <https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5> |
| Hosted Portal base URL `https://api.cortensor.app/v1`; public `GET /health` returned `status=ok`, `router_pools=[gemma4, oss-120b, oss-20b, qwen]` on 2026-11-28. `GET /v1/models` returns `401 missing_api_key` without a key. | <https://api.cortensor.app/health>, <https://api.cortensor.app/v1/models> |
| Portal API surface: `GET /health`, `GET /v1/models`, `POST /v1/chat/completions`, `POST /v1/messages`, `POST /v1/completions`, `GET /public/stats/summary`. The `/v1/completions` gateway envelope is `{request_id, status, model, router_pool, data, error}`. | <https://docs-v2.cortensor.network/getting-started/web2-api-reference/> |
| Direct router completion: `POST /api/v3/completions/{session_id}` with `{prompt, max_tokens, temperature, timeout, precommit_timeout, stream}` and `Authorization: Bearer <router key>`. | <https://docs-v2.cortensor.network/getting-started/web2-api-reference/> |
| The older v1 reference documents `POST /api/v1/completions/{sessionId}` with `{prompt, stream, timeout}`, a `default-dev-token` for dev, and a router base of `http://<router_host>:5010`. It is marked **WIP — Early Draft**. | <https://docs.cortensor.network/getting-started/web2-api-reference> |
| A direct router is not a public endpoint: it needs `cortensord` + IPFS + node keys + a session created on the dashboard. | <https://docs.cortensor.network/getting-started/installation-and-setup/router-node-setup.md> |
| Cortensor model names include `qwen3:8b-gpu` (index 27), `gemma3:27b-gpu` (index 22), `gpt-oss:20b-gpu` (index 13), `llama3:8b-gpu` (index 33). | <https://docs.cortensor.network/technical-architecture/supported-models.md> |
| OpenMinion `0.1.24` ships built-in setup presets **`cortensor-portal`** (`https://api.cortensor.app/v1`, model `oss-20b`, env `CORTENSOR_API_KEY`) and **`cortensor-router`** (`http://127.0.0.1:8080/api/v2/completions`, model `gpt-oss-20b`, env `CORTENSOR_API_KEY`). | <https://github.com/openminion/openminion/blob/9204d66af6f897fa2d4c8d1a5d5b2ee353517775/src/openminion/modules/llm/setup_catalog.py#L129-L155> |
| OpenMinion's Cortensor adapter reads `choices[0].message.content` (or `text` / `output_text`) and `usage`; the gateway fallback is OpenAI-chat mode. | <https://github.com/openminion/openminion/blob/9204d66af6f897fa2d4c8d1a5d5b2ee353517775/src/openminion/modules/llm/providers/cortensor/response_payloads.py> |
| OpenMinion 0.1.24 is on PyPI; the project pins this exact version. | <https://pypi.org/project/openminion/0.1.24/> |

### What the client uses

| Mode | Request | Response parsing |
|---|---|---|
| `portal` | `POST {base}/chat/completions` with `model`, `messages`, `max_tokens`, `temperature`, `stream:false` | OpenAI `choices[0].message.content`, `usage`, `id` |
| `router` | `POST {base}/api/v3/completions/{session_id}` with `prompt`, `model`, `max_tokens`, `temperature`, `timeout`, `precommit_timeout`, `stream:false` | top-level `choices`, gateway `data.choices`, or `text` / `data.response` |
| `mock` | same router path on a local server | same shapes, plus `X-Mock-Cortensor: true` |

Auth is never logged. A missing live key fails closed with a `blocked`
receipt; the client does not fall back to mock silently.

### Live mode

```bash
export CORTENSOR_API_KEY=...          # never commit this
export CORTENSOR_BASE_URL=https://api.cortensor.app/v1
export CORTENSOR_MODEL=oss-20b
export CORTENSOR_ESCALATION_MODEL=oss-120b

python -m cortensor_guard run --task invoice-extract --mode portal --judge mock
```

Direct router (only if you run one):

```bash
export CORTENSOR_ROUTER_URL=http://127.0.0.1:5010
export CORTENSOR_SESSION_ID=68
python -m cortensor_guard run --task invoice-extract --mode router
```

`GET /health` is public and is used by `doctor` to prove reachability without
spending quota. `/v1/models` requires a key, so the model aliases above were
verified from the public health payload, not invented.

---

## OpenMinion integration

The semantic judge is a real OpenMinion `Agent`, not a wrapper around a prompt
string:

```python
class GuardAgent(Agent):
    # 0.1.24 has no public allowed_tools=... on Agent; the runtime payload
    # key exists, so this subclass keeps the tool catalogue small.
    def _build_payload(self, message, **kwargs):
        payload = super()._build_payload(message, **kwargs)
        payload["allowed_tools"] = list(self.allowed_tools)
        return payload

agent = GuardAgent(
    agent_id="guard-judge",
    config_path=".openminion/agents.json",
    instructions="You are a strict semantic validation judge...",
    tools=[read_task_spec],          # @tool(min_scope="READ_ONLY", idempotent=True)
    forced_tools=["read_task_spec"],
    output_type=SemanticVerdict,     # typed, SDK-validated result
    session_id=f"cortensor-guard-{task.id}",
)
result = agent.run(prompt)
```

Building blocks actually exercised:

| Block | How |
|---|---|
| Agent execution | `GuardAgent` / `Agent.run()` for the semantic verdict |
| Models / providers | OpenMinion `openai`, `ollama`, and native `cortensor` provider profiles |
| Tools | `read_task_spec` is a real `@tool(min_scope="READ_ONLY", idempotent=True)` |
| Permissions | READ_ONLY tool runs without a confirmation; the default action policy is left intact |
| Sessions | `session_id="cortensor-guard-<task>"`; run/session ids copied into the receipt |
| Structured output | `output_type=SemanticVerdict`; invalid output raises `AgentOutputValidationError` |
| Delegation | `subagent(..., name="second-opinion")` for an optional independent review |
| Diagnostics | `result.stats`, `result.metadata`, `result.run_id`, `result.run_state` |
| Cortensor provider | `guard-judge-cortensor` uses Portal; `guard-judge-router` uses the native Cortensor adapter |

### Set up a judge

```bash
cp .openminion/agents.example.json .openminion/agents.json
python -m cortensor_guard run --task invoice-extract --judge openminion --no-save
```

The example file has four profiles:

| Profile | What it calls | Needs |
|---|---|---|
| `guard-judge` | Public OpenAI-compatible endpoint (`text.pollinations.ai`) | network only |
| `guard-judge-ollama` | Local Ollama | `ollama pull qwen2.5:1.5b` |
| `guard-judge-cortensor` | **Cortensor Portal** `oss-20b` | `CORTENSOR_API_KEY` |
| `guard-judge-router` | **Cortensor direct router** `qwen3:8b-gpu` | router + session + key |

If the judge is unavailable, the receipt says `judge.status=unavailable` and
the run continues only because the deterministic contract already passed. Use
`--require-judge` to fail closed instead.

---

## Real vs mocked

| Layer | Default `demo` | `--judge openminion` | Live Cortensor |
|---|---|---|---|
| Cortensor inference | **Mock** local HTTP server implementing the documented request shapes and response envelopes | **Mock** (task inference is still local) | **Not executed here** — no `CORTENSOR_API_KEY`; code path is `portal` / `router` |
| Semantic judge | **MockJudge** (deterministic, offline) | **Real OpenMinion Agent** on a public OpenAI-compatible model | Optional `guard-judge-cortensor` / `guard-judge-router` |
| OpenMinion SDK | Not used (no model call) | **Real**, pinned `0.1.24` | Same |
| Cost | Local estimate | Local estimate | Local estimate; not Cortensor billing |
| Receipts | Real files with hashes | Real files with hashes | Refuses to fake; `blocked` without key |

The mock is faithful to the docs, with one explicitly marked inference:

- `POST /v1/chat/completions` → OpenAI-compatible shape (docs: "OpenAI-compatible chat completion route").
- `POST /v1/completions` → the gateway envelope quoted above.
- `POST /api/v3/completions/{session_id}` → includes the gateway fields **and**
  a top-level `choices` array. The docs do not print a complete direct-router
  response body; the `choices` array is what OpenMinion's own adapter requires,
  so the mock includes both. This is the only place where the mock follows
  source code rather than a literal doc block.
- `POST /api/v2/validate` → `verdict`, `confidence`, `reasons`, `advice`,
  `evidence` (docs show those fields for validate v2).

No private key, seed phrase, API key or token is committed.

---

## Cost accounting

Cortensor's public docs do not publish a per-token Portal/router price. The
receipt therefore reports a **local estimate**:

```text
cost = prompt_tokens / 1e6 * input_rate + completion_tokens / 1e6 * output_rate
```

Defaults are `$0.10` / `$0.30` per 1M tokens, configurable in
`cortensor_guard.cost.CostModel`. If a provider omits `usage`, the client
estimates tokens from text length and sets `usage.estimated=true`. The label
`local estimate (not Cortensor billing)` is stored in `CostModel.to_dict()` and
shown in the UI. A run stops with `status=budget_exceeded` before the next
attempt once `budget_usd` is reached.

---

## Tests

```bash
pytest -q
# 38 passed
```

Coverage:

| Test file | What it proves |
|---|---|
| `test_validators.py` | exact fields, decimal-vs-cents, missing fields, invalid JSON, enums, booleans, integer arithmetic, JSON extraction from fences/prose |
| `test_engine.py` | success, retry with validator errors in the repair prompt, escalation model, budget stop, judge-failure retry, fail-closed judge, blocked live mode |
| `test_cortensor_client.py` | Portal OpenAI parsing, router v3 parsing, scripted attempt changes, 401 mapping without key leakage, health probe |
| `test_mock_server.py` | health, auth, Portal chat shape, gateway envelope, direct-router shape, validate route, 404 |
| `test_cost.py` | exact cost math, estimated usage flag, no billing claim |
| `test_cli.py` | four demo receipts, saved receipts, blocked live mode, task list, offline doctor |
| `test_web.py` | UI app runs a task and reports metrics |

No test calls the network.

---

## Web UI

`python -m cortensor_guard serve --port 8088` starts a stdlib HTTP server on
`127.0.0.1`. It shows:

- mode / judge / endpoint badges (`MOCK` is explicit);
- runs, success rate, retries, escalations, average latency, estimated cost;
- one-click runs for the three task fixtures;
- a run log and a receipt inspector with every attempt, validator check, judge
  verdict, candidate text and repair prompt.

The UI is intentionally dependency-free: one HTML file, vanilla JS, no build
step. It binds to loopback by default and has no auth; do not expose it.

---

## Repository layout

```
src/cortensor_guard/
  engine.py            retry / escalation / budget / receipts
  validators.py        deterministic contracts
  cortensor.py         Portal, direct-router and mock transports
  mock_server.py       faithful local Cortensor HTTP mock
  openminion_judge.py  Agent + READ_ONLY tool + structured output + subagent
  judge.py             MockJudge / ScriptedJudge / UnavailableJudge
  cost.py              token estimate + cost model
  receipts.py          run log helpers
  cli.py               run / demo / serve / mock-server / doctor
  web.py               stdlib web UI
  static/index.html    run log + metrics UI
tasks/                 three verifiable task fixtures
test/                  38 offline tests
scripts/run_demo.sh    one-command demo
.openminion/agents.example.json
```

---

## Limitations and blockers

1. **The organizers' PR repository is still not published.** The hackathon page
   says the dedicated Hackathon #5 repository "will be added before kickoff",
   but kickoff was 2026-10-16. Searches of the `openminion` and `cortensor`
   GitHub orgs on 2026-11-28 found no `hackathon-5` repository
   (`github.com/openminion/hackathon-5` is 404). The build is therefore
   submitted through the DoraHacks hackathon page; if a PR target appears, the
   same material applies.
2. **No live Cortensor call was made.** The Portal gateway is reachable
   (`/health` 200) but `/v1/models` and completions require an API key. No key
   is available here. The mock is labelled everywhere; the live adapter is
   implemented against the docs and returns a signed `blocked` receipt
   without a key.
3. **No direct router was run.** A router needs `cortensord`, IPFS, node keys
   and a dashboard-created session; that hardware/setup is not present.
4. **Payout risk is real.** 50% of any prize is locked for one month in `$COR`;
   awards are discretionary; the page says identity/eligibility checks *may* be
   required for prize distribution. This is a payout condition, not a
   build-time gate, but it should be confirmed before investing in a final
   video.
5. **OpenMinion rough edges** are recorded in `BUILDING_BLOCKS.md`: the default
   prompt exceeded a free provider's 16k-character limit until the tool
   allowlist was narrowed; `Agent` 0.1.24 has no public `allowed_tools`
   parameter; `forced_tools` did not produce a tool call with the fallback
   strategy in the tested run (`tool_calls=0`), while structured output worked.
6. **The real judge model is not a Cortensor model.** The `guard-judge` profile
   uses a public OpenAI-compatible endpoint so the demo has a real
   model-backed run without a key. The Cortensor Portal/router judge profiles
   are wired but untested without credentials. The receipt says which provider
   was used.

No spending, deposit, staking, token purchase, wallet key use or mainnet
deployment was performed.

---

## License

MIT. See `LICENSE`.

AI assistance is disclosed in `AI_USAGE.md`. The hackathon allows AI-assisted
development; the code, tests and receipts are reproducible.
