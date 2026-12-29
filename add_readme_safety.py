from pathlib import Path

SECTION = """

## Safety rules

These rules are enforced in code and proven by `python run_tests.py` (see test_report.md).

1. **No email is sent without APPROVED.** A draft moves DRAFT -> APPROVED -> SENT only. The rule is checked in four places:
   the API (`POST /api/drafts/{id}/send` returns 403 for anything not APPROVED), `send_and_log`, the sender function `mock_send`
   (it re-reads the status from the database itself), and database triggers that reject an illegal status change even in raw SQL.
2. **Only a human approves.** Every decision is stored in `decisions` with reviewer, time and reason. The model cannot pass an
   `approved` flag: it is not a tool argument.
3. **REJECTED and SENT are final.** A rejection needs a written reason.
4. **One email, one CRM row, one delivery.** `crm_activities.draft_id` is UNIQUE, `send_and_log` is idempotent, and the sender
   uses the draft id as an idempotency key (a repeated delivery is suppressed).
5. **Send, CRM log and the SENT mark are one transaction.** If the CRM is down, nothing is sent and nothing is logged: the draft
   stays APPROVED and can be retried (API answer: 503).
6. **Restart safe.** `runner.process_run` can be stopped at any moment. `runner.resume_interrupted()` finishes interrupted runs
   without duplicate emails. Known limit: a crash between delivery and commit can repeat the delivery attempt once; the
   idempotency key makes the provider ignore it (a real provider needs an `Idempotency-Key` header).
7. **Guards.** Input guard (valid CSV only), research guard (prompt-injection text is quarantined before the model sees it),
   output guard (no PII beyond the contact's name and business email, no unsupported claims), a per-user limit of 5 runs per hour
   and a limit of 20 emails per sender per day.
8. **Full audit trail.** Every step is stored in `audit_log` (run_id, timestamp, step, thought, action, action_input,
   observation, tokens). Email addresses and API keys are masked before they are written.

Run the tests: `python run_tests.py`. Run the approval page: `python -m uvicorn app_ui:app --port 8010`.
"""
p = Path("README.md")
text = p.read_text(encoding="utf-8") if p.exists() else "# Multi-Step Sales Outreach Agent\n"
if "## Safety rules" in text:
    print("README.md already has the safety rules")
else:
    p.write_text(text.rstrip() + SECTION, encoding="utf-8")
    print("Safety rules added to README.md")