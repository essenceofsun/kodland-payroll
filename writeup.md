I'm# Payroll automation: prototype and production plan

## How it works

Python calculates October pay, flags issues and reconciles HR’s sheet. The LLM extracts ticket details from the message text into a validated schema and does not receive the payroll row. Code matches the Slack user, checks the claim against the payroll snapshot and selects the route.

Matching questions on unflagged rows get an employee draft. Flagged calculation questions and pay changes go to Finance; payout-method changes and other non-calculation questions go to HR. Raw-text checks route attempted pay approvals to Finance and requests about another employee’s pay to HR. Figures come from the snapshot; code rejects rewrites that add numbers or another employee’s name.

Python handles testable financial rules. The LLM handles free text. n8n or Make can connect systems, but should not calculate pay.

## Taking it to production

1. **Map the process.** Identify data sources, owners, existing automation and repetitive work. Review Analytics pipelines for Sales and Teachers.

2. **Set up data and backend.** Use a private Python backend with a Netlify UI, or one internal service. Start read-only. Save each run as a versioned snapshot; drafts reference it, and corrections create a new version with affected drafts held for review.

3. **Connect the workflow.** n8n or Make can trigger the backend, send drafts to private HR or Finance queues and remind teams about pending tickets. Enable employee replies only after validation. Python controls calculations and routing.

4. **Protect data.** In production, verify incoming Slack events using Slack’s signing secret. Map the verified Slack user ID to one unique, active employee record and enforce row-level access in the backend; unknown or ambiguous identities go to manual review. The LLM receives ticket text only; payroll rows stay in the backend. Send replies containing pay details only through private Slack messages. Use role-based access, restricted payroll storage and a secret manager. Send only the ticket text needed for extraction to an LLM provider approved by Kodland.

5. **Monitor and handle failures.** Keep operational logs (ticket ID, status, route, model and token limit) separate from a restricted audit trail (snapshot, rule version and approvals). Set access and retention rules, an overall LLM budget and alerts. Keep the 400-token response cap. If the LLM is unavailable, calculations continue and tickets needing extraction go to manual review. Raw-text security and privacy checks bypass the LLM.

## HR validation

Compare calculations with confirmed closed-period results and resolve mismatches with HR and Finance. HR marks drafts “send”, “edit” or “do not send”, then reviews one cycle in shadow mode without employee messages. After sign-off, enable automatic replies only for matching questions on unflagged rows. Track accuracy, routing quality, draft acceptance and manual hours saved.

**Questions for HR:**

1. Could you walk me through a typical payroll cycle and the tools involved?
2. Which steps create the most repetitive work or manual checks?
3. Where does payroll data come from, and who owns each source?
4. Which cases need HR or Finance approval?
5. What would make the first pilot successful?

**Not done within 3 hours**

* Security: checks cover known risky phrases, not all prompt-injection attempts.
* Logging: add model_called to show when the LLM was skipped.
* Tests: add a check that blocked tickets skip tone rewriting too.
* Docs: make the Finance vs HR routing rules clearer.
* Improve the terminal output to show where results are saved and how tickets are split by decision.

## Scope and next steps

The prototype covers the supplied synthetic October 2026 data, including calculations, flags, reconciliation and all seven tickets. It uses local files and generates drafts; live integrations and Slack delivery are outside scope. Attempted pay approvals and requests about another employee's pay are routed from the ticket text, and the model is not called.

**Next steps:** validate rules with HR, select a pilot and success metrics, connect its data, then test in shadow mode before gradual rollout.

I used Cursor to develop the code, tests and documentation, then reviewed the results against the assignment. Tests cover calculations, reconciliation and routing.
