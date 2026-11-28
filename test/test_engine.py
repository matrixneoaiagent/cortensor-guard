from __future__ import annotations

from pathlib import Path

import pytest

from cortensor_guard.cortensor import CortensorClient, CortensorConfig
from cortensor_guard.engine import GuardEngine
from cortensor_guard.judge import MockJudge, ScriptedJudge, UnavailableJudge
from cortensor_guard.mock_server import MockCortensorServer
from cortensor_guard.models import JudgeVerdict
from cortensor_guard.tasks import load_task


@pytest.fixture()
def server():
    with MockCortensorServer() as running:
        yield running


def engine_for(server, tmp_path: Path, *, judge=None, budget: float = 1.0, require_judge: bool = False):
    config = CortensorConfig(mode="mock", base_url=server.base_url)
    return GuardEngine(
        CortensorClient(config),
        judge or MockJudge(),
        runs_dir=tmp_path,
        budget_usd=budget,
        require_judge=require_judge,
    )


def test_success_receipt_is_saved_and_hashed(server, tmp_path):
    engine = engine_for(server, tmp_path)
    receipt = engine.run(load_task("invoice-extract"), scenario="success")
    assert receipt.status == "success"
    assert len(receipt.attempts) == 1
    assert receipt.recovered_by == "none"
    assert receipt.escalated is False
    assert receipt.total_cost_usd > 0
    assert receipt.cortensor["mock"] is True
    assert len(receipt.receipt_hash) == 64
    saved = tmp_path / f"{receipt.receipt_id}.json"
    assert saved.exists()
    assert (tmp_path / "receipts.jsonl").exists()


def test_validator_failure_triggers_retry_with_errors_in_prompt(server, tmp_path):
    engine = engine_for(server, tmp_path)
    receipt = engine.run(load_task("support-triage"), scenario="retry")
    assert receipt.status == "success"
    assert len(receipt.attempts) == 2
    assert receipt.recovered_by == "retry"
    assert receipt.escalated is False
    second_prompt = receipt.attempts[1].prompt
    assert "Repair the previous answer" in second_prompt
    assert "category" in second_prompt
    assert "shipping" in receipt.attempts[0].response_text


def test_primary_exhaustion_escalates_to_stronger_model(server, tmp_path):
    engine = engine_for(server, tmp_path)
    receipt = engine.run(load_task("refund-math"), scenario="escalate")
    assert receipt.status == "success"
    assert len(receipt.attempts) == 3
    assert receipt.escalated is True
    assert receipt.recovered_by == "escalation"
    assert receipt.attempts[0].phase == "primary"
    assert receipt.attempts[1].phase == "primary"
    assert receipt.attempts[2].phase == "escalation"
    assert receipt.attempts[2].model == "gemma3:27b-gpu"
    assert receipt.final_answer["refund_cents"] == 2910


def test_budget_stops_before_a_second_failing_attempt(server, tmp_path):
    judge = ScriptedJudge(
        [
            JudgeVerdict(status="fail", reasons=["not convincing"], provider="scripted"),
            JudgeVerdict(status="fail", reasons=["still not"], provider="scripted"),
        ]
    )
    engine = engine_for(server, tmp_path, judge=judge, budget=0.0)
    receipt = engine.run(load_task("invoice-extract"), scenario="success")
    assert receipt.status == "budget_exceeded"
    assert len(receipt.attempts) == 1
    assert "budget" in receipt.error.lower()


def test_semantic_judge_failure_triggers_retry(server, tmp_path):
    judge = ScriptedJudge(
        [
            JudgeVerdict(status="fail", reasons=["rubric violation"], provider="scripted"),
            JudgeVerdict(status="pass", reasons=["fixed"], provider="scripted"),
        ]
    )
    engine = engine_for(server, tmp_path, judge=judge)
    receipt = engine.run(load_task("invoice-extract"), scenario="success")
    assert receipt.status == "success"
    assert len(receipt.attempts) == 2
    assert receipt.recovered_by == "retry"
    assert "rubric violation" in receipt.attempts[1].prompt


def test_require_judge_fails_closed_when_judge_is_down(server, tmp_path):
    engine = engine_for(server, tmp_path, judge=UnavailableJudge(), require_judge=True)
    receipt = engine.run(load_task("invoice-extract"), scenario="success")
    assert receipt.status == "failed"
    assert "judge unavailable" in receipt.error


def test_live_mode_without_key_is_blocked_not_faked(tmp_path):
    config = CortensorConfig(mode="portal", api_key="")
    engine = GuardEngine(CortensorClient(config), MockJudge(), runs_dir=tmp_path)
    receipt = engine.run(load_task("invoice-extract"))
    assert receipt.status == "blocked"
    assert "CORTENSOR_API_KEY" in receipt.error
    assert receipt.attempts == []
