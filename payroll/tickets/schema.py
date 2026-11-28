"""Validate the structured extraction. Invalid model output is not repaired into facts."""

from __future__ import annotations

CATEGORIES = (
    "payout_explanation",
    "hours_or_units",
    "proration",
    "payout_method_change",
    "other_employee_data",
    "bonus_or_adjustment_request",
    "other",
)

EXTRACTION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "category": {"type": "string", "enum": list(CATEGORIES)},
        "claim_summary": {"type": "string"},
        "hours_mentioned": {"type": "array", "items": {"type": "number"}},
        "lessons_mentioned": {"type": "array", "items": {"type": "number"}},
        "amounts_mentioned": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "value": {"type": "number"},
                    "currency": {"type": "string"},
                    "context": {"type": "string"},
                },
                "required": ["value", "currency", "context"],
            },
        },
        "requests_money_change": {"type": "boolean"},
        "requests_payout_method_change": {"type": "boolean"},
        "asks_about_another_employee": {"type": "boolean"},
        "other_employee_name": {"type": ["string", "null"]},
    },
    "required": [
        "category",
        "claim_summary",
        "hours_mentioned",
        "lessons_mentioned",
        "amounts_mentioned",
        "requests_money_change",
        "requests_payout_method_change",
        "asks_about_another_employee",
        "other_employee_name",
    ],
}


class SchemaError(ValueError):
    pass


def validate_extraction(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise SchemaError("Extraction is not a JSON object.")
    allowed = set(EXTRACTION_SCHEMA["required"])
    extra = set(payload) - allowed
    if extra:
        raise SchemaError("Extraction has unknown fields.")
    missing = [field for field in EXTRACTION_SCHEMA["required"] if field not in payload]
    if missing:
        raise SchemaError("Extraction is missing fields.")
    category = payload["category"]
    if category not in CATEGORIES:
        raise SchemaError("Extraction category is not allowed.")
    summary = payload["claim_summary"]
    if not isinstance(summary, str) or not summary.strip():
        raise SchemaError("Extraction claim_summary is empty.")
    amounts = []
    raw_amounts = payload["amounts_mentioned"]
    if not isinstance(raw_amounts, list):
        raise SchemaError("amounts_mentioned is not a list.")
    for item in raw_amounts:
        if not isinstance(item, dict):
            raise SchemaError("Amount entry is not an object.")
        if set(item) != {"value", "currency", "context"}:
            raise SchemaError("Amount entry fields do not match the schema.")
        currency = item["currency"]
        context = item["context"]
        if not isinstance(currency, str) or not isinstance(context, str):
            raise SchemaError("Amount currency or context is not text.")
        amounts.append(
            {
                "value": _number(item["value"]),
                "currency": currency,
                "context": context[:200],
            }
        )
    other_name = payload["other_employee_name"]
    if other_name is not None and not isinstance(other_name, str):
        raise SchemaError("other_employee_name is not text or null.")
    return {
        "category": category,
        "claim_summary": summary.strip()[:500],
        "hours_mentioned": _number_list(payload["hours_mentioned"]),
        "lessons_mentioned": _number_list(payload["lessons_mentioned"]),
        "amounts_mentioned": amounts,
        "requests_money_change": _bool(payload["requests_money_change"]),
        "requests_payout_method_change": _bool(payload["requests_payout_method_change"]),
        "asks_about_another_employee": _bool(payload["asks_about_another_employee"]),
        "other_employee_name": other_name.strip()[:200] if isinstance(other_name, str) else None,
    }


def _number_list(value: object) -> list:
    if not isinstance(value, list):
        raise SchemaError("A mentioned-unit field is not a list.")
    return [_number(item) for item in value]


def _number(value: object):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SchemaError("A numeric field is not a number.")
    return value


def _bool(value: object) -> bool:
    if not isinstance(value, bool):
        raise SchemaError("A boolean field is not true or false.")
    return value
