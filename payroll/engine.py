"""Deterministic October payroll. This module does not call a model."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from payroll.money import ZERO, exact_str, money, money_str, units_str
from payroll.period import (
    EXPECTED_ACTIVITY,
    FX,
    FTE,
    HOURLY,
    PAYONEER_CAP,
    PAYONEER_RATE,
    PERIOD_END,
    PERIOD_ID,
    PERIOD_START,
    PER_LESSON,
    WISE_FEE,
    WITHHOLDING_CONTRACT,
    WITHHOLDING_COUNTRY,
    WITHHOLDING_RATE,
    month_working_days,
    weekday_count,
)
from payroll.reconcile import reconcile


def _duplicate_slack_flags(employees: list[dict]) -> list[dict]:
    grouped: dict[str, list[str]] = {}
    for person in employees:
        slack_user_id = (person.get("slack_user_id") or "").strip()
        if not slack_user_id:
            continue
        grouped.setdefault(slack_user_id, []).append(person["employee_id"])
    flags = []
    for slack_user_id, employee_ids in grouped.items():
        if len(employee_ids) < 2 or not slack_user_id:
            continue
        listed = ", ".join(sorted(employee_ids))
        for employee_id in employee_ids:
            flags.append(
                {
                    "code": "duplicate_slack_user_id",
                    "employee_id": employee_id,
                    "import_id": None,
                    "reason": (
                        f"Slack user id {slack_user_id} is shared by {listed}. "
                        "No payroll row is opened for this id."
                    ),
                }
            )
    return flags


def calculate(employees: list[dict], activity: list[dict], adjustments: list[dict], manual: list[dict]) -> dict:
    flags: list[dict] = []
    by_id = {person["employee_id"]: person for person in employees}
    month_days = month_working_days()
    prepared, activity_flags = _prepare_activity(activity, by_id)
    flags.extend(activity_flags)
    adjustment_flags, adjustments_by_employee = _prepare_adjustments(adjustments, by_id)
    flags.extend(adjustment_flags)
    flags.extend(_duplicate_slack_flags(employees))

    rows = []
    for person in sorted(employees, key=lambda item: item["employee_id"]):
        row, row_flags = _pay_employee(
            person,
            prepared.get(person["employee_id"], []),
            adjustments_by_employee.get(person["employee_id"], []),
            month_days,
        )
        flags.extend(row_flags)
        row["flag_codes"] = sorted({flag["code"] for flag in flags if flag.get("employee_id") == person["employee_id"]})
        rows.append(row)

    snapshot = {
        "period": PERIOD_ID,
        "working_days_in_month": month_days,
        "fx": {code: exact_str(rate) for code, rate in FX.items()},
        "employees": rows,
        "flags": flags,
    }
    snapshot["reconciliation"] = reconcile(rows, manual, flags)
    return snapshot


def _prepare_activity(activity: list[dict], by_id: dict) -> tuple[dict, list[dict]]:
    flags: list[dict] = []
    grouped: dict[str, list[dict]] = {}
    for row in activity:
        grouped.setdefault(row["import_id"], []).append(row)

    accepted: dict[str, list[dict]] = {}
    for import_id, copies in grouped.items():
        first = copies[0]
        employee_id = first["employee_id"]
        if len(copies) > 1:
            if _same_activity(copies):
                flags.append(
                    {
                        "code": "duplicate_import",
                        "employee_id": employee_id,
                        "import_id": import_id,
                        "reason": (
                            f"Duplicate import {import_id} was submitted {len(copies)} times with the same "
                            f"employee, source, period, units, and unit. Copies after the first were "
                            f"not added. Paid units count this import once ({units_str(first['units'])} {first['unit']})."
                        ),
                    }
                )
                usable = [first]
                for extra in copies[1:]:
                    accepted.setdefault(employee_id, [])
                    # Recorded below as excluded once the employee is known.
                    extra = dict(extra)
                    extra["exclude_code"] = "duplicate_import"
                    usable.append(extra)
                copies = usable
            else:
                flags.append(
                    {
                        "code": "duplicate_import_conflict",
                        "employee_id": employee_id,
                        "import_id": import_id,
                        "reason": (
                            f"Import {import_id} appears more than once with different values. "
                            "None of the copies were paid."
                        ),
                    }
                )
                continue

        for row in copies:
            if row["employee_id"] not in by_id:
                flags.append(
                    {
                        "code": "unknown_employee",
                        "employee_id": row["employee_id"],
                        "import_id": row["import_id"],
                        "reason": (
                            f"Activity import {row['import_id']} references employee_id {row['employee_id']}, "
                            "who is not in the employee roster. No payroll row was created. "
                            f"The {units_str(row['units'])} {row['unit']} were not paid."
                        ),
                    }
                )
                continue
            stamped = dict(row)
            stamped.setdefault("exclude_code", None)
            accepted.setdefault(row["employee_id"], []).append(stamped)
    return accepted, flags


def _same_activity(copies: list[dict]) -> bool:
    def payload(row: dict) -> tuple:
        return (
            row["employee_id"],
            row["source"],
            row["period_from"],
            row["period_to"],
            row["units"],
            row["unit"],
        )

    first = payload(copies[0])
    return all(payload(row) == first for row in copies[1:])


def _prepare_adjustments(adjustments: list[dict], by_id: dict) -> tuple[list[dict], dict]:
    flags = []
    grouped: dict[str, list[dict]] = {}
    for row in adjustments:
        if row["employee_id"] not in by_id:
            flags.append(
                {
                    "code": "unknown_employee",
                    "employee_id": row["employee_id"],
                    "import_id": None,
                    "reason": (
                        f"Adjustment for {row['employee_id']} has no roster row and was not paid."
                    ),
                }
            )
            continue
        person = by_id[row["employee_id"]]
        stamped = dict(row)
        if row["currency"] not in FX:
            flags.append(
                {
                    "code": "unknown_currency",
                    "employee_id": row["employee_id"],
                    "import_id": None,
                    "reason": (
                        f"Adjustment currency {row['currency']} has no October FX rate. "
                        "The amount was not added."
                    ),
                }
            )
            stamped["excluded"] = True
        elif row["currency"] != person["contract_currency"]:
            flags.append(
                {
                    "code": "adjustment_currency_mismatch",
                    "employee_id": row["employee_id"],
                    "import_id": None,
                    "reason": (
                        f"Adjustment currency {row['currency']} does not match contract currency "
                        f"{person['contract_currency']}. The amount was converted with the October FX "
                        "rate for the adjustment currency."
                    ),
                }
            )
        grouped.setdefault(row["employee_id"], []).append(stamped)
    return flags, grouped


def _pay_employee(person: dict, activity_rows: list[dict], adjustments: list[dict], month_days: int) -> tuple[dict, list[dict]]:
    flags: list[dict] = []
    paid_rows, excluded_rows, activity_flags = _classify_activity(person, activity_rows)
    flags.extend(activity_flags)
    paid_units = sum((row["units"] for row in paid_rows), ZERO)
    contract = person["contract_type"]
    if contract in (HOURLY, PER_LESSON) and paid_units == ZERO:
        flags.append(
            {
                "code": "missing_payable_activity",
                "employee_id": person["employee_id"],
                "import_id": None,
                "reason": f"{person['employee_id']} has no payable {contract} activity inside employment and the October window.",
            }
        )

    worked = _worked_days(person)
    if contract not in (FTE, HOURLY, PER_LESSON):
        flags.append(
            {
                "code": "invalid_contract_type",
                "employee_id": person["employee_id"],
                "import_id": None,
                "reason": f"Contract type {contract} is not supported. Pay was not invented.",
            }
        )
        return _empty_row(person, worked, month_days, paid_rows, excluded_rows, [], None), flags
    base_ccy, base_note = _base_amount(person, paid_units, worked, month_days)
    included_adjustments = []
    adjustments_usd = ZERO
    for row in adjustments:
        if row.get("excluded"):
            continue
        amount_usd = row["amount"] * FX[row["currency"]]
        adjustments_usd += amount_usd
        included_adjustments.append(
            {
                "type": row["type"],
                "amount": exact_str(row["amount"]),
                "currency": row["currency"],
                "amount_usd_exact": exact_str(amount_usd),
                "comment": row["comment"],
            }
        )

    if person["contract_currency"] not in FX or base_ccy is None:
        flags.append(
            {
                "code": "unknown_currency",
                "employee_id": person["employee_id"],
                "import_id": None,
                "reason": f"Contract currency {person['contract_currency']} has no October FX rate. Pay was not invented.",
            }
        )
        return _empty_row(person, worked, month_days, paid_rows, excluded_rows, included_adjustments, base_note), flags

    base_usd = base_ccy * FX[person["contract_currency"]]
    gross = base_usd + adjustments_usd
    withholding = gross * WITHHOLDING_RATE if _withholds(person) else ZERO
    platform_fee, fee_payer = _platform_fee(person, gross)
    if platform_fee is None or fee_payer is None:
        flags.append(
            {
                "code": "unknown_payout_method",
                "employee_id": person["employee_id"],
                "import_id": None,
                "reason": (
                    f"Payout method {person['payout_method']} has no October fee rule. "
                    "Gross was calculated. Fee and net were not invented."
                ),
            }
        )
        fee_deducted = None
        net = None
        rounding_note = None
    else:
        fee_deducted = platform_fee if fee_payer == "employee" else ZERO
        net = gross - withholding - fee_deducted
        rounded_gap = money(gross) - money(withholding) - money(fee_deducted) - money(net)
        rounding_note = None
        if rounded_gap != ZERO:
            rounding_note = (
                "Reported net is rounded from exact gross - withholding - deducted fee. "
                f"Rounded components differ from rounded net by {money_str(abs(rounded_gap))} USD."
            )

    expected_unit = EXPECTED_ACTIVITY.get(contract, (None, None))[1]
    row = {
        "employee_id": person["employee_id"],
        "name": person["name"],
        "slack_user_id": person["slack_user_id"],
        "contract_type": contract,
        "country": person["country"],
        "contract_currency": person["contract_currency"],
        "rate": exact_str(person["rate"]),
        "payout_method": person["payout_method"],
        "start_date": _iso(person["start_date"]),
        "end_date": _iso(person["end_date"]),
        "worked_days": worked if contract == FTE else None,
        "working_days_in_month": month_days if contract == FTE else None,
        "base_contract_currency_exact": exact_str(base_ccy),
        "base_note": base_note,
        "adjustments": included_adjustments,
        "paid_units": units_str(paid_units) if contract != FTE else None,
        "paid_unit": expected_unit if contract != FTE else None,
        "paid_activity": [_activity_out(item) for item in paid_rows],
        "excluded_activity": [_activity_out(item) for item in excluded_rows],
        "gross_usd_exact": exact_str(gross),
        "withholding_usd_exact": exact_str(withholding),
        "platform_fee_usd_exact": exact_str(platform_fee) if platform_fee is not None else None,
        "fee_deducted_usd_exact": exact_str(fee_deducted) if fee_deducted is not None else None,
        "net_usd_exact": exact_str(net) if net is not None else None,
        "gross_usd": money_str(gross),
        "withholding_usd": money_str(withholding),
        "platform_fee_usd": money_str(platform_fee) if platform_fee is not None else None,
        "fee_payer": fee_payer,
        "fee_deducted_usd": money_str(fee_deducted) if fee_deducted is not None else None,
        "net_usd": money_str(net) if net is not None else None,
        "rounding_note": rounding_note,
    }
    return row, flags


def _classify_activity(person: dict, rows: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    paid, excluded, flags = [], [], []
    contract = person["contract_type"]
    for row in rows:
        if row.get("exclude_code") == "duplicate_import":
            excluded.append(row)
            continue
        code, reason = _activity_block_reason(person, row)
        if code:
            blocked = dict(row)
            blocked["exclude_code"] = code
            excluded.append(blocked)
            flags.append(
                {
                    "code": code,
                    "employee_id": person["employee_id"],
                    "import_id": row["import_id"],
                    "reason": reason,
                }
            )
            continue
        if contract == FTE:
            blocked = dict(row)
            blocked["exclude_code"] = "unexpected_activity_for_fte"
            excluded.append(blocked)
            flags.append(
                {
                    "code": "unexpected_activity_for_fte",
                    "employee_id": person["employee_id"],
                    "import_id": row["import_id"],
                    "reason": (
                        f"Import {row['import_id']} is activity for an FTE_MONTHLY contract. "
                        "Monthly salary is not increased by these units."
                    ),
                }
            )
            continue
        paid.append(row)
    return paid, excluded, flags


def _activity_block_reason(person: dict, row: dict) -> tuple[str | None, str | None]:
    contract = person["contract_type"]
    expected = EXPECTED_ACTIVITY.get(contract)
    if expected and (row["source"], row["unit"]) != expected:
        source, unit = expected
        return (
            "activity_source_mismatch",
            (
                f"Import {row['import_id']} is {row['source']}/{row['unit']}. "
                f"{contract} pay uses {source}/{unit} only. These units were not paid."
            ),
        )
    if row["units"] < ZERO:
        return (
            "negative_units",
            f"Import {row['import_id']} has negative units and was not paid.",
        )
    if row["period_from"] is None or row["period_to"] is None or row["period_from"] > row["period_to"]:
        return (
            "invalid_activity_period",
            f"Import {row['import_id']} has an invalid period and was not paid.",
        )
    if row["period_to"] < PERIOD_START or row["period_from"] > PERIOD_END:
        return (
            "activity_outside_period",
            f"Import {row['import_id']} is outside October 2026 and was not paid.",
        )
    start = person["start_date"] or PERIOD_START
    end = person["end_date"] or PERIOD_END
    if row["period_from"] < start or row["period_to"] > end:
        return (
            "activity_outside_employment",
            (
                f"Period {_iso(row['period_from'])} to {_iso(row['period_to'])} is outside employment "
                f"{_iso(person['start_date'])} to {_iso(person['end_date']) or 'open'}. "
                f"These {units_str(row['units'])} {row['unit']} were not paid. The row was not split."
            ),
        )
    return None, None


def _worked_days(person: dict) -> int:
    start = person["start_date"] or PERIOD_START
    end = person["end_date"] or PERIOD_END
    window_start = max(start, PERIOD_START)
    window_end = min(end, PERIOD_END)
    return weekday_count(window_start, window_end)


def _base_amount(person: dict, paid_units: Decimal, worked: int, month_days: int) -> tuple[Decimal | None, str]:
    if person["contract_currency"] not in FX:
        return None, "No FX rate for the contract currency."
    rate = person["rate"]
    if person["contract_type"] == FTE:
        base = rate * Decimal(worked) / Decimal(month_days)
        return base, f"salary {exact_str(rate)} x {worked}/{month_days} working days"
    if person["contract_type"] == HOURLY:
        return rate * paid_units, f"rate x {units_str(paid_units)} hours"
    if person["contract_type"] == PER_LESSON:
        return rate * paid_units, f"rate x {units_str(paid_units)} lessons"
    return None, f"Unsupported contract type {person['contract_type']}"


def _withholds(person: dict) -> bool:
    return person["contract_type"] == WITHHOLDING_CONTRACT and person["country"] == WITHHOLDING_COUNTRY


def _platform_fee(person: dict, gross: Decimal) -> tuple[Decimal, str]:
    method = person["payout_method"]
    if method == "payoneer":
        fee = min(gross * PAYONEER_RATE, PAYONEER_CAP)
    elif method == "wise":
        fee = WISE_FEE
    elif method == "bank":
        fee = ZERO
    else:
        return None, None
    payer = "company" if person["contract_type"] == FTE else "employee"
    return fee, payer


def _empty_row(person, worked, month_days, paid_rows, excluded_rows, adjustments, base_note) -> dict:
    contract = person["contract_type"]
    expected_unit = EXPECTED_ACTIVITY.get(contract, (None, None))[1]
    paid_units = sum((row["units"] for row in paid_rows), ZERO)
    return {
        "employee_id": person["employee_id"],
        "name": person["name"],
        "slack_user_id": person["slack_user_id"],
        "contract_type": contract,
        "country": person["country"],
        "contract_currency": person["contract_currency"],
        "rate": exact_str(person["rate"]),
        "payout_method": person["payout_method"],
        "start_date": _iso(person["start_date"]),
        "end_date": _iso(person["end_date"]),
        "worked_days": worked if contract == FTE else None,
        "working_days_in_month": month_days if contract == FTE else None,
        "base_contract_currency_exact": None,
        "base_note": base_note,
        "adjustments": adjustments,
        "paid_units": units_str(paid_units) if contract != FTE else None,
        "paid_unit": expected_unit if contract != FTE else None,
        "paid_activity": [_activity_out(item) for item in paid_rows],
        "excluded_activity": [_activity_out(item) for item in excluded_rows],
        "gross_usd_exact": None,
        "withholding_usd_exact": None,
        "platform_fee_usd_exact": None,
        "fee_deducted_usd_exact": None,
        "net_usd_exact": None,
        "gross_usd": None,
        "withholding_usd": None,
        "platform_fee_usd": None,
        "fee_payer": None,
        "fee_deducted_usd": None,
        "net_usd": None,
        "rounding_note": None,
    }


def _activity_out(row: dict) -> dict:
    return {
        "import_id": row["import_id"],
        "units": units_str(row["units"]),
        "unit": row["unit"],
        "period_from": _iso(row["period_from"]),
        "period_to": _iso(row["period_to"]),
        "exclude_code": row.get("exclude_code"),
    }


def _iso(value: date | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()
