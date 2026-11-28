"""Write the stage A snapshot and the stage B ticket files."""

from __future__ import annotations

import csv
import json
from pathlib import Path

CSV_FIELDS = (
    "employee_id",
    "name",
    "slack_user_id",
    "contract_type",
    "country",
    "contract_currency",
    "payout_method",
    "worked_days",
    "paid_units",
    "paid_unit",
    "gross_usd",
    "withholding_usd",
    "platform_fee_usd",
    "fee_payer",
    "fee_deducted_usd",
    "net_usd",
    "flag_codes",
)


def write_stage_a(snapshot: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_json(out_dir / "payroll_snapshot.json", snapshot)
    _write_json(out_dir / "flags.json", snapshot["flags"])
    _write_json(out_dir / "reconciliation.json", snapshot["reconciliation"])
    with (out_dir / "payroll_oct.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for employee in snapshot["employees"]:
            row = {field: employee.get(field) for field in CSV_FIELDS if field != "flag_codes"}
            row["flag_codes"] = "|".join(employee.get("flag_codes") or [])
            writer.writerow({key: "" if value is None else value for key, value in row.items()})


def write_stage_b(results: list[dict], out_dir: Path) -> None:
    ticket_dir = out_dir / "tickets"
    ticket_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "decision_log.jsonl"
    with log_path.open("w", encoding="utf-8") as log:
        for result in results:
            _write_json(ticket_dir / f"{result['ticket_id']}.json", result)
            log.write(json.dumps(_log_line(result), ensure_ascii=False) + "\n")


def _log_line(result: dict) -> dict:
    return {
        "ticket_id": result["ticket_id"],
        "employee_id": result.get("employee_id"),
        "decision": result.get("decision"),
        "draft_recipient": result.get("draft_recipient"),
        "extraction_status": result.get("extraction_status"),
        "draft_source": result.get("draft_source"),
        "model": result.get("model"),
        "max_output_tokens": result.get("max_output_tokens"),
    }


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
