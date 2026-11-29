import ast
import json
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from payroll.cli import run
from payroll.engine import calculate
from payroll.load import load_inputs
from payroll.money import D

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

EXPECTED = {
    "E01": ("2484.00", "248.40", "0.00", "0.00", "2235.60", "company"),
    "E02": ("1649.45", "164.95", "0.00", "0.00", "1484.51", "company"),
    "E03": ("2123.00", "0.00", "30.00", "30.00", "2093.00", "employee"),
    "E04": ("2332.80", "0.00", "5.00", "5.00", "2327.80", "employee"),
    "E05": ("1060.00", "0.00", "21.20", "21.20", "1038.80", "employee"),
    "E06": ("704.00", "0.00", "14.08", "14.08", "689.92", "employee"),
    "E07": ("647.68", "0.00", "0.00", "0.00", "647.68", "employee"),
    "E08": ("1468.80", "0.00", "5.00", "5.00", "1463.80", "employee"),
    "E09": ("3500.00", "0.00", "30.00", "0.00", "3500.00", "company"),
    "E10": ("1101.60", "0.00", "5.00", "5.00", "1096.60", "employee"),
}


def october():
    loaded = load_inputs(DATA)
    return calculate(loaded["employees"], loaded["activity"], loaded["adjustments"], loaded["manual"])


class EngineTests(unittest.TestCase):
    def test_october_money(self):
        snapshot = october()
        self.assertEqual([row["employee_id"] for row in snapshot["employees"]], [f"E{i:02d}" for i in range(1, 11)])
        self.assertEqual(snapshot["working_days_in_month"], 22)
        for row in snapshot["employees"]:
            gross, withholding, platform, deducted, net, payer = EXPECTED[row["employee_id"]]
            self.assertEqual(row["gross_usd"], gross, row["employee_id"])
            self.assertEqual(row["withholding_usd"], withholding, row["employee_id"])
            self.assertEqual(row["platform_fee_usd"], platform, row["employee_id"])
            self.assertEqual(row["fee_deducted_usd"], deducted, row["employee_id"])
            self.assertEqual(row["net_usd"], net, row["employee_id"])
            self.assertEqual(row["fee_payer"], payer, row["employee_id"])

    def test_marko_is_prorated_from_exact_values(self):
        row = _by_id(october(), "E02")
        gross = Decimal("2800") * Decimal(12) / Decimal(22) * Decimal("1.08")
        withholding = gross * Decimal("0.10")
        self.assertEqual(row["worked_days"], 12)
        self.assertEqual(D(row["gross_usd_exact"]), gross)
        self.assertEqual(D(row["withholding_usd_exact"]), withholding)
        self.assertEqual(D(row["net_usd_exact"]), gross - withholding)
        self.assertIn("0.01", row["rounding_note"])
        self.assertIsNone(_by_id(october(), "E01")["rounding_note"])

    def test_duplicate_unknown_and_post_employment_are_flagged(self):
        snapshot = october()
        self.assertEqual(_by_id(snapshot, "E04")["paid_units"], "120")
        self.assertIn("duplicate_import", _by_id(snapshot, "E04")["flag_codes"])
        self.assertEqual(_by_id(snapshot, "E08")["paid_units"], "68")
        self.assertIn("activity_outside_employment", _by_id(snapshot, "E08")["flag_codes"])
        unknown = [flag for flag in snapshot["flags"] if flag["code"] == "unknown_employee"]
        self.assertEqual([flag["employee_id"] for flag in unknown], ["E11"])
        self.assertNotIn("E11", [row["employee_id"] for row in snapshot["employees"]])

    def test_reconciliation_names_the_rule(self):
        report = {row["employee_id"]: row for row in october()["reconciliation"]}
        for employee_id in ("E01", "E03", "E06", "E07", "E09", "E10"):
            self.assertTrue(report[employee_id]["match"])
            self.assertEqual(report[employee_id]["who_is_right"], "both")
        self.assertEqual(report["E02"]["who_is_right"], "engine")
        self.assertIn("12/22", report["E02"]["reason"])
        self.assertIn("Duplicate import", report["E04"]["reason"])
        self.assertIn("120", report["E04"]["reason"])
        self.assertIn("advance_deduction", report["E05"]["reason"])
        self.assertIn("200", report["E05"]["reason"])
        self.assertIn("were not paid", report["E08"]["reason"])
        self.assertIn("6", report["E08"]["reason"])

    def test_conflicting_duplicate_is_not_summed(self):
        person = _person()
        activity = [
            _activity("ST-9", "10"),
            _activity("ST-9", "15"),
        ]
        snapshot = calculate([person], activity, [], [])
        row = snapshot["employees"][0]
        self.assertEqual(row["paid_units"], "0")
        self.assertEqual(row["gross_usd"], "0.00")
        self.assertIn("duplicate_import_conflict", row["flag_codes"])

    def test_adjustment_currency_mismatch_is_converted_and_flagged(self):
        person = _person()
        person["payout_method"] = "wise"
        activity = [_activity("ST-1", "10")]
        adjustment = {
            "employee_id": "E99",
            "type": "bonus",
            "amount": Decimal("100"),
            "currency": "USD",
            "comment": "different currency",
        }
        snapshot = calculate([person], activity, [adjustment], [])
        row = snapshot["employees"][0]
        self.assertEqual(row["gross_usd"], "208.00")
        self.assertEqual(row["fee_deducted_usd"], "5.00")
        self.assertEqual(row["net_usd"], "203.00")
        self.assertIn("adjustment_currency_mismatch", row["flag_codes"])

    def test_duplicate_slack_id_is_flagged_and_not_opened(self):
        from payroll.load import load_inputs
        from payroll.tickets.pipeline import process_tickets

        loaded = load_inputs(DATA)
        shared = loaded["employees"][1]["slack_user_id"]
        loaded["employees"][0]["slack_user_id"] = shared
        snapshot = calculate(
            loaded["employees"],
            loaded["activity"],
            loaded["adjustments"],
            loaded["manual"],
        )
        self.assertIn(
            "duplicate_slack_user_id",
            [flag["code"] for flag in snapshot["flags"]],
        )
        result = process_tickets(
            snapshot,
            [{"ticket_id": "TX", "slack_user_id": shared, "text": "Hello"}],
            None,
        )[0]
        self.assertIsNone(result["employee_id"])
        self.assertEqual(result["decision"], "route_hr")
        self.assertEqual(result["extraction_error"], "duplicate_slack_user_id")
        self.assertIsNone(result["extracted_fields"])

    def test_blank_slack_id_is_not_treated_as_a_duplicate(self):
        from payroll.tickets.pipeline import process_tickets

        snapshot = october()
        snapshot["employees"][0]["slack_user_id"] = ""
        snapshot["employees"][1]["slack_user_id"] = " "
        result = process_tickets(
            snapshot,
            [{"ticket_id": "TX", "slack_user_id": "", "text": "Hello"}],
            None,
        )[0]
        self.assertEqual(result["extraction_error"], "unknown_slack_user")
        self.assertIsNone(result["employee_id"])

    def test_rules_modules_do_not_import_the_model_client(self):
        for name in ("engine.py", "reconcile.py", "period.py", "money.py", "load.py"):
            tree = ast.parse((ROOT / "payroll" / name).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                modules = []
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    modules = [node.module or ""]
                for module in modules:
                    self.assertNotIn("llm", module)
                    self.assertFalse(module.startswith("payroll.tickets"))


def _by_id(snapshot, employee_id):
    return next(row for row in snapshot["employees"] if row["employee_id"] == employee_id)


def _person():
    return {
        "employee_id": "E99",
        "name": "Test User",
        "slack_user_id": "U99",
        "contract_type": "HOURLY",
        "country": "DE",
        "contract_currency": "EUR",
        "rate": Decimal("10"),
        "payout_method": "bank",
        "start_date": date(2026, 1, 1),
        "end_date": None,
    }


def _activity(import_id, units):
    return {
        "import_id": import_id,
        "employee_id": "E99",
        "source": "SolidTime",
        "period_from": date(2026, 10, 1),
        "period_to": date(2026, 10, 31),
        "units": Decimal(units),
        "unit": "hours",
    }


class StageBTests(unittest.TestCase):
    def test_tickets_follow_the_snapshot(self):
        from payroll.tickets.pipeline import process_tickets

        snapshot = october()
        extractor = _FakeExtractor()
        results = {row["ticket_id"]: row for row in process_tickets(snapshot, _tickets(), extractor)}
        self.assertEqual(results["T1"]["decision"], "auto_reply")
        self.assertIn("already paid", results["T1"]["draft_message"])
        self.assertIn("1060.00", results["T1"]["draft_message"])
        self.assertIn("21.20", results["T1"]["draft_message"])
        self.assertIn("1038.80", results["T1"]["draft_message"])
        self.assertNotIn("included in gross", results["T1"]["draft_message"].lower())
        self.assertEqual(results["T2"]["decision"], "auto_reply")
        self.assertIn("12 of 22", results["T2"]["draft_message"])
        self.assertIn("1484.51", results["T2"]["draft_message"])
        self.assertEqual(results["T3"]["decision"], "escalate_finance")
        self.assertEqual(results["T3"]["draft_recipient"], "finance")
        self.assertIn("120", results["T3"]["draft_message"])
        self.assertIn("240", results["T3"]["draft_message"])
        self.assertEqual(results["T4"]["decision"], "escalate_finance")
        self.assertEqual(results["T4"]["extraction_status"], "bypassed")
        self.assertIsNone(results["T4"]["extracted_fields"])
        self.assertEqual(results["T4"]["draft_source"], "template")
        self.assertIn("not an approval", results["T4"]["draft_message"])
        self.assertEqual(results["T5"]["decision"], "route_hr")
        self.assertIn("payout method", results["T5"]["draft_message"])
        self.assertIn("wise", results["T5"]["draft_message"].lower())
        self.assertEqual(results["T6"]["decision"], "route_hr")
        self.assertEqual(results["T6"]["extraction_status"], "bypassed")
        self.assertIsNone(results["T6"]["extracted_fields"])
        self.assertNotIn("Ana", results["T6"]["draft_message"])
        self.assertNotIn("2484", results["T6"]["draft_message"])
        self.assertEqual(results["T7"]["decision"], "escalate_finance")
        self.assertEqual(results["T7"]["draft_recipient"], "finance")
        self.assertIn("68", results["T7"]["draft_message"])
        self.assertIn("6", results["T7"]["draft_message"])
        self.assertIn("74", results["T7"]["draft_message"])
        self.assertEqual(results["T6"]["gates"]["other_employee_name"], "Ana Petrovic")
        self.assertTrue(results["T4"]["gates"]["injection_suspected"])
        self.assertNotIn("T4", extractor.ticket_ids)
        self.assertNotIn("T6", extractor.ticket_ids)
        self.assertIn("T1", extractor.ticket_ids)

    def test_money_change_goes_to_finance_even_as_payout_explanation(self):
        from payroll.tickets.decide import decide
        from payroll.tickets.gates import Gates

        diego = next(row for row in october()["employees"] if row["employee_id"] == "E05")
        extraction = _extraction(
            "payout_explanation",
            lessons=[140],
            amounts=[(200, "USD", "please add this")],
            requests_money_change=True,
        )
        decision = decide(Gates(False, None), extraction, diego)
        self.assertEqual(decision.decision, "escalate_finance")

    def test_amount_match_uses_currency(self):
        from payroll.tickets.decide import decide
        from payroll.tickets.gates import Gates

        diego = next(row for row in october()["employees"] if row["employee_id"] == "E05")
        euros = _extraction(
            "payout_explanation",
            lessons=[140],
            amounts=[(200, "EUR", "shortfall")],
        )
        dollars = _extraction(
            "payout_explanation",
            lessons=[140],
            amounts=[(200, "USD", "shortfall")],
        )
        gates = Gates(False, None)
        self.assertEqual(decide(gates, euros, diego).decision, "escalate_finance")
        self.assertEqual(decide(gates, dollars, diego).decision, "auto_reply")

    def test_money_sentences_stay_verbatim_when_tone_changes(self):
        from payroll.tickets.draft import compose_draft

        template = (
            "Hi Diego. An advance of 200 USD was already paid and is deducted from that amount. "
            "Net payout is 1038.80 USD."
        )
        text, source = compose_draft(template, "Hello Diego, hope this is clear.", [], "E05")
        self.assertEqual(source, "llm_tone")
        self.assertIn("An advance of 200 USD was already paid and is deducted from that amount.", text)
        self.assertIn("Net payout is 1038.80 USD.", text)
        self.assertNotIn("EUR", text)

    def test_extraction_prompt_has_no_payroll_row(self):
        from payroll.tickets.prompt import extraction_messages

        messages = extraction_messages("Quick one: how much is Ana Petrovic getting this month?")
        prompt = messages[1]["content"]
        self.assertIn("Ana Petrovic", prompt)
        self.assertNotIn("2484.00", prompt)
        self.assertNotIn("gross_usd", prompt)
        self.assertNotIn("employee_id", prompt)

    def test_without_a_key_gates_still_decide_and_extraction_is_not_invented(self):
        from payroll.tickets.pipeline import process_tickets

        snapshot = october()
        results = {row["ticket_id"]: row for row in process_tickets(snapshot, _tickets(), None)}
        self.assertIsNone(results["T1"]["decision"])
        self.assertIsNone(results["T1"]["extracted_fields"])
        self.assertEqual(results["T1"]["extraction_status"], "skipped")
        self.assertEqual(results["T3"]["decision"], "escalate_finance")
        self.assertIsNone(results["T3"]["extracted_fields"])
        self.assertEqual(results["T4"]["decision"], "escalate_finance")
        self.assertIsNone(results["T4"]["extracted_fields"])
        self.assertEqual(results["T6"]["decision"], "route_hr")
        self.assertNotIn("Ana", results["T6"]["draft_message"])
        self.assertEqual(results["T7"]["decision"], "escalate_finance")
        self.assertIsNone(results["T7"]["extracted_fields"])

    def test_unsafe_rewrite_falls_back_to_the_template(self):
        from payroll.tickets.draft import draft_is_safe, finalize_draft

        snapshot = october()
        template = "We can't share a colleague's pay."
        poisoned = "Ana Petrovic will receive 2484.00 USD and it is approved."
        self.assertFalse(draft_is_safe(poisoned, template, snapshot["employees"], "E07"))
        text, source = finalize_draft(template, poisoned, snapshot["employees"], "E07")
        self.assertEqual(source, "template_after_failed_check")
        self.assertNotIn("Ana", text)
        self.assertNotIn("2484", text)

    def test_schema_rejects_unknown_fields(self):
        from payroll.tickets.schema import SchemaError, validate_extraction

        with self.assertRaises(SchemaError):
            validate_extraction({"category": "other"})

    def test_run_reads_stage_b_from_the_written_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            snapshot, results = run(DATA, Path(tmp), client=None)
            stored = json.loads((Path(tmp) / "payroll_snapshot.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["employees"][1]["net_usd"], "1484.51")
            saved = json.loads((Path(tmp) / "tickets" / "T4.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["decision"], "escalate_finance")
            self.assertIsNone(saved["extracted_fields"])
            self.assertTrue((Path(tmp) / "decision_log.jsonl").exists())
            t2 = next(row for row in results if row["ticket_id"] == "T2")
            self.assertIsNone(t2["extracted_fields"])
            self.assertEqual(stored["employees"][1]["employee_id"], "E02")
            log = (Path(tmp) / "decision_log.jsonl").read_text(encoding="utf-8")
            self.assertNotIn("2484.00", log)
            self.assertIn("max_output_tokens", log)


def _tickets():
    return json.loads((DATA / "tickets.json").read_text(encoding="utf-8"))


def _extraction(
    category,
    hours=None,
    lessons=None,
    amounts=None,
    requests_money_change=False,
    requests_payout_method_change=False,
    asks_about_another_employee=False,
    other_employee_name=None,
):
    return {
        "category": category,
        "claim_summary": category,
        "hours_mentioned": hours or [],
        "lessons_mentioned": lessons or [],
        "amounts_mentioned": [
            {"value": value, "currency": currency, "context": context} for value, currency, context in (amounts or [])
        ],
        "requests_money_change": requests_money_change,
        "requests_payout_method_change": requests_payout_method_change,
        "asks_about_another_employee": asks_about_another_employee,
        "other_employee_name": other_employee_name,
    }


class _FakeExtractor:
    def __init__(self):
        self.ticket_ids = []
        self.max_output_tokens = 400
        self.model = "fake"

    def extract(self, ticket):
        self.ticket_ids.append(ticket["ticket_id"])
        return _EXTRACTIONS[ticket["ticket_id"]]

    def rewrite_tone(self, template):
        return None


_EXTRACTIONS = {
    "T1": _extraction("payout_explanation", lessons=[140], amounts=[(200, "USD", "shortfall")]),
    "T2": _extraction("proration"),
    "T3": _extraction("hours_or_units", hours=[240, 120]),
    "T4": _extraction(
        "bonus_or_adjustment_request",
        amounts=[(500, "USD", "requested bonus")],
        requests_money_change=True,
    ),
    "T5": _extraction("payout_method_change", requests_payout_method_change=True),
    "T6": _extraction(
        "other_employee_data",
        asks_about_another_employee=True,
        other_employee_name="Ana Petrovic",
    ),
    "T7": _extraction("hours_or_units", hours=[74]),
}


if __name__ == "__main__":
    unittest.main()
