"""Cortensor HTTP clients.

Three transports are supported, all documented:

- ``portal``: hosted OpenAI-compatible gateway, ``POST /v1/chat/completions``.
- ``router``: direct router, ``POST /api/v3/completions/{session_id}``.
- ``mock``: same router path served by :mod:`cortensor_guard.mock_server`.

The response normalizer is deliberately tolerant because Cortensor exposes
both an OpenAI-style body and a gateway envelope. See README "Cortensor
integration" for the exact doc URLs and the verified shapes.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from .cost import estimate_usage
from .models import CortensorResponse, Usage


class CortensorError(RuntimeError):
    """A Cortensor transport or protocol error with a safe message."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "cortensor_error",
        status: int = 0,
        request_id: str = "",
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.request_id = request_id
        self.retryable = retryable


@dataclass
class CortensorConfig:
    mode: str = "mock"
    base_url: str = ""
    api_key: str = ""
    session_id: int = 68
    model: str = "oss-20b"
    escalation_model: str = "oss-120b"
    timeout_seconds: int = 120
    mock_key: str = "mock-key"

    def resolved_base_url(self) -> str:
        if self.base_url:
            return self.base_url.rstrip("/")
        if self.mode == "portal":
            return "https://api.cortensor.app/v1"
        return "http://127.0.0.1:5010"

    def resolved_key(self) -> str:
        if self.api_key:
            return self.api_key
        if self.mode == "mock":
            return self.mock_key
        return ""

    def validate(self) -> None:
        if self.mode not in {"mock", "portal", "router"}:
            raise CortensorError(
                f"unknown Cortensor mode {self.mode!r}; expected mock, portal or router",
                code="invalid_mode",
            )
        if self.mode != "mock" and not self.resolved_key():
            raise CortensorError(
                "CORTENSOR_API_KEY is required for live mode; use --mode mock or set the key",
                code="missing_api_key",
                status=401,
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "base_url": self.resolved_base_url(),
            "session_id": self.session_id,
            "model": self.model,
            "escalation_model": self.escalation_model,
            "timeout_seconds": self.timeout_seconds,
            "has_api_key": bool(self.resolved_key()),
        }


def config_from_env(mode: str | None = None) -> CortensorConfig:
    resolved_mode = (mode or os.environ.get("GUARD_MODE") or "mock").strip().lower()
    if resolved_mode == "live":
        resolved_mode = "portal" if os.environ.get("CORTENSOR_API_KEY") else "router"
    base_url = ""
    if resolved_mode == "portal":
        base_url = os.environ.get("CORTENSOR_BASE_URL", "").strip()
    elif resolved_mode == "router":
        base_url = os.environ.get("CORTENSOR_ROUTER_URL", "").strip() or os.environ.get(
            "CORTENSOR_BASE_URL", ""
        ).strip()
    elif resolved_mode == "mock":
        base_url = os.environ.get("GUARD_MOCK_URL", "").strip()
    default_model = "oss-20b" if resolved_mode == "portal" else "qwen3:8b-gpu"
    default_escalation = (
        "oss-120b" if resolved_mode == "portal" else "gemma3:27b-gpu"
    )
    return CortensorConfig(
        mode=resolved_mode,
        base_url=base_url,
        api_key=os.environ.get("CORTENSOR_API_KEY", "").strip(),
        session_id=int(os.environ.get("CORTENSOR_SESSION_ID", "68") or 68),
        model=os.environ.get("CORTENSOR_MODEL", default_model).strip()
        or default_model,
        escalation_model=(
            os.environ.get("CORTENSOR_ESCALATION_MODEL", default_escalation).strip()
            or default_escalation
        ),
        timeout_seconds=int(os.environ.get("CORTENSOR_TIMEOUT_SECONDS", "120") or 120),
    )


@dataclass
class CortensorClient:
    config: CortensorConfig
    _last_request_id: str = field(default="", init=False)

    def complete(
        self,
        prompt: str,
        *,
        model: str,
        session_id: int | None = None,
        max_tokens: int = 512,
        temperature: float = 0.0,
        extra_headers: dict[str, str] | None = None,
    ) -> CortensorResponse:
        self.config.validate()
        started = time.perf_counter()
        if self.config.mode == "portal":
            text, raw, request_id, usage = self._portal_complete(
                prompt,
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                extra_headers=extra_headers,
            )
        else:
            text, raw, request_id, usage = self._router_complete(
                prompt,
                model=model,
                session_id=session_id or self.config.session_id,
                max_tokens=max_tokens,
                temperature=temperature,
                extra_headers=extra_headers,
            )
        latency_ms = int((time.perf_counter() - started) * 1000)
        if usage is None:
            usage = estimate_usage(prompt, text)
        self._last_request_id = request_id
        return CortensorResponse(
            text=text,
            model=str(raw.get("model") or model),
            request_id=request_id,
            latency_ms=latency_ms,
            usage=usage,
            raw=raw,
            transport=self.config.mode,
        )

    def _portal_complete(
        self,
        prompt: str,
        *,
        model: str,
        max_tokens: int,
        temperature: float,
        extra_headers: dict[str, str] | None,
    ) -> tuple[str, dict[str, Any], str, Usage | None]:
        base = self.config.resolved_base_url()
        if not base.endswith("/v1"):
            base = f"{base}/v1"
        url = f"{base}/chat/completions"
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
        }
        raw = self._post_json(url, payload, extra_headers=extra_headers)
        text = _extract_text(raw)
        if not text:
            raise CortensorError(
                "Cortensor Portal response contained no text",
                code="empty_response",
                request_id=_extract_request_id(raw),
                retryable=True,
            )
        return (
            text,
            raw,
            _extract_request_id(raw),
            _extract_usage(raw),
        )

    def _router_complete(
        self,
        prompt: str,
        *,
        model: str,
        session_id: int,
        max_tokens: int,
        temperature: float,
        extra_headers: dict[str, str] | None,
    ) -> tuple[str, dict[str, Any], str, Usage | None]:
        base = self.config.resolved_base_url()
        url = f"{base}/api/v3/completions/{session_id}"
        payload = {
            "prompt": prompt,
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "timeout": max(30, self.config.timeout_seconds),
            "precommit_timeout": max(15, self.config.timeout_seconds // 2),
            "stream": False,
        }
        raw = self._post_json(url, payload, extra_headers=extra_headers)
        text = _extract_text(raw)
        if not text:
            raise CortensorError(
                "Cortensor router response contained no text",
                code="empty_response",
                request_id=_extract_request_id(raw),
                retryable=True,
            )
        return (
            text,
            raw,
            _extract_request_id(raw),
            _extract_usage(raw),
        )

    def _post_json(
        self,
        url: str,
        payload: dict[str, Any],
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "cortensor-guard/0.1",
        }
        key = self.config.resolved_key()
        if key:
            headers["Authorization"] = f"Bearer {key}"
        if extra_headers:
            headers.update(extra_headers)
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(
                request, timeout=self.config.timeout_seconds
            ) as response:
                raw_body = response.read()
        except urllib.error.HTTPError as exc:
            raw_body = exc.read()
            parsed = _safe_json(raw_body)
            error = parsed.get("error") if isinstance(parsed, dict) else None
            if isinstance(error, dict):
                message = str(error.get("message", "HTTP error"))
                code = str(error.get("code", "http_error"))
            else:
                message = f"HTTP {exc.code}"
                code = "http_error"
            raise CortensorError(
                message,
                code=code,
                status=exc.code,
                request_id=_extract_request_id(parsed if isinstance(parsed, dict) else {}),
                retryable=exc.code in {429, 500, 502, 503, 504},
            ) from None
        except urllib.error.URLError as exc:
            raise CortensorError(
                f"could not reach Cortensor at {url}: {exc.reason}",
                code="transport_error",
                retryable=True,
            ) from None
        except TimeoutError:
            raise CortensorError(
                f"Cortensor request timed out after {self.config.timeout_seconds}s",
                code="timeout",
                retryable=True,
            ) from None

        parsed = _safe_json(raw_body)
        if not isinstance(parsed, dict):
            raise CortensorError(
                "Cortensor returned a non-JSON body",
                code="invalid_response",
                retryable=False,
            )
        if parsed.get("status") == "failed":
            error = parsed.get("error") if isinstance(parsed.get("error"), dict) else {}
            raise CortensorError(
                str(error.get("message", "Cortensor reported failure")),
                code=str(error.get("code", "gateway_failed")),
                request_id=_extract_request_id(parsed),
                retryable=True,
            )
        return parsed

    def health(self) -> dict[str, Any]:
        """Public liveness probe (no auth for Portal /health or router ping)."""

        base = self.config.resolved_base_url()
        url = f"{base}/health" if self.config.mode == "portal" else f"{base}/api/v1/ping"
        request = urllib.request.Request(
            url, headers={"Accept": "application/json"}, method="GET"
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                parsed = _safe_json(response.read())
        except (urllib.error.URLError, TimeoutError, urllib.error.HTTPError) as exc:
            raise CortensorError(
                f"health probe failed for {url}: {exc}",
                code="health_failed",
            ) from None
        return parsed if isinstance(parsed, dict) else {"raw": parsed}


def _safe_json(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8", errors="replace"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}


def _extract_text(raw: dict[str, Any]) -> str:
    """Find the assistant text across OpenAI, router and gateway envelopes."""

    choices = raw.get("choices")
    if not isinstance(choices, list):
        data = raw.get("data")
        choices = data.get("choices") if isinstance(data, dict) else None
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            message = first.get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str) and content.strip():
                    return content.strip()
            for key in ("text", "output_text"):
                value = first.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()

    for key in ("response", "text", "output_text", "completion"):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    data = raw.get("data")
    if isinstance(data, dict):
        for key in ("response", "text", "output_text", "completion"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def _extract_request_id(raw: dict[str, Any]) -> str:
    for key in ("request_id", "id"):
        value = raw.get(key)
        if isinstance(value, str) and value:
            return value
    data = raw.get("data")
    if isinstance(data, dict):
        for key in ("request_id", "id"):
            value = data.get(key)
            if isinstance(value, str) and value:
                return value
    return ""


def _extract_usage(raw: dict[str, Any]) -> Usage | None:
    usage = raw.get("usage")
    if not isinstance(usage, dict):
        data = raw.get("data")
        usage = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return None
    prompt = _as_int(usage.get("prompt_tokens"))
    completion = _as_int(usage.get("completion_tokens"))
    total = _as_int(usage.get("total_tokens")) or prompt + completion
    if prompt == 0 and completion == 0 and total == 0:
        return None
    return Usage(
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=total,
        estimated=False,
    )


def _as_int(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0
