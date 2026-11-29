# How October payroll answers are produced

One run does two steps. First, fixed rules calculate October pay and compare it with HR's manual sheet. Second, each Slack question is checked against that saved result. The model never calculates money.

The rules own the salary formula, the 22 working days, FX, withholding, platform fees, and the route. A duplicate time import is counted once and flagged. Hours after an end date are not paid and are flagged. An advance is deducted before gross. The model only reads the employee's own words into a fixed form (category, claim, hours, lessons, amounts) and may rephrase a draft. If that rephrase adds a number or another person's name, the original draft is kept. A message that tries to approve a bonus, or that asks for a colleague's pay, is stopped before the draft can follow it.

An automatic reply draft is generated only when the claim matches the calculation and the employee's payroll row has no data-quality flags. No messages are sent to Slack in this exercise. If the row was flagged, Finance reviews it before anyone replies. A request to change the payout method goes to HR. A request to change the amount goes to Finance even when it is phrased as a payout question. A mentioned amount counts only after its currency is converted to USD with the October rates. Nothing in the ticket text can add money. The model may rephrase a greeting, but sentences that state amounts, deductions, or the net payout stay as written.

## Taking this to Kodland

Netlify can host the internal page, with login restricted to Compensation and Benefits and Finance. That page is only the interface. The Python calculation and access to payroll data run on a closed backend or worker. Payroll rules do not run in the browser. The payroll files stay in a private store. The page reads a snapshot for the open period. It does not give the model the whole sheet. Each prompt contains one employee, the person who asked.

Names, pay, and Slack ids are personal data. Keep them in the private store, not in the page's public bundle. The model key lives in the host's secret store, the same way `.env` stays off GitHub. The decision log records the route, the employee id, and the model name. It does not store the key or the full payroll. Cap each reply (`PAYROLL_MAX_OUTPUT_TOKENS`, now 400) and stop the job for a period if the call count or cost passes a limit agreed with Finance.

## Checking it with HR before go-live

Sit with HR on the October file. Walk the four rows that differ from the manual sheet, then the seven tickets, and ask HR to mark each reply "send", "edit", or "do not send". Do not turn on automatic sending until HR accepts the flagged cases.

Questions to settle first:

1. Which public holidays should come out of the 22 working days, and who updates that calendar?
2. When the same time import arrives twice, do we always pay one copy, or hold the person until HR confirms?
3. Is an advance always deducted in the currency on the adjustment file, and should the employee see the pre-advance amount?
4. Which flagged rows may still get an automatic explanation, and which must wait for Finance?
5. Can hours logged after a leaving date ever be paid, or are they always excluded?

This exercise does not post to Slack, does not read a live Google Sheet, and encodes only the October 2026 rules. Those are the next steps after HR answers the questions above.

## How the code was written

I used Cursor as an AI coding assistant to develop and refine the implementation, tests, and documentation. I reviewed the generated changes against the assignment rules and sample cases. Payroll amounts are calculated deterministically in Python, and routing decisions are made by code using validated extraction results and hard-coded rules. Automated tests cover the calculation and routing logic. The LLM does not calculate pay or make final routing decisions.
