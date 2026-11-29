# Payroll automation: prototype and production plan

## How it works

Python applies the October rules, calculates pay, flags issues and reconciles results with HR’s sheet. The LLM extracts ticket details into a validated schema. Code checks claims against the employee’s payroll snapshot and selects the route.

Matching questions on unflagged rows get an employee reply draft. Flagged calculation questions and pay changes go to Finance. Payout-method changes and other non-calculation questions go to HR. Hard-coded checks route attempted pay approvals to Finance and requests about another employee’s pay to HR. Financial figures come from the snapshot; the LLM only rewrites non-financial wording.

Python handles calculations and routing because they need clear, testable rules. The LLM interprets free text. n8n or Make can connect the workflow to other systems.

## Taking it to production

1. **Map the process.** Identify data sources, owners and repetitive manual work. Check whether the Analytics pipelines for Sales and Teachers could support the new workflow.

2. **Set up data and backend.** Use a private Python backend with a Netlify UI, or a single internal service. Start with read-only access. Save each payroll run as a versioned snapshot. Link drafts to the snapshot used and hold affected drafts for review when corrected data changes the figures.

3. **Connect the workflow.** n8n or Make can trigger the backend when new data arrives and deliver drafts to private HR or Finance queues. They can also remind teams about pending tickets. Python remains responsible for calculations and routing.

4. **Protect data.** Use role-based access, restricted payroll storage and a secret manager. Send only necessary employee data to an LLM provider approved by Kodland.

5. **Monitor and handle failures.** Keep operational logs separate from a restricted audit trail of snapshots, rule versions and approvals. Set retention rules, an overall LLM budget and cost alerts. The prototype has a 400-token per-call limit. If the model is unavailable, calculations continue and tickets needing extraction go to manual review. Hard-gated tickets should bypass the LLM.

## HR validation

Compare calculations with closed payroll periods. Have HR mark drafts “send”, “edit” or “do not send”, then run one full cycle in shadow mode without employee messages. After sign-off, enable automatic replies only for matching questions on unflagged rows. Keep exceptions with HR or Finance.

Track calculation accuracy, routing quality, draft acceptance and manual hours saved.

**Questions for HR:**

1. Could you walk me through a typical payroll cycle and the tools involved?
2. Which steps create the most repetitive work, manual checks or back-and-forth?
3. Where does payroll data come from, and who owns each source?
4. Which cases can be automated, and which need HR or Finance approval?
5. What would make the first pilot successful?

## Scope and next steps

The prototype covers the supplied synthetic October 2026 data, including calculations, flags, reconciliation and all seven tickets. It uses local files and generates reply drafts, with no live integrations or Slack delivery.

One improvement remains: hard-gated tickets still trigger LLM extraction even when code can determine their route. I would bypass the model for these cases in production.

**Next steps:**
1. Validate rules and exceptions with HR.
2. Select a pilot and agree on success metrics.
3. Connect the required data sources.
4. Run in shadow mode, then roll out gradually.

I used Cursor to develop the code, tests and documentation, then reviewed the results against the assignment. Tests cover calculations, reconciliation and routing.
