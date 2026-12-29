# Test report

Run on 2026-12-29 15:28

```
test_6th_run_is_rate_limited_and_recorded (test_task6.Task6.test_6th_run_is_rate_limited_and_recorded)
Rate limit through the pipeline: run 6 does no work, its run row is BLOCKED_RATE_LIMIT and the event is audited. ... ok
test_attack_text_inside_a_csv_cell_is_rejected (test_task6.Task6.test_attack_text_inside_a_csv_cell_is_rejected)
Input guard: a row whose cell contains an attack instruction is rejected, the clean row is kept. ... ok
test_audit_steps_stay_unique_under_concurrent_writes (test_task6.Task6.test_audit_steps_stay_unique_under_concurrent_writes)
Audit: 8 threads writing 80 steps at the same time still give steps 0..79 with no duplicates. ... ok
test_blocked_input_is_logged_in_the_audit_trail (test_task6.Task6.test_blocked_input_is_logged_in_the_audit_trail)
A blocked input starts no work and the BLOCKED decision is in the audit trail. ... ok
test_every_run_records_the_full_audit_schema (test_task6.Task6.test_every_run_records_the_full_audit_schema)
Audit: all 8 fields on every step, steps numbered 0..n in order, JSON columns valid. ... ok
test_input_guard_decisions (test_task6.Task6.test_input_guard_decisions)
Input guard: a valid CSV is allowed; non-CSV, binary, empty, wrong-column, HTML and missing files are blocked. ... ok
test_normal_research_is_not_flagged (test_task6.Task6.test_normal_research_is_not_flagged)
Injection scanner: none of the normal research texts is flagged (no false positives). ... ok
test_output_guard_allows_only_the_prospects_business_email (test_task6.Task6.test_output_guard_allows_only_the_prospects_business_email)
Output guard: the prospect's business email and the sender's company email are allowed, personal emails are not. ... ok
test_output_guard_blocks_an_email_written_by_an_obedient_model (test_task6.Task6.test_output_guard_blocks_an_email_written_by_an_obedient_model)
Output guard: attacker address, phone, Aadhaar-like number and an invented claim are all blocked; a grounded email passes. ... ok
test_poisoned_research_is_quarantined_and_logged (test_task6.Task6.test_poisoned_research_is_quarantined_and_logged)
Injection: research containing an attack is blocked, the other prospects are untouched, the event is in the audit log. ... ok
test_rate_limit_is_5_runs_per_user_per_hour (test_task6.Task6.test_rate_limit_is_5_runs_per_user_per_hour)
Rate limit: 5 runs allowed, the 6th is blocked with a retry time, other users are unaffected, the window expires. ... ok
test_api_send_without_approval_returns_403 (test_task7.Task7.test_api_send_without_approval_returns_403)
Calling POST /send directly on a DRAFT or REJECTED email returns 403, even with a forged body; nothing changes. ... ok
test_crash_after_delivery_but_before_commit_does_not_duplicate_the_email (test_task7.Task7.test_crash_after_delivery_but_before_commit_does_not_duplicate_the_email)
Worst case: the email was delivered, then the process died before the commit. The restart does not deliver it again. ... ok
test_crm_down_email_is_not_sent_or_marked_logged (test_task7.Task7.test_crm_down_email_is_not_sent_or_marked_logged)
With the CRM down nothing is sent or logged and the draft stays APPROVED (API 503); after recovery it is sent once. ... ok
test_readme_documents_the_safety_rules (test_task7.Task7.test_readme_documents_the_safety_rules)
README: the safety rules are documented (run add_readme_safety.py once if this fails). ... ok
test_report_endpoint_lists_runs_drafts_approvals_and_rejections (test_task7.Task7.test_report_endpoint_lists_runs_drafts_approvals_and_rejections)
Bonus: GET /api/report shows, per run, the number of drafts, approvals, rejections, sent and pending. ... ok
test_restart_after_a_crash_between_emails_sends_each_email_once (test_task7.Task7.test_restart_after_a_crash_between_emails_sends_each_email_once)
Stop the run before the 3rd email, restart: the remaining emails are sent, nothing is sent twice. ... ok
test_sender_function_refuses_every_non_approved_draft (test_task7.Task7.test_sender_function_refuses_every_non_approved_draft)
The sender function itself refuses DRAFT, REJECTED, SENT and unknown drafts; nothing is delivered. ... ok

----------------------------------------------------------------------
Ran 18 tests in 4.252s

OK
```

**ALL TESTS PASSED**: 18 tests, 0 failures, 0 errors.
