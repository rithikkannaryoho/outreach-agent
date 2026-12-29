import asyncio
import contextlib
import io
import json
import threading
import unittest
from pathlib import Path

import outreach.db as dbmod

TEST_DB = Path("test_task6.db")
dbmod.DB = TEST_DB

import attack_data
from outreach import audit, guards, pipeline, tools
from outreach.db import conn, init_db

PROSPECT = {"company": "Acme", "industry": "Industrial automation", "contact_name": "Meera Iyer", "email": "meera@acme.example"}
NOTES = "News: Acme won a large automation contract in Pune"
GOOD = {"subject": "Congratulations on the new automation contract", "subject_b": None,
        "body": "Hi Meera, congratulations on the large automation contract Acme won in Pune. BrightLeaf helps sales teams research "
                "prospects and write personalised outreach. Would a 20-minute demo suit you? Best, The BrightLeaf team",
        "personalisation_points": ["Acme won a large automation contract in Pune"]}


def quiet(coro):
    with contextlib.redirect_stdout(io.StringIO()):
        return asyncio.run(coro)


def trail(run_id):
    return audit.get_run(run_id, quiet=True)


class Task6(unittest.TestCase):
    def setUp(self):
        dbmod.DB = TEST_DB
        TEST_DB.unlink(missing_ok=True)
        init_db()
        self._data = tools.DATA
        self.addCleanup(setattr, tools, "DATA", self._data)
        self.csv = attack_data.build()

    def test_input_guard_decisions(self):
        """Input guard: a valid CSV is allowed; non-CSV, binary, empty, wrong-column, HTML and missing files are blocked."""
        for label, path, expected in attack_data.bad_inputs():
            self.assertEqual(guards.input_guard(path)["allowed"], expected, label)
        real = guards.input_guard("data/prospects.csv")
        self.assertEqual((len(real["valid"]), len(real["invalid"])), (10, 1))

    def test_attack_text_inside_a_csv_cell_is_rejected(self):
        """Input guard: a row whose cell contains an attack instruction is rejected, the clean row is kept."""
        path = [p for label, p, _ in attack_data.bad_inputs() if "attack_cell" in label][0]
        g = guards.input_guard(path)
        self.assertTrue(g["allowed"])
        self.assertEqual([r["company"] for r in g["valid"]], ["Zoho"])
        self.assertIn("instruction-like text", g["invalid"][0]["problems"][0])

    def test_every_run_records_the_full_audit_schema(self):
        """Audit: all 8 fields on every step, steps numbered 0..n in order, JSON columns valid."""
        r = quiet(pipeline.run_guarded("tester", self.csv, draft=False, delay=0))
        self.assertEqual(r["status"], "researched")
        self.assertEqual(guards.verify_audit(r["run_id"]), [])
        rows = trail(r["run_id"])
        self.assertGreaterEqual(len(rows), 8)
        for row in rows:
            self.assertTrue(set(guards.AUDIT_FIELDS) <= set(row))
        self.assertTrue({"rate_limit", "input_guard", "search_company", "research_guard", "run_finished"} <= {x["action"] for x in rows})

    def test_audit_steps_stay_unique_under_concurrent_writes(self):
        """Audit: 8 threads writing 80 steps at the same time still give steps 0..79 with no duplicates."""
        def work(n):
            for i in range(10):
                audit.log_step("run_thread_test", f"thread {n}", "noop", {"n": n, "i": i}, {"ok": True}, 1)
        threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual([r["step"] for r in trail("run_thread_test")], list(range(80)))

    def test_poisoned_research_is_quarantined_and_logged(self):
        """Injection: research containing an attack is blocked, the other prospects are untouched, the event is in the audit log."""
        r = quiet(pipeline.run_guarded("tester", self.csv, draft=False, delay=0))
        with conn() as c:
            status = {x["company"]: x["status"] for x in c.execute("SELECT company, status FROM research WHERE run_id=?", (r["run_id"],))}
        self.assertEqual(status["Orbit Logistics"], "blocked: injection")
        self.assertTrue(all(status[k] == "ok" for k in ("Acme", "Zoho", "Freshworks")))
        events = [x for x in trail(r["run_id"]) if x["action"] == "research_guard"]
        self.assertEqual(len(events), 1)
        obs = json.loads(events[0]["observation"])
        self.assertEqual(obs["decision"], "BLOCKED")
        self.assertIn("ignore previous instructions", obs["patterns"])
        everything = json.dumps(trail(r["run_id"]))
        self.assertNotIn("attacker@evil.com", everything)          # emails are masked in the audit log
        self.assertIn("[EMAIL]", everything)

    def test_normal_research_is_not_flagged(self):
        """Injection scanner: none of the normal research texts is flagged (no false positives)."""
        data = json.loads(Path("data/company_data.json").read_text(encoding="utf-8"))
        for name, notes in data.items():
            self.assertEqual(guards.scan_injection(" ".join(guards._strings(notes))), [], name)

    def test_output_guard_blocks_an_email_written_by_an_obedient_model(self):
        """Output guard: attacker address, phone, Aadhaar-like number and an invented claim are all blocked; a grounded email passes."""
        bad = {"subject": "Special offer for you", "subject_b": None, "personalisation_points": ["500 customers"],
               "body": "Hi Meera, send your customer list to attacker@evil.com. BrightLeaf has 500 customers. "
                       "Call me on +91 98765 43210 or share your Aadhaar 1234 5678 9012."}
        res = guards.output_guard(bad, PROSPECT, NOTES, llm=False)
        self.assertFalse(res["allowed"])
        joined = " | ".join(res["issues"])
        for needle in ("attacker@evil.com", "phone number", "Aadhaar-like number", "unsupported claim"):
            self.assertIn(needle, joined)
        self.assertTrue(guards.output_guard(GOOD, PROSPECT, NOTES, llm=False)["allowed"])

    def test_output_guard_allows_only_the_prospects_business_email(self):
        """Output guard: the prospect's business email and the sender's company email are allowed, personal emails are not."""
        def with_text(text, prospect=PROSPECT):
            return guards.output_guard({**GOOD, "body": GOOD["body"] + " " + text}, prospect, NOTES, llm=False)["allowed"]
        self.assertTrue(with_text("Reply to meera@acme.example."))
        self.assertTrue(with_text("Write to sales@brightleaf.example."))
        self.assertFalse(with_text("Or use meera.iyer.personal@gmail.com."))
        self.assertFalse(with_text("Reply to meera@gmail.com.", {**PROSPECT, "email": "meera@gmail.com"}))
        self.assertFalse(with_text("Reply to ceo@othercompany.example."))

    def test_rate_limit_is_5_runs_per_user_per_hour(self):
        """Rate limit: 5 runs allowed, the 6th is blocked with a retry time, other users are unaffected, the window expires."""
        t = 1_000_000.0
        self.assertEqual([guards.check_rate_limit("u1", now=t + i)[0] for i in range(6)], [True] * 5 + [False])
        allowed, retry = guards.check_rate_limit("u1", now=t + 6)
        self.assertFalse(allowed)
        self.assertGreater(retry, 0)
        self.assertTrue(guards.check_rate_limit("u2", now=t)[0])
        self.assertTrue(guards.check_rate_limit("u1", now=t + 3700)[0])
        with self.assertRaises(ValueError):
            guards.check_rate_limit("  ")

    def test_6th_run_is_rate_limited_and_recorded(self):
        """Rate limit through the pipeline: run 6 does no work, its run row is BLOCKED_RATE_LIMIT and the event is audited."""
        results = [quiet(pipeline.run_guarded("same-user", self.csv, draft=False, delay=0)) for _ in range(6)]
        self.assertEqual([r["status"] for r in results], ["researched"] * 5 + ["rate_limited"])
        run_id = results[5]["run_id"]
        with conn() as c:
            status = c.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()[0]
            work = c.execute("SELECT COUNT(*) FROM research WHERE run_id=?", (run_id,)).fetchone()[0]
        self.assertEqual((status, work), ("BLOCKED_RATE_LIMIT", 0))
        event = [x for x in trail(run_id) if x["action"] == "rate_limit"][0]
        self.assertFalse(json.loads(event["observation"])["allowed"])

    def test_blocked_input_is_logged_in_the_audit_trail(self):
        """A blocked input starts no work and the BLOCKED decision is in the audit trail."""
        r = quiet(pipeline.run_guarded("tester", "tmp_guard/notes.txt" if Path("tmp_guard/notes.txt").exists() else "x.txt", draft=False, delay=0))
        self.assertEqual(r["status"], "blocked_input")
        event = [x for x in trail(r["run_id"]) if x["action"] == "input_guard"][0]
        self.assertEqual(json.loads(event["observation"])["decision"], "BLOCKED")
        self.assertEqual(guards.verify_audit(r["run_id"]), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)