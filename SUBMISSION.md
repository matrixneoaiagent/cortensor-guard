# Submission — Cortensor Hackathon #5 (DoraHacks 2418)

**Project:** Cortensor Guard
**Tagline:** Verifiable inference routing for Cortensor — deterministic checks, retry, escalation, auditable receipts.
**Hackathon:** Cortensor Hackathon #5, builder round for Cortensor Mainnet Full Alpha.
**Deadline:** 2026-12-19 07:59 UTC (2026-12-18 Pacific).
**Prize pool:** $1,150 in `$COR` equivalent — 1st $500, 2nd $300, 3rd $200, 4th $100, 5th $50. 50% liquid, 50% in a one-month Cortensor staking lock.
**Status:** code, tests, demo, web UI and documents are ready. Two external
items remain: publish the public repo, record the 1–5 minute video, and find
the dedicated Hackathon #5 submission repository (not published as of
2026-11-28).

---

## 1. Track fit

The hackathon does not publish separate formal tracks; it is one builder round
with tags `agentic`, `openai`, `sdk`. The closest fit is:

> **Agentic applications / OpenMinion SDK** — a small, working agent that uses
> the 0.1 Python SDK as a meaningful part of its runtime and tests
> OpenMinion's execution, tools, permissions, sessions, structured output and
> diagnostics.

Cortensor Guard is not a generic chatbot. It is a reliability layer for
Cortensor inference: it makes a network response checkable, retries with the
validator's exact errors, escalates to a stronger model, and produces a
receipt that a reviewer can audit. That directly exercises the hackathon's
"agent execution, models, tools, permissions, sessions, memory, skills, tasks,
delegation, and diagnostics" brief, and it feeds back concrete OpenMinion
rough edges.

### Scoring map

| Criterion (weight) | How this entry addresses it |
|---|---|
| Working functionality and useful outcome (25%) | `python -m cortensor_guard demo` runs three real workflows end-to-end; 37 offline tests; web UI + receipts |
| Meaningful OpenMinion SDK usage (20%) | `Agent`, `@tool(min_scope="READ_ONLY")`, `output_type` structured validation, sessions, `subagent`, run diagnostics; native Cortensor provider profiles |
| Reproducibility and demo quality (20%) | one-command demo, fixture tasks, mock server, deterministic tests, 2–3 min video shot list, no secrets |
| Building-block findings and improvement feedback (25%) | `BUILDING_BLOCKS.md`: 6 reproducible rough edges, including `forced_tools` not forcing and the 18k-char prompt / 16k provider limit |
| Relevance to Cortensor builder workflows (10%) | validation, retries, escalation, cost/latency receipts are exactly what a router/Portal builder needs before trusting an inference response |

Bonus potential: the `BUILDING_BLOCKS.md` bug-report candidates are original
and reproducible. They are **not** filed issues or PRs yet; the hackathon
requires team acknowledgment and a substantive fix PR before the bonus
qualifies. Do not claim the bonus.

---

## 2. Proposed DoraHacks fields

The DoraHacks form changes; these are the values to paste, not a claim that
the form has exactly these labels.

| Field | Value |
|---|---|
| Project name | **Cortensor Guard** |
| Tagline | **Verifiable inference routing for Cortensor: deterministic checks, retry, escalation and auditable receipts.** |
| Track / category | Agentic applications · OpenMinion SDK |
| GitHub repository | `https://github.com/<your-org>/cortensor-guard` — **fill after publishing; do not invent** |
| Demo video | `https://...` — 1–5 minutes, public (YouTube/Drive/Loom) |
| Live demo / UI | optional screenshot or short clip of `python -m cortensor_guard serve` |
| Built with | Python 3.12+, OpenMinion 0.1.24, Cortensor Portal / direct-router HTTP API, standard-library HTTP server, pytest |
| Team | one builder; designate one payout recipient if selected |
| Contact | DoraHacks account / Discord |

### Short description (paste-ready, ~130 words)

> Cortensor Guard is a verifiable inference router for Cortensor. It sends a
> structured task to Cortensor, checks the answer against an exact
> deterministic contract, and asks an OpenMinion 0.1 agent for a typed
> semantic verdict. When validation fails, it feeds the exact errors into a
> bounded repair prompt, retries, and escalates to a stronger model. Every run
> produces a SHA-256 receipt with each attempt, candidate, validator check,
> judge verdict, token count, latency and a labelled cost estimate. The repo
> includes a CLI, a run-log web UI, 37 offline tests, and a faithful local mock
> of the documented Cortensor Portal/router shapes so the demo works without a
> key. Live mode uses `CORTENSOR_API_KEY` and refuses to fake a result when the
> key is missing. Building-block findings include a 16k-character provider
> limit, missing public `allowed_tools`, and `forced_tools` not forcing a call.

### Longer description (paste-ready, ~300 words)

> Cortensor routes inference across miners and validators, but a single model
> response is not an auditable workflow. Cortensor Guard is a small
> reliability layer for that gap. A task fixture declares a prompt, an exact
> expected contract, a rubric, a primary model and an escalation model.
> The guard sends the task through Cortensor's documented HTTP API, parses the
> candidate, and runs deterministic checks: required fields, exact values,
> enums, integer arithmetic and forbidden content. Only if those pass does an
> OpenMinion 0.1 agent perform a semantic review with a READ_ONLY
> `read_task_spec` tool and a typed `SemanticVerdict` output. On failure, the
> guard builds a repair prompt from the validator/judge errors, retries, and
> then escalates to a stronger model. Each run writes a JSON receipt with the
> full attempt history, prompts, candidates, checks, judge verdict, request
> ids, token usage, latency and a clearly labelled cost estimate; the receipt
> is SHA-256 hashed.
>
> The default demo is offline and deterministic: a local mock implements the
> documented Portal `/v1/chat/completions`, gateway `/v1/completions`, direct
> router `/api/v3/completions/{session_id}` and `/api/v2/validate` shapes.
> Live mode is implemented for the hosted Portal and a direct router, requires
> `CORTENSOR_API_KEY`, and returns a `blocked` receipt instead of inventing a
> live result. The OpenMinion judge can run on a public OpenAI-compatible
> endpoint, local Ollama, or the native Cortensor Portal/router providers. The
> repo includes 37 offline tests, a CLI, a web UI with a run log and metrics,
> and a `BUILDING_BLOCKS.md` report with reproducible findings.

---

## 3. Submission checklist (from the hackathon page)

| Requirement | Where |
|---|---|
| Public source repository | **TODO:** publish this repo; no remote is configured in this workspace |
| README with setup and run instructions | `README.md` |
| Short explanation of the OpenMinion SDK workflow | `README.md` § OpenMinion integration; `BUILDING_BLOCKS.md` |
| One working example | `python -m cortensor_guard demo`; `tasks/*.json`; `runs/*.json` |
| 1–5 minute demo video | **TODO:** record from the shot list below |
| Building Blocks Tested note | `BUILDING_BLOCKS.md` § 1–3 |
| What We Learned note with actionable feedback | `BUILDING_BLOCKS.md` § 2 and § 4 |
| Bug report + substantive fix PR (optional bonus) | Not filed. Candidates in `BUILDING_BLOCKS.md` § 5. Needs team acknowledgment first. |

Submission mechanics from the page: "Link your public project and submission
materials in a pull request to the dedicated Hackathon #5 repository. The
repository URL will be added before kickoff."

**Blocker:** as of 2026-11-28 the URL is still not on the DoraHacks page or the
GitBook, and searches of the `openminion` and `cortensor` GitHub orgs do not
find a `hackathon-5` repository. Kickoff was 2026-10-16. Confirm the target
repo in the Cortensor Discord before opening the PR.

---

## 4. Video shot list (2–3 minutes)

Record at 1280×720 or higher. Show the terminal and the web UI. Do not cut
away from a failing run to hide it; the retry and escalation are the product.

| Time | Shot | Command / action | What to say |
|---|---|---|---|
| 0:00–0:15 | Title + problem | `python -m cortensor_guard list-tasks` | "Cortensor gives you inference; it does not give you a checkable workflow. One bad decimal can poison a finance pipeline." |
| 0:15–0:35 | Architecture | show README ASCII diagram | "Task → Cortensor → deterministic validator → OpenMinion judge → repair/retry → escalation → receipt." |
| 0:35–1:05 | Success | `python -m cortensor_guard demo --pretty` (first envelope) | Point at `attempts: 1`, `validation.passed: true`, `receipt_hash`. |
| 1:05–1:35 | Validator failure → retry | same demo, `retry` envelope | "The first answer used 1,249,500 cents instead of 124,950. The validator caught it; the second prompt contains the exact error; attempt 2 passes." |
| 1:35–2:05 | Escalation | same demo, `escalation` envelope | "Primary model fails twice; the guard escalates to `gemma3:27b-gpu`; attempt 3 passes. `recovered_by=escalation`." |
| 2:05–2:25 | Web UI + metrics | `python -m cortensor_guard serve --port 8088`, open UI, click a task | Show run log, success rate, retries, escalation count, cost estimate, receipt inspector. |
| 2:25–2:45 | Real OpenMinion run | `python -m cortensor_guard run --task invoice-extract --judge openminion` | Show `judge.provider=openminion`, `openminion_version=0.1.24`, session/run ids, `stats.llm_calls=3`. |
| 2:45–3:00 | Honesty + close | show `mock_vs_live` envelope and `README` real-vs-mocked table | "This is mocked Cortensor by default; live Portal mode needs a key and refuses to fake it. OpenMinion findings are in BUILDING_BLOCKS.md." |

If the video must be under 3 minutes, cut the web UI section to 15 seconds and
keep the retry/escalation receipts. The most important evidence is the
`retry` and `escalation` envelopes plus the real OpenMinion receipt.

### Pre-record checklist

- [ ] `pytest -q` shows 37 passed.
- [ ] `python -m cortensor_guard demo` exits 0 and prints four envelopes.
- [ ] `python -m cortensor_guard serve` opens on loopback and shows metrics.
- [ ] `.openminion/agents.json` exists and `--judge openminion` works.
- [ ] Terminal font is readable; hide any real API key in the environment.
- [ ] The `mock_vs_live` envelope shows `has_api_key: false` unless a key is
      actually configured.
- [ ] Video is 1–5 minutes, public, and linked in the PR.

---

## 5. PR package

When the dedicated repository is known, the PR should contain:

```text
submissions/cortensor-guard/
  README.md            # project summary + links
  SUBMISSION.md        # this file
  BUILDING_BLOCKS.md   # required findings
  demo-video.url       # public video link
```

and link to the public source repo. If the organizers prefer a single
Markdown file, paste § 2's longer description plus the links.

Suggested PR title:

```text
Cortensor Guard — verifiable inference routing with OpenMinion 0.1
```

Suggested PR body:

```markdown
## Cortensor Guard
Verifiable inference router for Cortensor: deterministic checks → OpenMinion
semantic judge → retry → escalation → hash-signed receipt.

- Repo: <public URL>
- Video: <public URL>
- OpenMinion 0.1.24 (pinned)
- 37 offline tests; mock Cortensor by default; live mode fails closed without
  CORTENSOR_API_KEY
- Building Blocks Tested / What We Learned: BUILDING_BLOCKS.md

No spending, deposit, staking, wallet keys or mainnet deployment.
```

---

## 6. Blockers and conditions

1. **Dedicated submission repo missing.** Confirm in Discord/with the team.
   Without it the PR cannot be opened.
2. **Public repo not published.** This workspace has no remote; do not invent a
   GitHub URL. The orchestrator/user must create the public repo and push.
3. **Video not recorded.** Shot list above; requires a human voice/screen
   recording.
4. **No live Cortensor key.** The demo is mock, explicitly labelled. Live mode
   is implemented but not executed here. If a key is provided, run
   `--mode portal` once and replace the "not executed" line in the README with
   the real request id and latency.
5. **Payout risk.** 50% of any prize is locked for one month in `$COR`; awards
   are discretionary; the page says identity/eligibility checks *may* be
   required for prize distribution. This is not a build-time KYC gate, but
   confirm it before spending time on the final video.
6. **No bug-fix bonus claimed.** The findings are candidates; the bonus needs
   team acknowledgment plus a substantive fix PR.

No fabricated addresses, receipts, balances or platform responses are used in
this submission. The mock is labelled everywhere and the live path refuses to
run without credentials.
