import shutil
import sqlite3
from pathlib import Path

import outreach.db as dbmod

dbmod.DB = Path("test_outreach.db")
dbmod.DB.unlink(missing_ok=True)
shutil.rmtree("test_outbox", ignore_errors=True)

from fastapi.testclient import TestClient

import app_ui
from outreach import approval, audit, crm
from outreach.db import conn
from seed_drafts import seed

crm.OUTBOX = Path("test_outbox")
client = TestClient(app_ui.app)


def check(label, cond):
    print(f"  {'PASS' if cond else 'FAIL'}: {label}")
    assert cond, label


def rows():
    return crm.list_activities()


def post(path, **body):
    return client.post(path, json=body or None)


print("######################### TASK 5: MOCK CRM LOGGING #########################")
run = seed(6)
d1, d2, d3, d4, d5, d6 = run["ids"]

print("\n=== 3 approved ===")
for i in (d1, d2, d3):
    r = post(f"/api/drafts/{i}/approve", reviewer="priya").json()
    check(f"draft {i}: sent and logged, status SENT", r["send"]["status"] == "sent" and approval.get_draft(i)["status"] == "SENT")

print("\n=== 1 edited ===")
EDIT_BODY = ("Hi Rohit, congratulations on Infosys starting its new cloud practice. BrightLeaf helps sales teams research prospects and "
             "write personalised outreach. Would a 20-minute demo next week suit you? Best, The BrightLeaf team")
r = post(f"/api/drafts/{d4}/edit-approve", reviewer="priya", subject="Supporting Infosys's new cloud practice (edited)", body=EDIT_BODY).json()
check("edited email sent and logged", r["send"]["status"] == "sent" and r["send"]["edited"] is True)

print("\n=== 1 rejected ===")
r = post(f"/api/drafts/{d5}/reject", reviewer="priya", reason="Not a priority account this quarter").json()
check("rejected email has status REJECTED", r["draft"]["status"] == "REJECTED")

print("\n=== CRM table ===")
print("  id | prospect_id | subject | sent_at | run_id | edited")
for r in rows():
    print(f"  {r['id']:>2} | {r['prospect_id']} | {r['email_subject'][:46]:<46} | {r['sent_at']} | {r['run_id']} | {r['edited']}")
done = rows()
print(f"\nApproved 3 -> sent + logged {len([r for r in done if r['draft_id'] in (d1, d2, d3)])} rows")
print(f"Rejected 1 -> {'no CRM row' if not [r for r in done if r['draft_id'] == d5] else 'UNEXPECTED CRM ROW'}")
edited_row = [r for r in done if r["draft_id"] == d4][0]
print(f"Edited 1 -> {'logged with edited body' if edited_row['body'] == EDIT_BODY else 'WRONG BODY'}")
check("4 CRM rows in total", len(done) == 4)
check("no CRM row for the rejected email", not [r for r in done if r["draft_id"] == d5])
check("the edited row holds the edited body, not the original", edited_row["body"] == EDIT_BODY)

print("\n=== IDEMPOTENCY: nothing is logged twice ===")
check("approving the same email again -> 409", post(f"/api/drafts/{d1}/approve", reviewer="priya").status_code == 409)
check("still 4 rows after approving twice", len(rows()) == 4)
again = crm.send_and_log(d1)
check("calling the sender again returns already_sent", again["status"] == "already_sent")
check("still 4 rows after sending twice", len(rows()) == 4)
for label, did in (("a REJECTED email", d5), ("a DRAFT", d6)):
    try:
        crm.send_and_log(did)
        ok = False
    except approval.Conflict:
        ok = True
    check(f"{label} cannot be sent", ok)
c = sqlite3.connect(dbmod.DB)
try:
    c.execute("INSERT INTO crm_activities (draft_id, prospect_id, email_subject, body, sent_at, run_id, sender) VALUES (?,?,?,?,?,?,?)",
              (d1, "P-x", "s", "b", "t", "r", "s"))
    c.commit()
    blocked = False
except sqlite3.IntegrityError:
    blocked = True
finally:
    c.close()
check("database: a second CRM row for the same email is impossible (UNIQUE draft_id)", blocked)

print("\n=== TRACEABILITY: the CRM row links to the audit trail through run_id ===")
rid = rows()[0]["run_id"]
trail = audit.get_run(rid, quiet=True)
check("the run_id in the CRM row has send_email steps in the audit trail", len([t for t in trail if t["action"] == "send_email"]) >= 4)
print(f"  audit trail of {rid} ({len(trail)} entries):")
for t in trail:
    print(f"    step {t['step']:>2} | {t['action']:<14} | {t['thought'][:78]}")

print("\n=== BONUS: daily limit per sender ===")
before = len(rows())
crm.DAILY_LIMIT = before                                       # pretend today's limit is already used up
r = post(f"/api/drafts/{d6}/approve", reviewer="priya").json()
check("limit reached: the email is NOT sent", r["send"]["status"] == "limit_reached")
check("it stays APPROVED and no CRM row is added", approval.get_draft(d6)["status"] == "APPROVED" and len(rows()) == before)
crm.DAILY_LIMIT = 20
r = client.post(f"/api/drafts/{d6}/send").json()
check("with the normal limit it is sent", r["status"] == "sent" and len(rows()) == before + 1)
print("  default limit: 20 emails per sender per day")

print("\nMock outbox files:", sorted(p.name for p in crm.OUTBOX.glob("*.txt")))
print("\nAll checks passed.")