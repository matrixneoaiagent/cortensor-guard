from __future__ import annotations

from cortensor_guard.cost import CostModel, estimate_usage
from cortensor_guard.models import Usage


def test_cost_model_exact_math():
    model = CostModel(input_usd_per_million=1.0, output_usd_per_million=2.0)
    usage = Usage(prompt_tokens=1_000_000, completion_tokens=1_000_000)
    assert model.estimate(usage) == 3.0


def test_cost_model_small_usage():
    model = CostModel(input_usd_per_million=0.10, output_usd_per_million=0.30)
    usage = Usage(prompt_tokens=1000, completion_tokens=1000)
    assert model.estimate(usage) == 0.0004


def test_estimate_usage_is_labelled():
    usage = estimate_usage("a" * 400, "b" * 200)
    assert usage.prompt_tokens == 100
    assert usage.completion_tokens == 50
    assert usage.total_tokens == 150
    assert usage.estimated is True


def test_cost_model_label_never_claims_billing():
    payload = CostModel().to_dict()
    assert "not Cortensor billing" in payload["label"]
