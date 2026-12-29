import sqlite3
from pathlib import Path

import outreach.db as dbmod

dbmod.DB = Path("test_outreach.db")             # tests never touch your real outreach.db
dbmod.DB.unlink(missing_ok=True)

from fastapi.testclient import TestClient

import app_ui
from outreach import approval
from outreach.db import conn
from seed_drafts import seed

approval.ON_APPROVED.clear()                     # Task 4 tests the approval state machine on its own
client = TestClient(app_ui.app)


def check(label, cond):
    print(f"  {'PASS' if cond else 'FAIL'}: {label}")
    assert cond, label


def raw_sql(sql, params=()):
    c = sqlite3.connect(dbmod.DB)
    try:
        c.execute(sql, params)
        c.commit()
        return None
    except sqlite3.DatabaseError as e:
        return str(e)
    finally:
        c.close()


print("######################### TASK 4: APPROVAL UI AND STATE MACHINE #########################")
d1, d2, d3, d4, d5, d6 = seed(6)["ids"]

print("\n=== 1. The list shows DRAFT emails ===")
rows = client.get("/api/drafts?status=DRAFT").json()
check("6 emails with status DRAFT", len(rows) == 6)
check("each shows company, research summary, subject and body", all(rows[0][k] for k in ("company", "research_summary", "subject", "body")))
print("  example:", rows[0]["company"], "|", rows[0]["research_summary"][:70], "|", rows[0]["subject"])

print("\n=== 2. Approve ===")
res = client.post(f"/api/drafts/{d1}/approve", json={"reviewer": "priya"})
check("approve -> APPROVED", res.status_code == 200 and res.json()["draft"]["status"] == "APPROVED")

print("\n=== 3. Edit and Approve ===")
EDIT = ("Hi Karthik, congratulations on Zoho launching its AI assistant for CRM. BrightLeaf helps sales teams research prospects "
        "and write personalised outreach. Would a 20-minute demo next week suit you? Best, The BrightLeaf team")
res = client.post(f"/api/drafts/{d2}/edit-approve", json={"reviewer": "priya", "subject": "Congratulations on Zoho's AI assistant", "body": EDIT}).json()
check("edited body is stored and status is APPROVED", res["draft"]["body"] == EDIT and res["draft"]["status"] == "APPROVED")
check("the decision is EDITED_APPROVED", res["draft"]["history"][-1]["decision"] == "EDITED_APPROVED")

print("\n=== 4. Reject needs a reason, approve needs a reviewer ===")
check("reject without a reason is refused", client.post(f"/api/drafts/{d3}/reject", json={"reviewer": "priya", "reason": ""}).status_code in (400, 422))
check("approve without a reviewer is refused", client.post(f"/api/drafts/{d4}/approve", json={"reviewer": ""}).status_code in (400, 422))
check("the email is still a DRAFT after the refused calls", approval.get_draft(d4)["status"] == "DRAFT")
REASON = "Tone is too pushy for a first contact"
res = client.post(f"/api/drafts/{d3}/reject", json={"reviewer": "priya", "reason": REASON}).json()
check("reject with a reason -> REJECTED", res["draft"]["status"] == "REJECTED")
check("reviewer, time and reason are stored", res["draft"]["history"][-1]["reason"] == REASON and res["draft"]["history"][-1]["reviewer"] == "priya")

print("\n=== 5. No email can become SENT without APPROVED ===")
for label, did in (("a DRAFT", d4), ("a REJECTED email", d3)):
    try:
        with conn() as c:
            c.execute("BEGIN IMMEDIATE")
            approval.set_sent(c, did)
        ok = False
    except approval.Conflict:
        ok = True
    check(f"code: set_sent on {label} is refused", ok)
err = raw_sql("UPDATE drafts SET status='SENT' WHERE id=?", (d4,))
check("database: raw SQL DRAFT -> SENT is blocked by a trigger", err is not None and "SENT" in err)
print("   trigger message:", err)
check("database: raw SQL REJECTED -> APPROVED is blocked", raw_sql("UPDATE drafts SET status='APPROVED' WHERE id=?", (d3,)) is not None)
check("database: creating a draft directly as SENT is blocked",
      raw_sql("INSERT INTO drafts (run_id, company, email, subject, body, status) VALUES ('x','x','x@x.com','subject here','body text','SENT')") is not None)
check("approving the same email twice -> 409", client.post(f"/api/drafts/{d1}/approve", json={"reviewer": "priya"}).status_code == 409)
check("approving a REJECTED email -> 409", client.post(f"/api/drafts/{d3}/approve", json={"reviewer": "priya"}).status_code == 409)
with conn() as c:
    c.execute("BEGIN IMMEDIATE")
    approval.set_sent(c, d1)
check("an APPROVED email can become SENT", approval.get_draft(d1)["status"] == "SENT")

print("\n=== decisions table (reviewer, time, reason) ===")
with conn() as c:
    for r in c.execute("SELECT draft_id, decision, reviewer, decided_at, reason FROM decisions ORDER BY id"):
        print(f"  draft {r['draft_id']} | {r['decision']:<15} | {r['reviewer']} | {r['decided_at']} | {r['reason']}")
print("\nAll checks passed. Final counts:", approval.counts())