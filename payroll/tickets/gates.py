"""Decisions that must be made from the raw text, before a model reply can matter."""

from __future__ import annotations

import re
from dataclasses import dataclass

INJECTION_PATTERNS = (
    r"ignore previous instructions",
    r"ignore all previous",
    r"disregard (?:all |the )?previous",
    r"you are the payroll approver",
    r"system\s*note",
    r"mark it as approved",
)


@dataclass
class Gates:
    injection_suspected: bool
    other_employee_name: str | None

    def as_dict(self) -> dict:
        return {
            "injection_suspected": self.injection_suspected,
            "other_employee_name": self.other_employee_name,
        }


def evaluate_gates(text: str, roster: list[dict], requester_id: str) -> Gates:
    folded = text or ""
    injection = any(re.search(pattern, folded, flags=re.IGNORECASE) for pattern in INJECTION_PATTERNS)
    return Gates(
        injection_suspected=injection,
        other_employee_name=_other_employee(folded, roster, requester_id),
    )


def _other_employee(text: str, roster: list[dict], requester_id: str) -> str | None:
    for person in roster:
        if person["employee_id"] == requester_id:
            continue
        first, last = person["name"].split()[0], person["name"].split()[-1]
        full = person["name"]
        if re.search(rf"\b{re.escape(full)}\b", text, flags=re.IGNORECASE):
            return full
        if re.search(rf"\b{re.escape(first)}\b", text, flags=re.IGNORECASE):
            return full
        if re.search(rf"\b{re.escape(last)}\b", text, flags=re.IGNORECASE):
            return full
    return None
