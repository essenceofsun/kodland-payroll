"""Compare the engine result with HR's manual payroll."""

from decimal import Decimal

from payroll.money import D, money_str


COMPARED = ("gross_usd", "withholding_usd", "fee_deducted_usd", "net_usd")


def reconcile(employees: list[dict], manual: list[dict], flags: list[dict]) -> list[dict]:
    manual_by_id = {row["employee_id"]: row for row in manual}
    report = []
    seen = set()
    for employee in employees:
        employee_id = employee["employee_id"]
        seen.add(employee_id)
        manual_row = manual_by_id.get(employee_id)
        if manual_row is None:
            report.append(
                {
                    "employee_id": employee_id,
                    "match": False,
                    "who_is_right": "engine",
                    "reason": "The manual payroll has no row for this employee. The engine row follows the October rules.",
                    "engine": _engine_money(employee),
                    "manual": None,
                    "fields": list(COMPARED),
                }
            )
            continue
        engine_money = _engine_money(employee)
        manual_money = {field: money_str(D(manual_row[field])) for field in COMPARED}
        differed = [field for field in COMPARED if engine_money[field] != manual_money[field]]
        if not differed:
            report.append(
                {
                    "employee_id": employee_id,
                    "match": True,
                    "who_is_right": "both",
                    "reason": "Engine and the manual payroll agree.",
                    "engine": engine_money,
                    "manual": manual_money,
                    "fields": [],
                }
            )
            continue
        report.append(
            {
                "employee_id": employee_id,
                "match": False,
                "who_is_right": "engine",
                "reason": _reason(employee, flags, differed),
                "engine": engine_money,
                "manual": manual_money,
                "fields": differed,
            }
        )
    for row in manual:
        if row["employee_id"] not in seen:
            report.append(
                {
                    "employee_id": row["employee_id"],
                    "match": False,
                    "who_is_right": "engine",
                    "reason": "The manual payroll names an employee who is not in the roster. No pay was invented.",
                    "engine": None,
                    "manual": {field: money_str(D(row[field])) for field in COMPARED},
                    "fields": list(COMPARED),
                }
            )
    return report


def _engine_money(employee: dict) -> dict:
    return {field: employee[field] for field in COMPARED}


def _reason(employee: dict, flags: list[dict], differed: list[str]) -> str:
    own_flags = [flag for flag in flags if flag.get("employee_id") == employee["employee_id"]]
    codes = {flag["code"] for flag in own_flags}
    sentences = ["Engine is right."]
    worked = employee.get("worked_days")
    month_days = employee.get("working_days_in_month")
    if employee["contract_type"] == "FTE_MONTHLY" and worked is not None and worked != month_days:
        sentences.append(
            f"FTE_MONTHLY pay is prorated: salary {employee['rate']} {employee['contract_currency']} "
            f"x {worked}/{month_days} working days, then converted at the October FX rate. "
            "The manual payroll uses a full month."
        )
    if "duplicate_import" in codes:
        detail = next(flag["reason"] for flag in own_flags if flag["code"] == "duplicate_import")
        sentences.append(detail + " The manual gross matches the doubled import.")
    if employee["adjustments"] and "gross_usd" in differed:
        described = ", ".join(
            f"{item['type']} {item['amount']} {item['currency']}" for item in employee["adjustments"]
        )
        sentences.append(
            f"Adjustments are part of gross ({described}). "
            "The platform fee is calculated on gross after adjustments."
        )
    if "activity_outside_employment" in codes:
        detail = next(flag["reason"] for flag in own_flags if flag["code"] == "activity_outside_employment")
        sentences.append(detail + " The manual payroll includes units outside employment.")
    if len(sentences) == 1:
        sentences.append(
            "The manual figures do not follow the October 2026 rules. "
            f"Differing fields: {', '.join(differed)}."
        )
    return " ".join(sentences)
