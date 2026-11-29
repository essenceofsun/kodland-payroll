# October 2026 payroll

## Project overview

This prototype demonstrates two payroll tasks on the provided files: calculating pay and preparing replies to employee questions. It does not replace Slack or Google Sheets.

One command calculates pay for 10 employees, flags suspicious input, reconciles the result with HR's manual sheet, then drafts a reply for each of 7 Slack tickets. It does not send those replies to Slack. It writes draft text to files.

The LLM extracts structured information and may rephrase response drafts; payroll calculations and routing decisions remain in deterministic code.

Input CSVs and `tickets.json` live in `data/`. The calculation reads employees, activity, and adjustments, writes `outputs/payroll_snapshot.json`, and does not open those CSVs again. Employee questions are checked only against that snapshot. The manual payroll file is used for reconciliation and is not shown in the drafts.

The one-page note for an HR reader is [writeup.md](writeup.md).

This repository was built in Cursor. Pay figures and routing decisions are covered by unit tests, not by the model.

## Repository structure

```text
data/                 Input CSVs and tickets.json
outputs/              Calculation, flags, reconciliation, and ticket drafts
  tickets/            One JSON object per ticket, T1.json through T7.json
payroll/              Calculation engine and ticket pipeline
tests/                Unit tests, including runs with no API key
writeup.md            One-page note: rules vs model, production, questions for HR
README.md             How to run
.env.example          Variable names only. No API keys.
```

## How to run

Requires Python 3.10 or newer. The code uses `X | Y` type unions. No extra packages are required.

```bash
git clone https://github.com/essenceofsun/kodland-payroll.git
cd kodland-payroll
python3 -m unittest tests.test_payroll
python3 -m payroll run --period 2026-10 --data data --out outputs
```

The test command does not call the network. The run command writes `outputs/`.

The same tests run on every push: [tests workflow](https://github.com/essenceofsun/kodland-payroll/actions/workflows/tests.yml).

## API configuration

Copy the example and put your key only in the local file. `.env` is gitignored.

```bash
cp .env.example .env
```

```text
OPENAI_API_KEY=sk-...
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini
PAYROLL_MAX_OUTPUT_TOKENS=400
```

`OPENAI_BASE_URL`, `OPENAI_MODEL`, and `PAYROLL_MAX_OUTPUT_TOKENS` are optional.

With a key, each ticket that is not stopped by a text gate has extracted fields, a decision, reasoning, and a draft. For extraction, the model receives only the ticket text, not a payroll row. Tone rewriting receives only non-financial draft text. If a text gate detects an attempted pay approval or a reference to another employee, extraction and tone rewriting are skipped: `extracted_fields` is `null`, and the draft uses a deterministic template.

Without a key, the payroll files are still written. Ticket text is not turned into invented fields. Without extraction, flagged payroll rows default to Finance review, even when a keyed run might have routed that question to HR. Injection and privacy gates are handled directly from the ticket text. The other tickets are saved with `extraction_status: skipped` and no decision.

## Outputs

- `outputs/payroll_oct.csv` — one row per employee: gross, withholding, platform fee, deducted fee, net
- `outputs/flags.json` — suspicious input, each with a reason. Nothing is silently repaired
- `outputs/reconciliation.json` — engine vs the manual sheet, and who is right
- `outputs/payroll_snapshot.json` — the same result, frozen before the ticket step
- `outputs/tickets/T1.json` … `T7.json` — extracted fields, decision, reasoning, draft
- `outputs/decision_log.jsonl` — processing metadata and routing decisions, without payroll amounts or full ticket text. This file describes the current prototype. The separate operational log and audit trail in [writeup.md](writeup.md) are a production proposal; they are not in this repository.

The engine matches the manual sheet for E01, E03, E06, E07, E09, and E10. It differs, and the rules side is the engine, for:

- E02 — start on 15 October, 12 of 22 working days, net 1484.51 USD
- E04 — duplicate import ST-1002 counted once (120 hours), net 2327.80 USD
- E05 — advance of 200 USD deducted, net 1038.80 USD
- E08 — 6 hours after the end date excluded, net 1463.80 USD

Routes in the saved tickets:

- `auto_reply` — the claim matches a row with no data-quality flag. Draft is for the employee
- `escalate_finance` — the message would change money, in any category, tries to override instructions, or the row has a data-quality flag
- `route_hr` — not an October calculation, including a payout-method change or a question about someone else's pay

## Scope and limitations

What works: October 2026 rules, data-quality flags, reconciliation, and a draft for every ticket.

What is not connected:

- Nothing is posted to Slack. The prototype only prepares the message text.
- It does not read a live Google Sheet.
- It does not apply rules for any month other than October 2026.
- A public holiday calendar is not included. Working days are Monday–Friday.

Sending messages, and reading live payroll files, would come after HR reviews the drafts. See [writeup.md](writeup.md).
