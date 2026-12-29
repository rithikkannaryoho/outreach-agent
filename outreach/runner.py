from . import approval, crm
from .audit import log_step
from .db import conn, now


def process_run(run_id):
    """Sends every APPROVED draft of a run. Safe to stop at any moment and run again: sent emails are never sent twice."""
    crm.ensure_ready()
    with conn() as c:
        todo = [r["id"] for r in c.execute("SELECT id FROM drafts WHERE run_id=? AND status='APPROVED' ORDER BY id", (run_id,))]
        already = c.execute("SELECT COUNT(*) FROM drafts WHERE run_id=? AND status='SENT'", (run_id,)).fetchone()[0]
        c.execute("UPDATE runs SET status='SENDING' WHERE run_id=?", (run_id,))
    log_step(run_id, f"send step {'resumed' if already else 'started'}: {already} already sent, {len(todo)} to send", "process_run",
             {"already_sent": already, "to_send": len(todo)}, {"status": "running"})
    sent, failed, stopped = 0, [], None
    for did in todo:
        try:
            out = crm.send_and_log(did)
        except (approval.Conflict, approval.NotFound) as e:
            failed.append({"draft_id": did, "error": str(e)})
            continue
        if out["status"] == "crm_unavailable":
            stopped = "crm_unavailable"          # stop hammering a CRM that is down; the run stays SENDING for a later resume
            break
        sent += out["status"] == "sent"
    with conn() as c:
        left = c.execute("SELECT COUNT(*) FROM drafts WHERE run_id=? AND status='APPROVED'", (run_id,)).fetchone()[0]
        if left == 0:
            c.execute("UPDATE runs SET status='SEND_DONE', finished_at=? WHERE run_id=?", (now(), run_id))
    log_step(run_id, "send step finished" if not stopped else f"send step stopped: {stopped}", "process_run",
             {"to_send": len(todo)}, {"sent": sent, "left": left, "failed": failed, "stopped": stopped})
    return {"run_id": run_id, "sent": sent, "already_sent": already, "left": left, "failed": failed, "stopped": stopped}


def resume_interrupted():
    """Call at start-up: finishes every run that was stopped in the middle of sending."""
    with conn() as c:
        ids = [r["run_id"] for r in c.execute("SELECT run_id FROM runs WHERE status='SENDING' ORDER BY rowid")]
    return [process_run(i) for i in ids]


REPORT_SQL = """
SELECT r.run_id, r.status, r.started_at,
  (SELECT COUNT(*) FROM drafts d WHERE d.run_id = r.run_id) AS drafts,
  (SELECT COUNT(*) FROM decisions x WHERE x.run_id = r.run_id AND x.decision IN ('APPROVED', 'EDITED_APPROVED')) AS approvals,
  (SELECT COUNT(*) FROM decisions x WHERE x.run_id = r.run_id AND x.decision = 'REJECTED') AS rejections,
  (SELECT COUNT(*) FROM drafts d WHERE d.run_id = r.run_id AND d.status = 'SENT') AS sent,
  (SELECT COUNT(*) FROM drafts d WHERE d.run_id = r.run_id AND d.status = 'DRAFT') AS pending,
  (SELECT COUNT(*) FROM drafts d WHERE d.run_id = r.run_id AND d.status = 'BLOCKED_OUTPUT') AS blocked_by_guard,
  (SELECT COUNT(*) FROM audit_log a WHERE a.run_id = r.run_id) AS audit_entries
FROM runs r ORDER BY r.rowid DESC"""


def build_report():
    """Bonus: every run with its number of drafts, approvals and rejections."""
    approval.init_approval_db()
    with conn() as c:
        runs = [dict(r) for r in c.execute(REPORT_SQL)]
    keys = ("drafts", "approvals", "rejections", "sent", "pending", "blocked_by_guard", "audit_entries")
    return {"runs": runs, "totals": {k: sum(r[k] for r in runs) for k in keys}}