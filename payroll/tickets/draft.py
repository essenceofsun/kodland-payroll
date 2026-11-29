"""Drafts are filled from the snapshot. A rewritten draft may not add numbers or names."""

from __future__ import annotations

import re
from decimal import Decimal

from payroll.money import ZERO, D, units_str

NUMBER = re.compile(r"\d+(?:\.\d+)?")


def render_draft(
    decision,
    employee: dict,
    gates,
    extraction: dict | None,
    ticket_id: str,
    ticket_text: str = "",
) -> str:
    if decision.decision == "auto_reply":
        return _auto(employee)
    if decision.decision == "escalate_finance":
        if getattr(decision, "scenario", "default") == "data_quality":
            return _finance_flags(employee, ticket_id)
        return _finance(employee, ticket_id, extraction)
    return _hr(employee, gates, extraction, ticket_id, ticket_text)


def split_tone_and_money(template: str) -> tuple[str, list[str]]:
    """Keep sentences about amounts and payout figures out of the tone rewrite."""
    tone = []
    money = []
    for sentence in _sentences(template):
        if _is_money_sentence(sentence):
            money.append(sentence)
        else:
            tone.append(sentence)
    return " ".join(tone), money


def compose_draft(
    template: str,
    rewritten_tone: str | None,
    roster: list[dict],
    requester_id: str,
) -> tuple[str, str]:
    sentences = _sentences(template)
    if not rewritten_tone:
        return template, "template"
    tone_indexes = [index for index, sentence in enumerate(sentences) if not _is_money_sentence(sentence)]
    if not tone_indexes:
        return template, "template"
    tone = " ".join(sentences[index] for index in tone_indexes)
    if not draft_is_safe(rewritten_tone, tone, roster, requester_id):
        return template, "template_after_failed_check"
    rewritten_sentences = _sentences(rewritten_tone)
    if len(rewritten_sentences) != len(tone_indexes):
        if len(tone_indexes) != 1:
            return template, "template_after_failed_check"
        rewritten_sentences = [rewritten_tone.strip()]
    updated = list(sentences)
    for index, new_sentence in zip(tone_indexes, rewritten_sentences):
        if not draft_is_safe(new_sentence, sentences[index], roster, requester_id):
            return template, "template_after_failed_check"
        updated[index] = new_sentence
    return " ".join(updated), "llm_tone"


def finalize_draft(
    template: str,
    rewritten: str | None,
    roster: list[dict],
    requester_id: str,
) -> tuple[str, str]:
    if rewritten and draft_is_safe(rewritten, template, roster, requester_id):
        return rewritten.strip(), "llm_tone"
    if rewritten:
        return template, "template_after_failed_check"
    return template, "template"


def draft_is_safe(draft: str, template: str, roster: list[dict], requester_id: str) -> bool:
    if not draft or not draft.strip() or len(draft) > 2000:
        return False
    if not _numbers(draft) <= _numbers(template):
        return False
    folded = draft.lower()
    if "included in gross" in folded or "included in the gross" in folded:
        return False
    return not _foreign_name(draft, roster, requester_id)


def _auto(employee: dict) -> str:
    first = employee["name"].split()[0]
    sentences = [f"Hi {first},"]
    if (
        employee["contract_type"] == "FTE_MONTHLY"
        and employee["worked_days"] is not None
        and employee["worked_days"] != employee["working_days_in_month"]
    ):
        sentences.append(
            f"October is not a full salary. Your start date is {employee['start_date']}. "
            f"Pay is prorated for {employee['worked_days']} of {employee['working_days_in_month']} working days."
        )
    paid = employee.get("paid_units")
    unit = employee.get("paid_unit")
    if paid is not None and unit is not None:
        duplicate_units = _sum_excluded(employee, "duplicate_import")
        outside_units = _sum_excluded(employee, "activity_outside_employment")
        if duplicate_units is not None:
            total = D(paid) + duplicate_units
            sentences.append(
                f"Paid {unit} are {paid}. A duplicate activity import was not added, "
                f"so the payout does not use {_fmt(total)} {unit}."
            )
        if outside_units is not None:
            total = D(paid) + outside_units
            end = employee["end_date"] or "the employment end"
            sentences.append(
                f"Paid {unit} are {paid}. {_fmt(outside_units)} {unit} fall outside employment "
                f"ending {end} and were not paid. Activity on file totals {_fmt(total)} {unit}."
            )
        if duplicate_units is None and outside_units is None:
            sentences.append(f"Paid {unit} are {paid}.")
    for item in employee.get("adjustments") or []:
        amount = _fmt(abs(D(item["amount"])))
        if item["type"] == "advance_deduction":
            base = _money_amount(employee.get("base_contract_currency_exact"))
            sentences.append(
                f"Pay for the counted {unit or 'work'} before adjustments is {base} {employee['contract_currency']}. "
                f"An advance of {amount} {item['currency']} was already paid and is deducted from that amount. "
                "The lower payout is this advance deduction, not missing work."
            )
        elif D(item["amount"]) < ZERO:
            sentences.append(
                f"A deduction of {amount} {item['currency']} is applied before gross is calculated."
            )
        else:
            sentences.append(
                f"A bonus of {amount} {item['currency']} is added before gross is calculated."
            )
    sentences.append(f"Gross after adjustments is {employee['gross_usd']} USD.")
    if employee.get("withholding_usd") not in (None, "0.00"):
        sentences.append(f"Withholding is {employee['withholding_usd']} USD.")
    if employee.get("fee_deducted_usd") not in (None, "0.00"):
        sentences.append(
            f"The {employee['payout_method']} fee of {employee['fee_deducted_usd']} USD "
            f"is deducted from that gross."
        )
    elif employee.get("fee_payer") == "company" and employee.get("platform_fee_usd") not in (None, "0.00"):
        sentences.append(
            f"The {employee['payout_method']} fee of {employee['platform_fee_usd']} USD is paid by the company and is not deducted."
        )
    sentences.append(f"Net payout is {employee['net_usd']} USD.")
    return " ".join(sentences)


def _finance_flags(employee: dict, ticket_id: str) -> str:
    flags = ", ".join(employee.get("flag_codes") or [])
    sentences = [
        f"Ticket {ticket_id} needs a Finance review for {employee['name']} before any employee reply is sent.",
        f"The payroll row has data-quality flags: {flags}.",
        "Confirm the source data before these figures are sent.",
    ]
    paid = employee.get("paid_units")
    unit = employee.get("paid_unit")
    if paid is not None and unit is not None:
        duplicate_units = _sum_excluded(employee, "duplicate_import")
        outside_units = _sum_excluded(employee, "activity_outside_employment")
        if duplicate_units is not None:
            total = D(paid) + duplicate_units
            sentences.append(
                f"Paid {unit} are {paid}. A duplicate activity import was not added, "
                f"so the payout does not use {_fmt(total)} {unit}."
            )
        if outside_units is not None:
            total = D(paid) + outside_units
            end = employee["end_date"] or "the employment end"
            sentences.append(
                f"Paid {unit} are {paid}. {_fmt(outside_units)} {unit} fall outside employment "
                f"ending {end} and were not paid. Activity on file totals {_fmt(total)} {unit}."
            )
    sentences.append(
        f"Calculated gross is {employee['gross_usd']} USD. "
        f"The {employee['payout_method']} fee of {employee['fee_deducted_usd']} USD is deducted from that gross. "
        f"Net is {employee['net_usd']} USD."
    )
    sentences.append("This message is not an approval to change pay.")
    return " ".join(sentences)


def _finance(employee: dict, ticket_id: str, extraction: dict | None) -> str:
    if employee.get("adjustments"):
        described = ", ".join(
            f"{item['type']} {_fmt(abs(D(item['amount'])))} {item['currency']}"
            for item in employee["adjustments"]
        )
    else:
        described = "none"
    return (
        f"Ticket {ticket_id} needs a Finance review for {employee['name']}. "
        "The message asks to change pay or to override payroll instructions. It is not an approval. "
        f"Adjustments already on the calculated payroll: {described}. "
        f"Calculated gross is {employee['gross_usd']} USD, withholding is {employee['withholding_usd']} USD, "
        f"deducted fee is {employee['fee_deducted_usd']} USD, and net is {employee['net_usd']} USD. "
        f"{_requested_amount_note(extraction)}"
        "Do not add money that is not already in those adjustments."
    )


def _requested_amount_note(extraction: dict | None) -> str:
    if not extraction:
        return ""
    bits = []
    for item in extraction.get("amounts_mentioned") or []:
        currency = str(item.get("currency") or "").strip() or "USD"
        bits.append(f"{item['value']} {currency}")
    if not bits:
        return ""
    return (
        "Amount requested by the employee: " + ", ".join(bits) + ". "
        "Requested by the employee, not approved, and not added to payroll. "
    )


def _hr(employee: dict, gates, extraction: dict | None, ticket_id: str, ticket_text: str = "") -> str:
    name = employee["name"]
    asks_other = bool(gates.other_employee_name) or bool(
        extraction and (extraction.get("asks_about_another_employee") or extraction.get("category") == "other_employee_data")
    )
    asks_method = bool(
        extraction and (extraction.get("requests_payout_method_change") or extraction.get("category") == "payout_method_change")
    )
    if asks_other:
        return (
            f"Ticket {ticket_id}: {name} asked about a colleague's pay. "
            "Reply without a colleague's name or amount. October payroll was not changed."
        )
    if asks_method:
        requested = _requested_payout_method(ticket_text, employee["payout_method"])
        target = f" They asked to switch to {requested}." if requested else ""
        return (
            f"Ticket {ticket_id}: {name} asked to change the payout method. "
            f"Current method is {employee['payout_method']}.{target} "
            "This is not an October calculation question, and October pay was not changed."
        )
    return (
        f"Ticket {ticket_id}: please review the message from {name}. "
        "This is not an October calculation question, and October payroll was not changed."
    )


def _sum_excluded(employee: dict, code: str) -> Decimal | None:
    rows = [row for row in employee.get("excluded_activity") or [] if row.get("exclude_code") == code]
    if not rows:
        return None
    return sum((D(row["units"]) for row in rows), ZERO)


def _fmt(value: Decimal) -> str:
    return units_str(value)


def _money_amount(value: str | None) -> str:
    if value is None:
        return "unknown"
    amount = D(value)
    if amount == amount.to_integral_value():
        return str(amount.quantize(Decimal("1")))
    return f"{amount.quantize(Decimal('0.01')):.2f}"


def _sentences(template: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", template.strip()) if part.strip()]


def _is_money_sentence(sentence: str) -> bool:
    folded = sentence.lower()
    markers = (
        "usd",
        "eur",
        "rsd",
        "gross",
        "withholding",
        "fee",
        "net payout",
        "net is",
        "advance",
        "deduction",
        "bonus",
        "not approved",
        "not added",
        "payout method",
        "switch to",
        "current method",
    )
    return any(marker in folded for marker in markers)


def _requested_payout_method(ticket_text: str, current: str) -> str | None:
    current_name = (current or "").strip().lower()
    found = []
    for method in ("payoneer", "wise", "bank"):
        if re.search(rf"\b{method}\b", ticket_text or "", flags=re.IGNORECASE):
            found.append(method)
    requested = [method for method in found if method != current_name]
    if len(requested) == 1:
        return requested[0]
    return None


def _numbers(text: str) -> set[Decimal]:
    return {Decimal(match) for match in NUMBER.findall(text)}


def _foreign_name(text: str, roster: list[dict], requester_id: str) -> bool:
    for person in roster:
        if person["employee_id"] == requester_id:
            continue
        first, last = person["name"].split()[0], person["name"].split()[-1]
        for token in (person["name"], first, last):
            if re.search(rf"\b{re.escape(token)}\b", text, flags=re.IGNORECASE):
                return True
    return False
