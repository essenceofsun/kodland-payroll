"""Load the October CSV and ticket files. Numbers stay strings until Decimal()."""

from __future__ import annotations

import csv
import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from payroll.money import D


def _date(value: str) -> date | None:
    text = (value or "").strip()
    if not text:
        return None
    return datetime.strptime(text, "%Y-%m-%d").date()


def _decimal(value: str, label: str) -> Decimal:
    try:
        return D(value.strip())
    except (InvalidOperation, AttributeError) as exc:
        raise ValueError(f"Invalid number for {label}: {value!r}") from exc


def load_inputs(data_dir: Path) -> dict:
    employees = _read_csv(
        data_dir / "employees.csv",
        (
            "employee_id",
            "name",
            "slack_user_id",
            "contract_type",
            "country",
            "contract_currency",
            "rate",
            "payout_method",
            "start_date",
            "end_date",
        ),
    )
    activity = _read_csv(
        data_dir / "activity_oct.csv",
        (
            "import_id",
            "employee_id",
            "source",
            "period_from",
            "period_to",
            "units",
            "unit",
        ),
    )
    adjustments = _read_csv(
        data_dir / "adjustments_oct.csv",
        ("employee_id", "type", "amount", "currency", "comment"),
    )
    manual = _read_csv(
        data_dir / "manual_payroll_oct.csv",
        (
            "employee_id",
            "gross_usd",
            "withholding_usd",
            "fee_deducted_usd",
            "net_usd",
        ),
    )
    tickets = json.loads((data_dir / "tickets.json").read_text(encoding="utf-8"))
    return {
        "employees": [_employee(row) for row in employees],
        "activity": [_activity(row) for row in activity],
        "adjustments": [_adjustment(row) for row in adjustments],
        "manual": [_manual(row) for row in manual],
        "tickets": tickets,
    }


def _read_csv(path: Path, fields: tuple[str, ...]) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path.name} has no header")
        missing = [field for field in fields if field not in reader.fieldnames]
        if missing:
            raise ValueError(f"{path.name} is missing columns: {', '.join(missing)}")
        return list(reader)


def _employee(row: dict) -> dict:
    return {
        "employee_id": row["employee_id"].strip(),
        "name": row["name"].strip(),
        "slack_user_id": row["slack_user_id"].strip(),
        "contract_type": row["contract_type"].strip(),
        "country": row["country"].strip(),
        "contract_currency": row["contract_currency"].strip(),
        "rate": _decimal(row["rate"], f"{row['employee_id']} rate"),
        "payout_method": row["payout_method"].strip(),
        "start_date": _date(row["start_date"]),
        "end_date": _date(row["end_date"]),
    }


def _activity(row: dict) -> dict:
    return {
        "import_id": row["import_id"].strip(),
        "employee_id": row["employee_id"].strip(),
        "source": row["source"].strip(),
        "period_from": _date(row["period_from"]),
        "period_to": _date(row["period_to"]),
        "units": _decimal(row["units"], row["import_id"]),
        "unit": row["unit"].strip(),
    }


def _adjustment(row: dict) -> dict:
    return {
        "employee_id": row["employee_id"].strip(),
        "type": row["type"].strip(),
        "amount": _decimal(row["amount"], f"{row['employee_id']} adjustment"),
        "currency": row["currency"].strip(),
        "comment": row["comment"].strip(),
    }


def _manual(row: dict) -> dict:
    return {
        "employee_id": row["employee_id"].strip(),
        "gross_usd": _decimal(row["gross_usd"], f"{row['employee_id']} manual gross"),
        "withholding_usd": _decimal(row["withholding_usd"], f"{row['employee_id']} manual withholding"),
        "fee_deducted_usd": _decimal(row["fee_deducted_usd"], f"{row['employee_id']} manual fee"),
        "net_usd": _decimal(row["net_usd"], f"{row['employee_id']} manual net"),
    }
