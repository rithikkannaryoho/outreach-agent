import asyncio
import shutil
import time
from pathlib import Path

import outreach.db as dbmod

DB = Path("workflow_run.db")
DB.unlink(missing_ok=True)
dbmod.DB = DB                                      # this run has its own database

from outreach import approval, audit, crm, guards, llm, pipeline
from outreach.db import conn

CSV = "data/prospects.csv"
OUT = Path("workflow_outbox")
shutil.rmtree(OUT, ignore_errors=True)
crm.OUTBOX = OUT
approval.init_approval_db()
crm.ensure_ready()

print("######################### FULL WORKFLOW WITH 10 PROSPECTS #########################")
check = guards.input_guard(CSV)
valid, rejected_rows = len(check["valid"]), len(check["invalid"])
llm.reset_usage(max_cost_usd=0.50)                 # per-run cost cap

t0 = time.perf_counter()
res = asyncio.run(pipeline.run_guarded("workflow-user", CSV, draft=True))
t_pipeline = time.perf_counter() - t0
if res["status"] != "drafted":
    raise SystemExit(f"The run did not finish: {res}")
run_id = res["run_id"]

print("\n--- Review step (simulated reviewer decisions: 6 approved, 1 edited, 2 rejected, the rest left pending) ---")
t1 = time.perf_counter()
for i, d in enumerate(approval.list_drafts("DRAFT")):
    if i < 6:
        approval.approve(d["id"], "reviewer-demo")
    elif i == 6:
        approval.approve(d["id"], "reviewer-demo", subject=d["subject"], body=d["body"] + "\n\nP.S. Happy to share a short case study if useful.")
    elif i < 9:
        approval.reject(d["id"], "reviewer-demo", "Not a priority account this quarter")
t_review = time.perf_counter() - t1

with conn() as c:
    status = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) AS n FROM drafts WHERE run_id=? GROUP BY status", (run_id,))}
    decisions = {r["decision"]: r["n"] for r in c.execute("SELECT decision, COUNT(*) AS n FROM decisions WHERE run_id=? GROUP BY decision", (run_id,))}
    crm_rows = c.execute("SELECT COUNT(*) FROM crm_activities WHERE run_id=?", (run_id,)).fetchone()[0]
    audit_entries, audit_tokens = c.execute("SELECT COUNT(*), COALESCE(SUM(tokens),0) FROM audit_log WHERE run_id=?", (run_id,)).fetchone()
approved = decisions.get("APPROVED", 0) + decisions.get("EDITED_APPROVED", 0)
sent, files = status.get("SENT", 0), len(list(OUT.glob("*.txt")))
drafts_total = sum(status.values())
cost = llm.cost_usd()
problems = guards.verify_audit(run_id)

issues = []
for key in ("FAILED", "BLOCKED_UNGROUNDED", "BLOCKED_OUTPUT"):
    if status.get(key):
        issues.append(f"{status[key]} draft(s) ended as {key}")
if crm_rows != sent:
    issues.append(f"CRM rows ({crm_rows}) do not match SENT drafts ({sent})")
if files != sent:
    issues.append(f"outbox files ({files}) do not match SENT drafts ({sent})")
if problems:
    issues.append("audit trail problems: " + "; ".join(problems[:3]))
if res["research"]["no_result"]:
    issues.append(f"{res['research']['no_result']} prospect(s) had no research")

rows = [
    ("Prospects in the CSV", f"{valid + rejected_rows} rows: {valid} valid, {rejected_rows} rejected by the input guard"),
    ("Researched", f"{res['research']['researched']}/{valid} ({res['research']['no_result']} no result)"),
    ("Drafts created", f"{drafts_total} (" + ", ".join(f"{k} {v}" for k, v in sorted(status.items())) + ")"),
    ("Reviewer decisions (simulated)", f"{approved} approved (incl. {decisions.get('EDITED_APPROVED', 0)} edited), {decisions.get('REJECTED', 0)} rejected, {status.get('DRAFT', 0)} pending"),
    ("Emails sent (mock) / CRM rows", f"{sent} / {crm_rows}"),
    ("Pipeline time (research + drafting + guards)", f"{t_pipeline:.1f} s"),
    ("Review + send time", f"{t_review:.1f} s"),
    ("Total time", f"{t_pipeline + t_review:.1f} s"),
    ("Model calls", str(llm.USAGE["calls"])),
    ("Tokens (in / out / total)", f"{llm.USAGE['in']} / {llm.USAGE['out']} / {llm.USAGE['in'] + llm.USAGE['out']}"),
    ("Cost", f"${cost:.4f} (${cost / max(drafts_total, 1):.4f} per draft, ${cost / max(sent, 1):.4f} per sent email; cap $0.50 per run)"),
    ("Audit entries", f"{audit_entries} ({'complete: 8 fields on every step' if not problems else 'PROBLEMS'})"),
]
md = ["# Run summary: 10 prospects", "", f"Run id: `{run_id}`", "", "| Metric | Value |", "|---|---|"] + [f"| {k} | {v} |" for k, v in rows]
md += ["", "Issues found: " + ("none" if not issues else "; ".join(issues)),
       "", "Cost uses gpt-4o-mini prices ($0.15 / $0.60 per 1M tokens); reviewer decisions are simulated."]
Path("run_summary.md").write_text("\n".join(md), encoding="utf-8")
print("\n" + "\n".join(md))
print(f"\nCross-check: audit-log tokens {audit_tokens} vs model-reported tokens {llm.USAGE['in'] + llm.USAGE['out']} (the audit log counts the draft and guard calls)")
print("Saved: run_summary.md")