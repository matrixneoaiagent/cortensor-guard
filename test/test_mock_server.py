from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from cortensor_guard.mock_server import MockCortensorServer


@pytest.fixture()
def server():
    with MockCortensorServer() as running:
        yield running


def _request(url, *, method="GET", payload=None, headers=None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_health_and_models(server):
    status, health = _request(f"{server.base_url}/health")
    assert status == 200
    assert health["status"] == "ok"
    assert "oss-20b" in [item["alias"] for item in health["models"]]

    status, error = _request(f"{server.base_url}/v1/models")
    assert status == 401
    assert error["error"]["code"] == "missing_api_key"

    status, models = _request(
        f"{server.base_url}/v1/models",
        headers={"Authorization": "Bearer mock-key"},
    )
    assert status == 200
    assert {item["id"] for item in models["data"]} >= {"oss-20b", "oss-120b", "gemma4", "qwen"}


def test_portal_chat_shape(server):
    status, body = _request(
        f"{server.base_url}/v1/chat/completions",
        method="POST",
        headers={"Authorization": "Bearer mock-key"},
        payload={
            "model": "oss-20b",
            "messages": [{"role": "user", "content": "TASK invoice-extract"}],
        },
    )
    assert status == 200
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["message"]["role"] == "assistant"
    assert "Northwind" in body["choices"][0]["message"]["content"]
    assert body["usage"]["total_tokens"] > 0


def test_gateway_envelope_shape(server):
    status, body = _request(
        f"{server.base_url}/v1/completions",
        method="POST",
        headers={"Authorization": "Bearer mock-key"},
        payload={"model": "oss-20b", "prompt": "TASK invoice-extract"},
    )
    assert status == 200
    assert body["status"] == "ok"
    assert body["request_id"].startswith("req_mock_")
    assert body["router_pool"] == "mock"
    assert body["data"]["choices"][0]["message"]["content"]
    assert body["error"] is None


def test_direct_router_shape_and_scripted_attempts(server):
    url = f"{server.base_url}/api/v3/completions/68"
    headers = {
        "Authorization": "Bearer mock-key",
        "X-Mock-Scenario": "retry",
        "X-Mock-Task": "support-triage",
    }
    status, first = _request(
        url, method="POST", headers={**headers, "X-Mock-Attempt": "1"}, payload={"prompt": "TASK support-triage"}
    )
    assert status == 200
    assert first["status"] == "ok"
    assert first["session_id"] == 68
    assert first["choices"][0]["message"]["content"].startswith("{")
    assert "shipping" in first["choices"][0]["message"]["content"]

    status, second = _request(
        url, method="POST", headers={**headers, "X-Mock-Attempt": "2"}, payload={"prompt": "TASK support-triage"}
    )
    assert status == 200
    assert "billing" in second["choices"][0]["message"]["content"]


def test_validate_route(server):
    status, body = _request(
        f"{server.base_url}/api/v2/validate",
        method="POST",
        headers={"Authorization": "Bearer mock-key"},
        payload={"claim": {"type": "api_result", "output": "candidate"}},
    )
    assert status == 200
    assert body["verdict"] == "VALID"
    assert body["confidence"] > 0


def test_404_is_json(server):
    status, body = _request(f"{server.base_url}/nope")
    assert status == 404
    assert body["error"]["code"] == "not_found"
