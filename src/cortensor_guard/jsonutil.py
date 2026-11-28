"""JSON extraction helpers for model output.

Models often wrap JSON in markdown fences or add a sentence before it. The
validator should see the object, not the prose. This is deliberately strict
about what counts as valid JSON and transparent about failure.
"""

from __future__ import annotations

import json
import re
from typing import Any

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


def extract_json(text: str) -> dict[str, Any] | None:
    """Return the first decodable JSON object in ``text``.

    Order:
    1. try the whole string;
    2. try fenced blocks;
    3. scan for the first ``{`` and use ``raw_decode``.
    """

    if not text or not text.strip():
        return None

    candidates: list[str] = [text.strip()]
    candidates.extend(match.strip() for match in _FENCE_RE.findall(text))

    for candidate in candidates:
        parsed = _try_object(candidate)
        if parsed is not None:
            return parsed

    decoder = json.JSONDecoder()
    for start, character in enumerate(text):
        if character != "{":
            continue
        try:
            value, _end = decoder.raw_decode(text[start:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def _try_object(candidate: str) -> dict[str, Any] | None:
    try:
        value = json.loads(candidate)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def get_path(value: Any, path: str) -> Any:
    """Read a dotted path from nested dicts/lists.

    ``items.0.sku`` is supported. Missing paths raise ``KeyError``.
    """

    current = value
    for part in path.split("."):
        if isinstance(current, dict):
            if part not in current:
                raise KeyError(path)
            current = current[part]
        elif isinstance(current, list):
            try:
                index = int(part)
            except ValueError as exc:
                raise KeyError(path) from exc
            try:
                current = current[index]
            except IndexError as exc:
                raise KeyError(path) from exc
        else:
            raise KeyError(path)
    return current
