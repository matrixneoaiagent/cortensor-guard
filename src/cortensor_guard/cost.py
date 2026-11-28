"""Cost accounting.

Cortensor's public docs do not publish a per-token price for Portal/router
inference, so this module never claims to know the real bill. It computes a
clearly-labelled local estimate from token counts at configurable rates, and
records whether usage came from the provider or was estimated from text length.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import Usage


@dataclass(frozen=True)
class CostModel:
    input_usd_per_million: float = 0.10
    output_usd_per_million: float = 0.30
    label: str = "local estimate (not Cortensor billing)"

    def estimate(self, usage: Usage) -> float:
        cost = (
            usage.prompt_tokens / 1_000_000 * self.input_usd_per_million
            + usage.completion_tokens / 1_000_000 * self.output_usd_per_million
        )
        return round(cost, 10)

    def to_dict(self) -> dict[str, object]:
        return {
            "input_usd_per_million": self.input_usd_per_million,
            "output_usd_per_million": self.output_usd_per_million,
            "label": self.label,
        }


def estimate_usage(prompt: str, completion: str) -> Usage:
    """Fallback token estimate when the provider omits usage.

    Four characters per token is the same rough convention OpenMinion exposes
    as ``session_context_chars_per_token``. It is an estimate, never a bill.
    """

    prompt_tokens = max(1, len(prompt) // 4)
    completion_tokens = max(1, len(completion) // 4)
    return Usage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
        estimated=True,
    )
