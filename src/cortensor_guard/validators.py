"""Deterministic validators.

The point of this module is to make "the model was right" checkable without
another model. Each task declares an ``expected`` object; the validator
checks required keys, exact values, enums, numeric tolerances and forbidden
substrings, and returns explicit errors that can be fed back into a repair
prompt.
"""

from __future__ import annotations

from typing import Any

from .jsonutil import get_path
from .models import TaskSpec, ValidationResult


def validate_task(task: TaskSpec, parsed: dict[str, Any] | None) -> ValidationResult:
    """Validate ``parsed`` against ``task.expected``.

    Supported ``expected`` keys:

    - ``required``: list of dotted paths that must exist
    - ``fields``: mapping dotted path -> exact expected value
    - ``enums``: mapping dotted path -> list of allowed values
    - ``numbers``: mapping dotted path -> {value, tolerance} (absolute)
    - ``forbidden``: list of substrings that must not appear in the JSON text
    - ``types``: mapping dotted path -> "str" | "int" | "float" | "bool" | "list" | "dict"
    """

    errors: list[str] = []
    checks: list[dict[str, Any]] = []

    if parsed is None:
        return ValidationResult(
            passed=False,
            errors=["response is not valid JSON object"],
            checks=[{"name": "json_object", "passed": False, "detail": "no object"}],
        )

    checks.append({"name": "json_object", "passed": True, "detail": "parsed"})

    for path in task.expected.get("required", []):
        try:
            get_path(parsed, path)
            checks.append({"name": f"required:{path}", "passed": True, "detail": ""})
        except KeyError:
            errors.append(f"missing required field: {path}")
            checks.append(
                {"name": f"required:{path}", "passed": False, "detail": "missing"}
            )

    for path, expected_value in task.expected.get("fields", {}).items():
        try:
            actual = get_path(parsed, path)
        except KeyError:
            errors.append(f"missing field for exact check: {path}")
            checks.append(
                {"name": f"field:{path}", "passed": False, "detail": "missing"}
            )
            continue
        if actual != expected_value:
            errors.append(
                f"{path} must equal {expected_value!r}, got {actual!r}"
            )
            checks.append(
                {
                    "name": f"field:{path}",
                    "passed": False,
                    "detail": f"expected {expected_value!r}, got {actual!r}",
                }
            )
        else:
            checks.append({"name": f"field:{path}", "passed": True, "detail": ""})

    for path, allowed in task.expected.get("enums", {}).items():
        try:
            actual = get_path(parsed, path)
        except KeyError:
            errors.append(f"missing enum field: {path}")
            checks.append(
                {"name": f"enum:{path}", "passed": False, "detail": "missing"}
            )
            continue
        if actual not in allowed:
            errors.append(f"{path} must be one of {allowed!r}, got {actual!r}")
            checks.append(
                {
                    "name": f"enum:{path}",
                    "passed": False,
                    "detail": f"got {actual!r}",
                }
            )
        else:
            checks.append({"name": f"enum:{path}", "passed": True, "detail": ""})

    for path, spec in task.expected.get("numbers", {}).items():
        target = spec["value"]
        tolerance = abs(float(spec.get("tolerance", 0)))
        try:
            actual = get_path(parsed, path)
        except KeyError:
            errors.append(f"missing numeric field: {path}")
            checks.append(
                {"name": f"number:{path}", "passed": False, "detail": "missing"}
            )
            continue
        try:
            numeric = float(actual)
        except (TypeError, ValueError):
            errors.append(f"{path} must be numeric, got {actual!r}")
            checks.append(
                {"name": f"number:{path}", "passed": False, "detail": "not numeric"}
            )
            continue
        if abs(numeric - float(target)) > tolerance:
            errors.append(
                f"{path} must be {target} (+/-{tolerance}), got {actual!r}"
            )
            checks.append(
                {
                    "name": f"number:{path}",
                    "passed": False,
                    "detail": f"expected {target}, got {actual!r}",
                }
            )
        else:
            checks.append({"name": f"number:{path}", "passed": True, "detail": ""})

    expected_types = task.expected.get("types", {})
    for path, type_name in expected_types.items():
        try:
            actual = get_path(parsed, path)
        except KeyError:
            errors.append(f"missing typed field: {path}")
            checks.append(
                {"name": f"type:{path}", "passed": False, "detail": "missing"}
            )
            continue
        if not _matches_type(actual, type_name):
            errors.append(f"{path} must be {type_name}, got {type(actual).__name__}")
            checks.append(
                {
                    "name": f"type:{path}",
                    "passed": False,
                    "detail": f"got {type(actual).__name__}",
                }
            )
        else:
            checks.append({"name": f"type:{path}", "passed": True, "detail": ""})

    forbidden = task.expected.get("forbidden", [])
    if forbidden:
        import json

        rendered = json.dumps(parsed, ensure_ascii=False)
        for needle in forbidden:
            if needle in rendered:
                errors.append(f"forbidden content present: {needle!r}")
                checks.append(
                    {
                        "name": f"forbidden:{needle}",
                        "passed": False,
                        "detail": "present",
                    }
                )
            else:
                checks.append(
                    {"name": f"forbidden:{needle}", "passed": True, "detail": ""}
                )

    return ValidationResult(passed=not errors, errors=errors, checks=checks)


def _matches_type(value: Any, type_name: str) -> bool:
    if type_name == "str":
        return isinstance(value, str)
    if type_name == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if type_name == "float":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if type_name == "bool":
        return isinstance(value, bool)
    if type_name == "list":
        return isinstance(value, list)
    if type_name == "dict":
        return isinstance(value, dict)
    return False
