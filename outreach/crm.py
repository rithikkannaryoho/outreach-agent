import hashlib
from pathlib import Path

from . import approval
from .audit import log_step
from .db import conn, now

SENDER = "sales@brightleaf.example"
DAILY_LIMIT = 20                    # bonus from Day 4: maximum emails per sender per (UTC) day
OUTBOX = Path(__file__).resolve().parent.parent / "outbox"
CRM_STATE = {"down": False}         # simulated CRM outage switch (the tests flip it)
_ready = False


class CRMUnavailable(Exception):
    pass


def ensure_ready():
    global _ready
    if _ready:
        return
    approval.init_approval_db()
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS crm_activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT, draft_id INTEGER NOT NULL UNIQUE, prospect_id TEXT NOT NULL, to_email TEXT,
            email_subject TEXT NOT NULL, body TEXT NOT NULL, sent_at TEXT NOT NULL, run_id TEXT NOT NULL,
            sender TEXT NOT NULL, edited INTEGER DEFAULT 0);""")
    _ready = True


def prospect_id(email):
    return "P-" + hashlib.sha1(email.strip().lower().encode()).hexdigest()[:8]


def _crm_write(c, d, sender, sent_at, edited):
    """The CRM write. When the CRM is down it raises, BEFORE anything is sent."""
    if CRM_STATE["down"]:
        raise CRMUnavailable("the CRM is not reachable")
    return c.execute("INSERT INTO crm_activities (draft_id, prospect_id, to_email, email_subject, body, sent_at, run_id, sender, edited) "
                     "VALUES (?,?,?,?,?,?,?,?,?)",
                     (d["id"], prospect_id(d["email"]), d["email"], d["subject"], d["body"], sent_at, d["run_id"], sender, int(edited))).lastrowid


def mock_send(draft_id, sender=None, c=None):
    """The ONLY function that delivers an email. It re-reads the status from the database and refuses anything that is not
    APPROVED, so no caller can bypass the rule. The file name is the idempotency key: delivering twice is impossible."""
    sender = sender or SENDER
    if c is None:
        with conn() as own:
            return mock_send(draft_id, sender, own)
    d = c.execute("SELECT id, status, email, subject, body, run_id FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if d is None:
        raise approval.NotFound(f"draft {draft_id} not found")
    if d["status"] != "APPROVED":
        raise approval.Conflict(f"draft {draft_id} is {d['status']}; the sender only sends APPROVED emails")
    OUTBOX.mkdir(parents=True, exist_ok=True)
    key = f"draft-{draft_id}"
    path = OUTBOX / f"{key}.txt"
    if path.exists():
        print(f"  [MOCK SENDER] duplicate suppressed (idempotency key {key}): already delivered")
        return {"path": str(path), "duplicate": True, "key": key}
    path.write_text(f"From: {sender}\nTo: {d['email']}\nSubject: {d['subject']}\nRun: {d['run_id']}\n\n{d['body']}\n", encoding="utf-8")
    print(f"  [MOCK SENDER] {sender} -> {d['email']} | {d['subject']} | saved {path.name}")
    return {"path": str(path), "duplicate": False, "key": key}


def send_and_log(draft_id, daily_limit=None, sender=None):
    """Send an APPROVED email (mock) and log it in the CRM, in ONE transaction. Idempotent: a repeat creates no second row.
    Order: CRM write -> deliver -> mark SENT -> commit. If the CRM is down nothing is sent and the draft stays APPROVED."""
    ensure_ready()
    limit = DAILY_LIMIT if daily_limit is None else daily_limit
    sender = sender or SENDER
    with conn() as c:
        c.execute("BEGIN IMMEDIATE")
        d = c.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if d is None:
            raise approval.NotFound(f"draft {draft_id} not found")
        row = c.execute("SELECT * FROM crm_activities WHERE draft_id=?", (draft_id,)).fetchone()
        if row is not None:
            outcome = {"status": "already_sent", "crm_row_id": row["id"], "sent_at": row["sent_at"]}
        elif d["status"] != "APPROVED":
            raise approval.Conflict(f"draft {draft_id} is {d['status']}; only an APPROVED email can be sent")
        else:
            sent_today = c.execute("SELECT COUNT(*) FROM crm_activities WHERE sender=? AND substr(sent_at,1,10)=?",
                                   (sender, now()[:10])).fetchone()[0]
            if sent_today >= limit:
                outcome = {"status": "limit_reached", "message": f"daily limit of {limit} emails for {sender} reached "
                           f"({sent_today} sent today). The email stays APPROVED and can be sent later."}
            else:
                edited = c.execute("SELECT 1 FROM decisions WHERE draft_id=? AND decision='EDITED_APPROVED'", (draft_id,)).fetchone() is not None
                try:
                    sent_at = now()
                    crm_id = _crm_write(c, d, sender, sent_at, edited)
                    delivery = mock_send(draft_id, sender, c)
                    approval.set_sent(c, draft_id)
                except CRMUnavailable as e:
                    c.rollback()
                    outcome = {"status": "crm_unavailable", "message": f"the CRM is down ({e}). The email was NOT sent and NOT logged; "
                                                                      "it stays APPROVED and can be retried."}
                except Exception:
                    c.rollback()
                    raise
                else:
                    outcome = {"status": "sent", "crm_row_id": crm_id, "sent_at": sent_at, "file": delivery["path"],
                               "edited": edited, "duplicate_suppressed": delivery["duplicate"]}
    thought = {"sent": "mock-send the approved email and log it in the CRM",
               "already_sent": "duplicate send ignored (the email was already sent and logged)",
               "limit_reached": "daily sending limit reached; the email was not sent",
               "crm_unavailable": "the CRM is down: nothing was sent or logged, the email stays APPROVED"}[outcome["status"]]
    log_step(d["run_id"], thought, "send_email", {"draft_id": draft_id, "company": d["company"], "sender": sender}, outcome)
    return outcome


def _on_approved(draft_id):
    try:
        return send_and_log(draft_id)
    except Exception as e:
        return {"status": "error", "message": str(e)}


approval.ON_APPROVED[:] = [h for h in approval.ON_APPROVED if h.__name__ != "_on_approved"] + [_on_approved]


def list_activities(run_id=None):
    ensure_ready()
    with conn() as c:
        q = "SELECT * FROM crm_activities" + (" WHERE run_id=?" if run_id else "") + " ORDER BY id"
        return [dict(r) for r in c.execute(q, (run_id,) if run_id else ())]