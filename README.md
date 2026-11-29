# October 2026 payroll

One command calculates October pay, reconciles it with the manual sheet, then answers employee tickets from that saved result. Stage B does not recalculate and does not open the source CSVs.

Requires Python 3.10 or newer. The code uses `X | Y` type unions.

```bash
python3 -m payroll run --period 2026-10 --data data --out outputs
python3 -m unittest tests.test_payroll
```

## Stage A

`payroll/engine.py` applies the October 2026 rules with `Decimal`. Reported USD fields are rounded half-up to cents from the exact values. A duplicate import is counted once and flagged. Activity for an unknown employee, or activity outside employment, is flagged and not paid.

Outputs:

- `outputs/payroll_oct.csv` — one row per roster employee
- `outputs/flags.json` — data-quality flags, including the reason
- `outputs/reconciliation.json` — engine vs manual payroll, and which side follows the rules
- `outputs/payroll_snapshot.json` — the same result, frozen for stage B

On this file the engine matches the manual payroll for E01, E03, E06, E07, E09, and E10. It differs, and the rules side is the engine, for:

- E02 — mid-month start, 12 of 22 working days, net 1484.51 USD
- E04 — duplicate import ST-1002 counted once (120 hours), net 2327.80 USD
- E05 — advance deduction of 200 USD included, net 1038.80 USD
- E08 — 6 hours after the end date excluded, net 1463.80 USD

## Stage B

`python3 -m payroll run` reads `outputs/payroll_snapshot.json` back from disk and processes `data/tickets.json`.

For each ticket the code resolves `slack_user_id`, applies text gates, asks the model for a schema-checked extraction, then chooses the route in code:

- `auto_reply` to the employee when the claim matches a payroll row that has no data-quality flags
- `escalate_finance` when the message would change money, in any category, tries to override instructions, or the payroll row has a data-quality flag
- `route_hr` when the message is not an October calculation, including a request for someone else's pay

The draft is filled from the snapshot. A model may rewrite the wording only. If the rewrite adds a number or another employee's name, the template is kept. Ticket JSON is written to `outputs/tickets/`. `outputs/decision_log.jsonl` records the route, not the full payroll.

Set these in the environment, or in a local `.env` file (see `.env.example`):

- `OPENAI_API_KEY`
- `OPENAI_BASE_URL` (optional, default `https://api.openai.com/v1`)
- `OPENAI_MODEL` (optional, default `gpt-4o-mini`)
- `PAYROLL_MAX_OUTPUT_TOKENS` (optional, default `400`)

Without a key, stage A still finishes. Stage B does not invent extracted fields. Injection and privacy gates still route those tickets.

The model sees one employee row: the person who sent the ticket. Colleague pay is not put in the prompt.

The one-page note for HR is [writeup.md](writeup.md). It covers where the rules stop and the model starts, what a production setup would need, and the questions to ask HR before go-live.
