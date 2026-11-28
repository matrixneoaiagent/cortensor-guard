# AI usage disclosure

The hackathon allows AI-assisted development, but participants should be able
to explain and demonstrate what they built. This file records how AI was used
and what was verified independently.

## Tooling

- Built in an OpenCode session with a large language model as a coding
  assistant.
- The assistant proposed code, wrote files, ran tests, and drafted docs.
- The human operator (the session owner) directed the scope, reviewed the
  output, and is responsible for the final submission.

## What was AI-assisted

- Repository scaffolding, dataclasses, validators, mock server, CLI and web UI.
- Drafting the README, `SUBMISSION.md`, `BUILDING_BLOCKS.md` and this file.
- Test generation and debugging.
- Research summarization of the Cortensor/OpenMinion docs.

## What was verified by execution, not by the model

- `pytest -q` → **37 passed** in this environment.
- `python -m cortensor_guard demo` → four JSON envelopes: success, retry,
  escalation, mock-vs-live.
- `python -m cortensor_guard doctor` → Python 3.13.18, OpenMinion 0.1.24,
  Cortensor gateway `/health` 200 with pools `gemma4`, `oss-120b`, `oss-20b`,
  `qwen`, mock contract OK.
- `python -m cortensor_guard run --task invoice-extract --judge openminion` →
  a real OpenMinion `Agent` run with `run_state=completed`, session id, run id
  and `stats.llm_calls=3`; the judge returned a typed `SemanticVerdict`.
- `GET https://api.cortensor.app/health` → 200 `{"status":"ok",...}`.
- `GET https://api.cortensor.app/v1/models` and `POST /v1/chat/completions`
  without a key → 401 `missing_api_key`. This is why live Cortensor is not
  claimed.

All receipts in `runs/` are produced by the code, not hand-written. The mock
server is labelled `X-Mock-Cortensor: true` and `router_pool: "mock"`; the
README's real-vs-mocked table is the authority.

## What was not done

- No live Cortensor Portal or direct-router inference was executed (no
  `CORTENSOR_API_KEY`, no router node/session).
- No spending, deposit, staking, token purchase, wallet key use or mainnet
  deployment.
- No fabricated balances, addresses, request ids, platform responses or
  prize claims.
- No private keys, seed phrases, passwords or API keys were written to the
  repository or to prompts sent to a model.
- No bug report or fix PR was filed for the OpenMinion findings. The bonus
  requires team acknowledgment first; the findings are candidates only.

## External model disclosure

The optional real judge profile `guard-judge` sends synthetic task text to a
public OpenAI-compatible endpoint (`https://text.pollinations.ai/openai`) for
the demo. The task fixtures contain no personal data. The receipt records the
provider label. A user who does not want this can use `--judge mock` (default),
`guard-judge-ollama` locally, or `guard-judge-cortensor` with a Portal key.

## Source discipline

Every Cortensor endpoint, model name and response shape used in code is tied
to a URL in the README's "Cortensor integration (verified facts)" table. Where
the docs do not specify a body (the direct-router completion response), the
README says so and the mock includes the fields OpenMinion's own adapter
requires, citing the source file. No endpoint was invented.

## Responsibility

The human submitter should:

1. re-read `README.md` and `BUILDING_BLOCKS.md` and be able to explain the
   retry/escalation loop and the OpenMinion `Agent` call;
2. run `pytest -q` and the demo once on their machine;
3. record the video with their own voice;
4. confirm the submission repository and payout conditions with the
   organizers;
5. replace the placeholder repo/video URLs in `SUBMISSION.md` with real ones.
