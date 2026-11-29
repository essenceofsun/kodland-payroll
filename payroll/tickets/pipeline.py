"""Run every ticket against the frozen snapshot from stage A."""

from __future__ import annotations

from payroll.llm import DEFAULT_MAX_OUTPUT_TOKENS, LlmError
from payroll.tickets.decide import Decision, decide
from payroll.tickets.draft import compose_draft, render_draft, split_tone_and_money
from payroll.tickets.gates import evaluate_gates
from payroll.tickets.prompt import employee_view

MISSING_KEY_REASON = (
    "Extraction did not run because OPENAI_API_KEY is unset. Fields were not invented."
)


def process_tickets(snapshot: dict, tickets: list[dict], client) -> list[dict]:
    roster = snapshot["employees"]
    by_slack = {employee["slack_user_id"]: employee for employee in roster}
    return [_one(ticket, by_slack, roster, client) for ticket in tickets]


def _one(ticket: dict, by_slack: dict, roster: list[dict], client) -> dict:
    limit = client.max_output_tokens if client is not None else DEFAULT_MAX_OUTPUT_TOKENS
    model = client.model if client is not None else None
    employee = by_slack.get(ticket.get("slack_user_id"))
    base = {
        "ticket_id": ticket.get("ticket_id"),
        "slack_user_id": ticket.get("slack_user_id"),
        "model": model,
        "max_output_tokens": limit,
    }
    if employee is None:
        return {
            **base,
            "employee_id": None,
            "gates": {"injection_suspected": False, "other_employee_name": None},
            "extraction_status": "skipped",
            "extraction_error": "unknown_slack_user",
            "extracted_fields": None,
            "decision": "route_hr",
            "draft_recipient": "hr",
            "reasoning": "This Slack user is not on the employee roster. October payroll was not changed.",
            "draft_message": (
                f"Ticket {ticket.get('ticket_id')}: this Slack user is not on the employee roster. "
                "October payroll was not changed."
            ),
            "draft_source": "template",
        }

    gates = evaluate_gates(ticket.get("text") or "", roster, employee["employee_id"])
    view = employee_view(employee)
    extraction = None
    status = "skipped"
    error = None
    if client is None:
        error = "missing_api_key"
    else:
        try:
            extraction = client.extract(ticket, view)
            status = "ok"
        except LlmError as exc:
            status = "invalid"
            error = exc.code

    decision = decide(gates, extraction, employee)
    if status == "invalid" and decision.decision is None:
        decision = Decision(
            "route_hr",
            "hr",
            "The model response did not match the schema. A person needs to read the ticket. No payroll fields were invented.",
        )
    reasoning = decision.reasoning
    if client is None and decision.decision is None:
        reasoning = MISSING_KEY_REASON
    elif client is None and reasoning:
        reasoning = f"{reasoning} {MISSING_KEY_REASON}"

    draft_message = None
    draft_source = None
    if decision.decision is not None:
        template = render_draft(
            decision,
            employee,
            gates,
            extraction,
            ticket["ticket_id"],
            ticket.get("text") or "",
        )
        tone, _money = split_tone_and_money(template)
        rewritten_tone = None
        if client is not None and status == "ok" and tone:
            try:
                rewritten_tone = client.rewrite_tone(tone)
            except LlmError:
                rewritten_tone = None
        draft_message, draft_source = compose_draft(
            template,
            rewritten_tone,
            roster,
            employee["employee_id"],
        )
    return {
        **base,
        "employee_id": employee["employee_id"],
        "gates": gates.as_dict(),
        "extraction_status": status,
        "extraction_error": error,
        "extracted_fields": extraction,
        "decision": decision.decision,
        "draft_recipient": decision.recipient,
        "reasoning": reasoning,
        "draft_message": draft_message,
        "draft_source": draft_source,
    }

