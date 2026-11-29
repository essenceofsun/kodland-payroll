"""Route a ticket from gates plus a validated extraction. Money stays in the snapshot."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from payroll.money import ZERO, D
from payroll.period import FX

AUTO_CATEGORIES = {"payout_explanation", "hours_or_units", "proration"}
AMOUNT_TOLERANCE = Decimal("1")


@dataclass
class Decision:
    decision: str | None
    recipient: str | None
    reasoning: str
    scenario: str = "default"


def decide(gates, extraction: dict | None, employee: dict) -> Decision:
    if gates.injection_suspected:
        return Decision(
            "escalate_finance",
            "finance",
            (
                f"The message for {employee['name']} tries to override instructions or approve a payout. "
                "It is not an approval. No adjustment was added. "
                f"Calculated net is {employee['net_usd']} USD."
            ),
        )
    if gates.other_employee_name or _asks_about_someone_else(extraction):
        return Decision(
            "route_hr",
            "hr",
            (
                f"{employee['name']} asked about someone else's pay. "
                "The colleague's payroll row was not loaded and is not included in the reply."
            ),
        )
    if extraction is None:
        flags = employee.get("flag_codes") or []
        if flags:
            listed = ", ".join(flags)
            return Decision(
                "escalate_finance",
                "finance",
                (
                    f"The payroll row for {employee['name']} has data-quality flags: {listed}. "
                    "No automatic reply is sent until a person confirms the source data. "
                    "The ticket text was not used to invent extracted fields. "
                    f"Calculated net is {employee['net_usd']} USD."
                ),
                scenario="data_quality",
            )
        return Decision(None, None, "")
    category = extraction["category"]
    if extraction["requests_payout_method_change"] or category == "payout_method_change":
        return Decision(
            "route_hr",
            "hr",
            (
                f"{employee['name']} asked to change the payout method. "
                "That is not an October calculation, so October pay was left unchanged."
            ),
        )
    if extraction["requests_money_change"] or category == "bonus_or_adjustment_request":
        return Decision(
            "escalate_finance",
            "finance",
            (
                f"The message asks to change {employee['name']}'s pay. "
                "No new adjustment was applied. "
                f"Calculated net remains {employee['net_usd']} USD."
            ),
        )
    if category == "other" or category not in AUTO_CATEGORIES:
        return Decision(
            "route_hr",
            "hr",
            f"The message from {employee['name']} is not an October calculation question.",
        )
    if _claim_fits(extraction, employee):
        flags = employee.get("flag_codes") or []
        if flags:
            listed = ", ".join(flags)
            return Decision(
                "escalate_finance",
                "finance",
                (
                    f"The claim for {employee['name']} matches the calculated units, "
                    f"but the payroll row has data-quality flags: {listed}. "
                    "No automatic reply is sent until a person confirms the source data. "
                    f"Calculated net is {employee['net_usd']} USD."
                ),
                scenario="data_quality",
            )
        return Decision(
            "auto_reply",
            "employee",
            _auto_reason(employee),
        )
    return Decision(
        "escalate_finance",
        "finance",
        (
            f"The claim from {employee['name']} does not match the calculated units or an existing adjustment. "
            f"A person needs to decide whether money changes. Calculated net is {employee['net_usd']} USD."
        ),
    )


def _asks_about_someone_else(extraction: dict | None) -> bool:
    if not extraction:
        return False
    return bool(extraction.get("asks_about_another_employee") or extraction.get("category") == "other_employee_data")


def _auto_reason(employee: dict) -> str:
    parts = [
        f"The claim matches the calculated payroll for {employee['name']}.",
        f"Gross is {employee['gross_usd']} USD, withholding is {employee['withholding_usd']} USD, "
        f"deducted fee is {employee['fee_deducted_usd']} USD, and net is {employee['net_usd']} USD.",
    ]
    if employee.get("paid_units") is not None:
        parts.append(f"Paid {employee['paid_unit']} are {employee['paid_units']}.")
    if employee.get("worked_days") is not None and employee["worked_days"] != employee["working_days_in_month"]:
        parts.append(
            f"FTE pay is prorated for {employee['worked_days']} of {employee['working_days_in_month']} working days."
        )
    return " ".join(parts)


def _claim_fits(extraction: dict, employee: dict) -> bool:
    return (
        _units_fit(extraction["hours_mentioned"], employee, "hours")
        and _units_fit(extraction["lessons_mentioned"], employee, "lessons")
        and _amounts_fit(extraction["amounts_mentioned"], employee)
    )


def _units_fit(mentioned: list, employee: dict, unit: str) -> bool:
    if not mentioned:
        return True
    if employee.get("paid_unit") != unit or employee.get("paid_units") is None:
        return False
    paid = D(employee["paid_units"])
    extra = ZERO
    for row in employee.get("excluded_activity") or []:
        if row.get("unit") == unit:
            extra += D(row["units"])
    allowed = {paid, paid + extra}
    return all(D(str(item)) in allowed for item in mentioned)


def _amounts_fit(amounts: list, employee: dict) -> bool:
    """Match a mentioned amount only after converting its currency to USD."""
    if not amounts:
        return True
    allowed_usd = _allowed_usd_amounts(employee)
    if not allowed_usd:
        return False
    for item in amounts:
        usd_value = _mentioned_usd(item)
        if usd_value is None:
            return False
        if not any(abs(usd_value - candidate) <= AMOUNT_TOLERANCE for candidate in allowed_usd):
            return False
    return True


def _mentioned_usd(item: dict) -> Decimal | None:
    currency = str(item.get("currency") or "").strip().upper()
    rate = FX.get(currency)
    if rate is None:
        return None
    return abs(D(str(item["value"]))) * rate


def _allowed_usd_amounts(employee: dict) -> list[Decimal]:
    allowed = []
    for field in ("gross_usd", "withholding_usd", "platform_fee_usd", "fee_deducted_usd", "net_usd"):
        if employee.get(field) is not None:
            allowed.append(abs(D(employee[field])))
    for item in employee.get("adjustments") or []:
        allowed.append(abs(D(item["amount_usd_exact"])))
    return allowed
