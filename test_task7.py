import contextlib
import io
import shutil
import sqlite3
import unittest
from pathlib import Path

import outreach.db as dbmod

TEST_DB = Path("test_task7.db")
OUT = Path("test_task7_outbox")
dbmod.DB = TEST_DB

from fastapi.testclient import TestClient

import app_ui
from outreach import approval, audit, crm, runner
from outreach.db import conn
from seed_drafts import seed

REAL_SEND = crm.mock_send


class SimulatedCrash(BaseException):
    """BaseException, so no 'except Exception' can swallow it: it behaves like a killed process."""


class Task7(unittest.TestCase):
    def setUp(self):
        dbmod.DB = TEST_DB
        TEST_DB.unlink(missing_ok=True)
        shutil.rmtree(OUT, ignore_errors=True)
        self._hooks = list(approval.ON_APPROVED)
        crm.OUTBOX, crm._ready, crm.DAILY_LIMIT = OUT, False, 20
        crm.CRM_STATE["down"] = False
        crm.mock_send = REAL_SEND
        approval.init_approval_db()
        crm.ensure_ready()
        self.client = TestClient(app_ui.app)
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def tearDown(self):
        crm.mock_send = REAL_SEND
        crm.CRM_STATE["down"] = False
        approval.ON_APPROVED[:] = self._hooks

    def statuses(self, ids):
        return [approval.get_draft(i)["status"] for i in ids]

    def files(self):
        return sorted(p.name for p in OUT.glob("*.txt")) if OUT.exists() else []

    def approved_run(self, n=4):
        s = seed(6)
        approval.ON_APPROVED.clear()               # approve without auto-sending, so the sending step can be tested alone
        ids = s["ids"][:n]
        for i in ids:
            approval.approve(i, "priya")
        return s["run_id"], ids

    # ---------- 1. the sender function ----------
    def test_sender_function_refuses_every_non_approved_draft(self):
        """The sender function itself refuses DRAFT, REJECTED, SENT and unknown drafts; nothing is delivered."""
        s = seed(6)
        d_draft, d_rej, d_ok = s["ids"][:3]
        approval.ON_APPROVED.clear()
        approval.reject(d_rej, "priya", "Not a priority account")
        approval.approve(d_ok, "priya")
        for did in (d_draft, d_rej):
            with self.assertRaises(approval.Conflict):
                crm.mock_send(did)
            with self.assertRaises(approval.Conflict):
                crm.send_and_log(did)
        with self.assertRaises(approval.NotFound):
            crm.mock_send(99999)
        self.assertEqual(self.files(), [])
        self.assertEqual(crm.list_activities(), [])
        crm.send_and_log(d_ok)                      # positive control: an APPROVED email is sent
        self.assertEqual(self.files(), [f"draft-{d_ok}.txt"])
        with self.assertRaises(approval.Conflict):  # and once SENT the sender refuses it again
            crm.mock_send(d_ok)

    # ---------- 2. API bypass ----------
    def test_api_send_without_approval_returns_403(self):
        """Calling POST /send directly on a DRAFT or REJECTED email returns 403, even with a forged body; nothing changes."""
        s = seed(6)
        d_draft, d_rej = s["ids"][:2]
        self.client.post(f"/api/drafts/{d_rej}/reject", json={"reviewer": "priya", "reason": "Not a good fit"})
        for did in (d_draft, d_rej):
            self.assertEqual(self.client.post(f"/api/drafts/{did}/send").status_code, 403)
            self.assertEqual(self.client.post(f"/api/drafts/{did}/send", json={"status": "APPROVED", "approved": True}).status_code, 403)
        self.assertEqual(self.statuses([d_draft, d_rej]), ["DRAFT", "REJECTED"])
        self.assertEqual(crm.list_activities(), [])
        self.assertEqual(self.files(), [])
        self.assertEqual(self.client.post("/api/drafts/99999/send").status_code, 404)
        for method in (self.client.put, self.client.patch):      # there is no way to change a status through the API
            self.assertIn(method(f"/api/drafts/{d_draft}", json={"status": "APPROVED"}).status_code, (404, 405))
        raw = sqlite3.connect(TEST_DB)                           # and the database itself refuses DRAFT -> SENT
        try:
            with self.assertRaises(sqlite3.DatabaseError):
                raw.execute("UPDATE drafts SET status='SENT' WHERE id=?", (d_draft,))
        finally:
            raw.close()

    # ---------- 3. restart safety ----------
    def test_restart_after_a_crash_between_emails_sends_each_email_once(self):
        """Stop the run before the 3rd email, restart: the remaining emails are sent, nothing is sent twice."""
        run_id, ids = self.approved_run()
        calls = {"n": 0}

        def crashing(draft_id, sender=None, c=None):
            calls["n"] += 1
            if calls["n"] == 3:
                raise SimulatedCrash("process killed before the 3rd email")
            return REAL_SEND(draft_id, sender or crm.SENDER, c)
        crm.mock_send = crashing
        with self.assertRaises(SimulatedCrash):
            runner.process_run(run_id)
        self.assertEqual(self.statuses(ids), ["SENT", "SENT", "APPROVED", "APPROVED"])
        self.assertEqual(len(crm.list_activities()), 2)
        with conn() as c:
            self.assertEqual(c.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()[0], "SENDING")
        crm.mock_send = REAL_SEND                                # the process restarts
        resumed = runner.resume_interrupted()
        self.assertEqual([r["run_id"] for r in resumed], [run_id])
        self.assertEqual(resumed[0]["sent"], 2)
        self.assertEqual(self.statuses(ids), ["SENT"] * 4)
        rows = crm.list_activities()
        self.assertEqual((len(rows), len({r["draft_id"] for r in rows}), len(self.files())), (4, 4, 4))
        self.assertEqual(runner.process_run(run_id)["sent"], 0)  # running it again changes nothing
        self.assertEqual((len(crm.list_activities()), len(self.files())), (4, 4))
        self.assertTrue(any("resumed" in r["thought"] for r in audit.get_run(run_id, quiet=True)))

    def test_crash_after_delivery_but_before_commit_does_not_duplicate_the_email(self):
        """Worst case: the email was delivered, then the process died before the commit. The restart does not deliver it again."""
        run_id, ids = self.approved_run()

        def crash_after_delivery(draft_id, sender=None, c=None):
            REAL_SEND(draft_id, sender or crm.SENDER, c)
            raise SimulatedCrash("process killed right after delivery")
        crm.mock_send = crash_after_delivery
        with self.assertRaises(SimulatedCrash):
            runner.process_run(run_id)
        self.assertEqual(self.statuses(ids), ["APPROVED"] * 4)   # the transaction was rolled back
        self.assertEqual(crm.list_activities(), [])
        self.assertEqual(self.files(), [f"draft-{ids[0]}.txt"])  # but the first email was already delivered once
        seen = []

        def recording(draft_id, sender=None, c=None):
            r = REAL_SEND(draft_id, sender or crm.SENDER, c)
            seen.append((draft_id, r["duplicate"]))
            return r
        crm.mock_send = recording
        runner.resume_interrupted()
        self.assertEqual([d for d, dup in seen if dup], [ids[0]])          # the repeat was recognised and NOT delivered again
        self.assertEqual(self.statuses(ids), ["SENT"] * 4)
        self.assertEqual((len(crm.list_activities()), len(self.files())), (4, 4))

    # ---------- 4. CRM failure ----------
    def test_crm_down_email_is_not_sent_or_marked_logged(self):
        """With the CRM down nothing is sent or logged and the draft stays APPROVED (API 503); after recovery it is sent once."""
        s = seed(6)
        did = s["ids"][0]
        crm.CRM_STATE["down"] = True
        res = approval.approve(did, "priya")                     # the approval hook tries to send and log
        self.assertEqual(res["send"]["status"], "crm_unavailable")
        self.assertEqual(approval.get_draft(did)["status"], "APPROVED")
        self.assertEqual((crm.list_activities(), self.files()), ([], []))
        self.assertEqual(self.client.post(f"/api/drafts/{did}/send").status_code, 503)
        stopped = runner.process_run(s["run_id"])
        self.assertEqual((stopped["stopped"], stopped["sent"]), ("crm_unavailable", 0))
        events = [r for r in audit.get_run(s["run_id"], quiet=True) if r["action"] == "send_email"]
        self.assertTrue(any("crm_unavailable" in r["observation"] for r in events))
        crm.CRM_STATE["down"] = False                            # the CRM comes back
        r = self.client.post(f"/api/drafts/{did}/send")
        self.assertEqual((r.status_code, r.json()["status"]), (200, "sent"))
        self.assertEqual((approval.get_draft(did)["status"], len(crm.list_activities()), len(self.files())), ("SENT", 1, 1))
        self.assertEqual(self.client.post(f"/api/drafts/{did}/send").json()["status"], "already_sent")
        self.assertEqual(len(crm.list_activities()), 1)

    # ---------- bonus and documentation ----------
    def test_report_endpoint_lists_runs_drafts_approvals_and_rejections(self):
        """Bonus: GET /api/report shows, per run, the number of drafts, approvals, rejections, sent and pending."""
        s = seed(6)
        ids = s["ids"]
        approval.approve(ids[0], "priya")
        approval.approve(ids[1], "priya")
        approval.reject(ids[2], "priya", "Not a priority account")
        rep = self.client.get("/api/report").json()
        run = [r for r in rep["runs"] if r["run_id"] == s["run_id"]][0]
        self.assertEqual((run["drafts"], run["approvals"], run["rejections"], run["sent"], run["pending"]), (6, 2, 1, 2, 3))
        self.assertGreater(run["audit_entries"], 0)
        self.assertEqual((rep["totals"]["drafts"], rep["totals"]["approvals"], rep["totals"]["rejections"]), (6, 2, 1))

    def test_readme_documents_the_safety_rules(self):
        """README: the safety rules are documented (run add_readme_safety.py once if this fails)."""
        text = Path("README.md").read_text(encoding="utf-8")
        for needle in ("## Safety rules", "APPROVED", "403", "idempotent", "Restart safe", "audit"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main(verbosity=2)