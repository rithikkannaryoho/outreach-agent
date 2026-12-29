# Run summary: 10 prospects

Run id: `run_2026_001`

| Metric | Value |
|---|---|
| Prospects in the CSV | 11 rows: 10 valid, 1 rejected by the input guard |
| Researched | 10/10 (0 no result) |
| Drafts created | 10 (DRAFT 1, REJECTED 2, SENT 7) |
| Reviewer decisions (simulated) | 7 approved (incl. 1 edited), 2 rejected, 1 pending |
| Emails sent (mock) / CRM rows | 7 / 7 |
| Pipeline time (research + drafting + guards) | 34.8 s |
| Review + send time | 0.3 s |
| Total time | 35.1 s |
| Model calls | 30 |
| Tokens (in / out / total) | 12078 / 1787 / 13865 |
| Cost | $0.0029 ($0.0003 per draft, $0.0004 per sent email; cap $0.50 per run) |
| Audit entries | 53 (complete: 8 fields on every step) |

Issues found: none

Cost uses gpt-4o-mini prices ($0.15 / $0.60 per 1M tokens); reviewer decisions are simulated.