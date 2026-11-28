from __future__ import annotations

import pytest

from cortensor_guard.cortensor import (
    CortensorClient,
    CortensorConfig,
    CortensorError,
    config_from_env,
)
from cortensor_guard.mock_server import MockCortensorServer
from cortensor_guard.tasks import load_task


@pytest.fixture()
def server():
    with MockCortensorServer() as running:
        yield running


def test_portal_chat_completions_parse(server):
    config = CortensorConfig(
        mode="portal",
        base_url=f"{server.base_url}/v1",
        api_key="mock-key",
    )
    client = CortensorClient(config)
    response = client.complete(
        "TASK invoice-extract: return JSON",
        model="oss-20b",
        extra_headers={
            "X-Mock-Scenario": "success",
            "X-Mock-Attempt": "1",
            "X-Mock-Task": "invoice-extract",
        },
    )
    assert response.transport == "portal"
    assert "Northwind" in response.text
    assert response.request_id.startswith("chatcmpl-mock-")
    assert response.usage.total_tokens > 0
    assert response.usage.estimated is False


def test_router_v3_completions_parse(server):
    config = CortensorConfig(
        mode="router",
        base_url=server.base_url,
        api_key="mock-key",
        session_id=68,
    )
    client = CortensorClient(config)
    response = client.complete(
        "TASK support-triage: return JSON",
        model="qwen3:8b-gpu",
        extra_headers={
            "X-Mock-Scenario": "retry",
            "X-Mock-Attempt": "1",
            "X-Mock-Task": "support-triage",
        },
    )
    assert response.transport == "router"
    assert "shipping" in response.text
    assert response.request_id.startswith("req_mock_")
    assert response.model == "qwen3:8b-gpu"


def test_router_response_changes_with_attempt(server):
    config = CortensorConfig(
        mode="router", base_url=server.base_url, api_key="mock-key"
    )
    client = CortensorClient(config)
    first = client.complete(
        "TASK support-triage",
        model="qwen3:8b-gpu",
        extra_headers={
            "X-Mock-Scenario": "retry",
            "X-Mock-Attempt": "1",
            "X-Mock-Task": "support-triage",
        },
    )
    second = client.complete(
        "TASK support-triage",
        model="qwen3:8b-gpu",
        extra_headers={
            "X-Mock-Scenario": "retry",
            "X-Mock-Attempt": "2",
            "X-Mock-Task": "support-triage",
        },
    )
    assert "shipping" in first.text
    assert "billing" in second.text


def test_auth_error_is_typed_and_does_not_leak_key(server):
    config = CortensorConfig(
        mode="router", base_url=server.base_url, api_key="super-secret-key"
    )
    client = CortensorClient(config)
    with pytest.raises(CortensorError) as excinfo:
        client.complete("hello", model="qwen3:8b-gpu")
    assert excinfo.value.status == 401
    assert excinfo.value.code == "missing_api_key"
    assert "super-secret-key" not in str(excinfo.value)


def test_missing_live_key_fails_closed():
    config = CortensorConfig(mode="portal", api_key="")
    client = CortensorClient(config)
    with pytest.raises(CortensorError) as excinfo:
        client.complete("hello", model="oss-20b")
    assert excinfo.value.code == "missing_api_key"


def test_health_probe(server):
    client = CortensorClient(CortensorConfig(mode="router", base_url=server.base_url))
    health = client.health()
    assert health["status"] == "ok"


def test_mock_scenario_is_deterministic_for_task(server):
    task = load_task("refund-math")
    config = CortensorConfig(mode="router", base_url=server.base_url, api_key="mock-key")
    client = CortensorClient(config)
    response = client.complete(
        task.prompt,
        model=task.primary_model,
        extra_headers={
            "X-Mock-Scenario": "escalate",
            "X-Mock-Attempt": "3",
            "X-Mock-Task": task.id,
        },
    )
    assert '"refund_cents":2910' in response.text.replace(" ", "")


def test_live_defaults_use_documented_model_names(monkeypatch):
    monkeypatch.delenv("CORTENSOR_MODEL", raising=False)
    monkeypatch.delenv("CORTENSOR_ESCALATION_MODEL", raising=False)
    monkeypatch.delenv("CORTENSOR_BASE_URL", raising=False)
    monkeypatch.delenv("CORTENSOR_ROUTER_URL", raising=False)

    portal = config_from_env("portal")
    assert portal.model == "oss-20b"
    assert portal.escalation_model == "oss-120b"

    router = config_from_env("router")
    assert router.model == "qwen3:8b-gpu"
    assert router.escalation_model == "gemma3:27b-gpu"
