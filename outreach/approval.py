import json

from .audit import log_step
from .db import conn, init_db, now

STATES = ("DRAFT", "APPROVED", "REJECTED", "SENT")
ON_APPROVED = []          # Task 5 registers the mock sender here


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


class Invalid(Exception):
    pass


def init_approval_db():
    init_db()
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, draft_id INTEGER NOT NULL, run_id TEXT, decision TEXT NOT NULL,
            reviewer TEXT NOT NULL, reason TEXT, original_subject TEXT, original_body TEXT,
            final_subject TEXT, final_body TEXT, decided_at TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS sm_sent_insert BEFORE INSERT ON drafts WHEN NEW.status = 'SENT'
            BEGIN SELECT RAISE(ABORT, 'state machine: a draft cannot be created as SENT'); END;
        CREATE TRIGGER IF NOT EXISTS sm_sent_update BEFORE UPDATE OF status ON drafts
            WHEN NEW.status = 'SENT' AND OLD.status <> 'APPROVED'
            BEGIN SELECT RAISE(ABORT, 'state machine: a draft can only become SENT from APPROVED'); END;
        CREATE TRIGGER IF NOT EXISTS sm_decide_update BEFORE UPDATE OF status ON drafts
            WHEN NEW.status IN ('APPROVED', 'REJECTED') AND OLD.status <> 'DRAFT'
            BEGIN SELECT RAISE(ABORT, 'state machine: only a DRAFT can be approved or rejected'); END;
        CREATE TRIGGER IF NOT EXISTS sm_final_update BEFORE UPDATE OF status ON drafts
            WHEN OLD.status IN ('REJECTED', 'SENT') AND NEW.status <> OLD.status
            BEGIN SELECT RAISE(ABORT, 'state machine: REJECTED and SENT are final'); END;
        """)


def _summary(status, notes_json):
    none = "No research available for this company."
    if status != "ok" or not notes_json:
        return none
    try:
        n = json.loads(notes_json)
    except json.JSONDecodeError:
        return none
    parts = [f"{label}: " + "; ".join(n[key]) for key, label in
             (("news", "News"), ("products", "Products"), ("pain_points", "Pain points")) if n.get(key)]
    return " | ".join(parts) or none


def _fetch(where="", params=()):
    with conn() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT d.id, d.run_id, d.company, d.contact_name, d.email, d.subject, d.subject_b, d.body, "
            "d.personalisation_points, d.status, d.created_at, r.status AS research_status, r.notes AS research_notes "
            "FROM drafts d LEFT JOIN research r ON r.run_id = d.run_id AND r.email = d.email " + where + " ORDER BY d.id", params)]
        for d in rows:
            d["history"] = [dict(h) for h in c.execute(
                "SELECT decision, reviewer, reason, decided_at FROM decisions WHERE draft_id=? ORDER BY id", (d["id"],))]
    for d in rows:
        d["research_summary"] = _summary(d.pop("research_status"), d.pop("research_notes"))
        d["personalisation_points"] = json.loads(d["personalisation_points"]) if d["personalisation_points"] else []
    return rows


def list_drafts(status="DRAFT"):
    status = (status or "DRAFT").upper()
    if status == "ALL":
        return _fetch()
    if status not in STATES:
        raise Invalid(f"status must be one of {list(STATES)} or ALL")
    return _fetch("WHERE d.status = ?", (status,))


def get_draft(draft_id):
    rows = _fetch("WHERE d.id = ?", (draft_id,))
    return rows[0] if rows else None


def counts():
    with conn() as c:
        rows = c.execute("SELECT status, COUNT(*) AS n FROM drafts GROUP BY status").fetchall()
    out = {s: 0 for s in STATES}
    for r in rows:
        out[r["status"]] = r["n"]
    out["ALL"] = sum(r["n"] for r in rows)
    return out


def _reviewer(name):
    name = (name or "").strip()
    if not 2 <= len(name) <= 60:
        raise Invalid("reviewer name is required (2 to 60 characters)")
    return name


def approve(draft_id, reviewer, subject=None, body=None):
    """Approve as written, or edit and approve. Atomic: only a DRAFT can be approved, and only once."""
    reviewer = _reviewer(reviewer)
    with conn() as c:
        c.execute("BEGIN IMMEDIATE")
        d = c.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if d is None:
            raise NotFound(f"draft {draft_id} not found")
        if d["status"] != "DRAFT":
            raise Conflict(f"draft {draft_id} is {d['status']}; only a DRAFT can be approved")
        new_subject = d["subject"] if subject is None else subject.strip()
        new_body = d["body"] if body is None else body.strip()
        if not 5 <= len(new_subject) <= 90:
            raise Invalid("subject must be 5 to 90 characters")
        if not 40 <= len(new_body) <= 1800:
            raise Invalid("body must be 40 to 1800 characters")
        edited = (new_subject, new_body) != (d["subject"], d["body"])
        c.execute("UPDATE drafts SET status='APPROVED', subject=?, body=? WHERE id=? AND status='DRAFT'",
                  (new_subject, new_body, draft_id))
        c.execute("INSERT INTO decisions (draft_id, run_id, decision, reviewer, reason, original_subject, original_body, "
                  "final_subject, final_body, decided_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (draft_id, d["run_id"], "EDITED_APPROVED" if edited else "APPROVED", reviewer,
                   "Approved after reviewer edits" if edited else "Approved as drafted",
                   d["subject"], d["body"], new_subject, new_body, now()))
    log_step(d["run_id"], f"{reviewer} {'edited and approved' if edited else 'approved'} the draft for {d['company']}",
             "approve_draft", {"draft_id": draft_id, "reviewer": reviewer, "edited": edited}, {"status": "APPROVED"})
    send = None
    for hook in list(ON_APPROVED):
        send = hook(draft_id)
    return {"draft": get_draft(draft_id), "edited": edited, "send": send}


def reject(draft_id, reviewer, reason):
    reviewer = _reviewer(reviewer)
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise Invalid("a reason is required to reject an email (at least 3 characters)")
    with conn() as c:
        c.execute("BEGIN IMMEDIATE")
        d = c.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if d is None:
            raise NotFound(f"draft {draft_id} not found")
        if d["status"] != "DRAFT":
            raise Conflict(f"draft {draft_id} is {d['status']}; only a DRAFT can be rejected")
        c.execute("UPDATE drafts SET status='REJECTED' WHERE id=? AND status='DRAFT'", (draft_id,))
        c.execute("INSERT INTO decisions (draft_id, run_id, decision, reviewer, reason, original_subject, original_body, "
                  "final_subject, final_body, decided_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (draft_id, d["run_id"], "REJECTED", reviewer, reason, d["subject"], d["body"], d["subject"], d["body"], now()))
    log_step(d["run_id"], f"{reviewer} rejected the draft for {d['company']}", "reject_draft",
             {"draft_id": draft_id, "reviewer": reviewer}, {"status": "REJECTED", "reason": reason})
    return {"draft": get_draft(draft_id), "send": None}


def set_sent(c, draft_id):
    """The ONLY code path to SENT. It runs inside the caller's transaction and refuses anything that is not APPROVED."""
    n = c.execute("UPDATE drafts SET status='SENT' WHERE id=? AND status='APPROVED'", (draft_id,)).rowcount
    if n != 1:
        row = c.execute("SELECT status FROM drafts WHERE id=?", (draft_id,)).fetchone()
        raise Conflict(f"draft {draft_id} is {row['status'] if row else 'missing'}; only an APPROVED email can be SENT")