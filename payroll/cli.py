"""One command runs calculation, then ticket routing on the written snapshot."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from payroll.engine import calculate
from payroll.llm import LlmClient
from payroll.load import load_inputs
from payroll.period import PERIOD_ID
from payroll.report import write_stage_a, write_stage_b
from payroll.tickets.pipeline import process_tickets


def run(data_dir: Path, out_dir: Path, period: str = PERIOD_ID, client="env"):
    if period != PERIOD_ID:
        raise SystemExit(f"Only {PERIOD_ID} is implemented.")
    data_dir = Path(data_dir)
    out_dir = Path(out_dir)
    loaded = load_inputs(data_dir)
    snapshot = calculate(
        loaded["employees"],
        loaded["activity"],
        loaded["adjustments"],
        loaded["manual"],
    )
    write_stage_a(snapshot, out_dir)
    frozen = json.loads((out_dir / "payroll_snapshot.json").read_text(encoding="utf-8"))
    if client == "env":
        client = LlmClient.from_env(data_dir.parent / ".env")
    results = process_tickets(frozen, loaded["tickets"], client)
    write_stage_b(results, out_dir)
    return frozen, results


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Calculate October payroll, then answer employee tickets.")
    parser.add_argument("command", choices=["run"])
    parser.add_argument("--period", default=PERIOD_ID)
    parser.add_argument("--data", default="data")
    parser.add_argument("--out", default="outputs")
    args = parser.parse_args(argv)
    snapshot, results = run(Path(args.data), Path(args.out), args.period)
    mismatches = sum(1 for row in snapshot["reconciliation"] if not row["match"])
    decided = sum(1 for row in results if row["decision"])
    print(
        f"Stage A: {len(snapshot['employees'])} employees, "
        f"{len(snapshot['flags'])} flags, {mismatches} manual mismatches"
    )
    print(f"Stage B: {len(results)} tickets, {decided} with a decision")


if __name__ == "__main__":
    main()
