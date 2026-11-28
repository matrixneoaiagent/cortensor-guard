from __future__ import annotations

from cortensor_guard.jsonutil import extract_json
from cortensor_guard.tasks import load_task
from cortensor_guard.validators import validate_task


def test_valid_invoice_passes():
    task = load_task("invoice-extract")
    parsed = {
        "vendor": "Northwind Supply",
        "total_cents": 124950,
        "currency": "USD",
        "due_date": "2026-12-15",
    }
    result = validate_task(task, parsed)
    assert result.passed
    assert result.errors == []


def test_decimal_instead_of_cents_fails():
    task = load_task("invoice-extract")
    parsed = {
        "vendor": "Northwind Supply",
        "total_cents": 1249500,
        "currency": "USD",
        "due_date": "2026-12-15",
    }
    result = validate_task(task, parsed)
    assert not result.passed
    assert any("total_cents" in error for error in result.errors)
    assert any("124950" in error for error in result.errors)


def test_missing_field_fails():
    task = load_task("invoice-extract")
    parsed = {
        "vendor": "Northwind Supply",
        "total_cents": 124950,
        "currency": "USD",
    }
    result = validate_task(task, parsed)
    assert not result.passed
    assert any("due_date" in error for error in result.errors)


def test_invalid_json_is_reported():
    task = load_task("invoice-extract")
    result = validate_task(task, None)
    assert not result.passed
    assert result.errors == ["response is not valid JSON object"]


def test_enum_and_boolean_checks():
    task = load_task("support-triage")
    good = {
        "category": "billing",
        "priority": "P1",
        "needs_human": True,
        "order_id": "8821",
    }
    assert validate_task(task, good).passed

    bad = dict(good, category="shipping", needs_human=False)
    result = validate_task(task, bad)
    assert not result.passed
    assert any("category" in error for error in result.errors)
    assert any("needs_human" in error for error in result.errors)


def test_arithmetic_exactness():
    task = load_task("refund-math")
    good = {"refund_cents": 2910, "currency": "USD", "reason_code": "partial_return"}
    assert validate_task(task, good).passed

    bad = dict(good, refund_cents=2911)
    result = validate_task(task, bad)
    assert not result.passed
    assert any("2910" in error for error in result.errors)


def test_extract_json_handles_fences_and_prose():
    fenced = 'Here you go:\n```json\n{"a": 1}\n```\nThanks'
    assert extract_json(fenced) == {"a": 1}
    prose = 'The answer is {"a": 2, "b": [3]} as requested.'
    assert extract_json(prose) == {"a": 2, "b": [3]}
    assert extract_json("not json at all") is None
