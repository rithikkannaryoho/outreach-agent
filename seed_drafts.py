import argparse
import json

from outreach.audit import log_step
from outreach.db import conn, init_db, new_run_id, now
from outreach.tools import search_company

SIGN = "\n\nWould a 20-minute demo next week suit you?\n\nBest,\nThe BrightLeaf team"
INTRO = "BrightLeaf helps sales teams research prospects and write personalised outreach, so reps spend more time talking to customers."
SAMPLES = [
    ("Acme", "Meera Iyer", "meera@acme.example", "Industrial automation", "Congratulations on Acme's new automation contract",
     f"Hi Meera,\n\nCongratulations on the large automation contract Acme won in Pune. {INTRO}{SIGN}",
     ["Acme won a large automation contract in Pune"]),
    ("Zoho", "Karthik Raman", "karthik@zoho.example", "Business software", "A quick idea after Zoho's new AI assistant",
     f"Hi Karthik,\n\nI saw that Zoho launched an AI assistant for its CRM. {INTRO}{SIGN}",
     ["Zoho launched an AI assistant for its CRM"]),
    ("Freshworks", "Anita Rao", "anita@freshworks.example", "SaaS", "Helping your growing European sales team",
     f"Hi Anita,\n\nI noticed Freshworks is expanding its sales team in Europe. {INTRO}{SIGN}",
     ["Freshworks is expanding its sales team in Europe"]),
    ("Infosys", "Rohit Menon", "rohit@infosys.example", "IT services", "Supporting Infosys's new cloud practice",
     f"Hi Rohit,\n\nCongratulations on the announcement of Infosys's new cloud practice. {INTRO}{SIGN}",
     ["Infosys announced a new cloud practice"]),
    ("Chargebee", "Suresh Kumar", "suresh@chargebee.example", "Billing software", "Selling usage-based billing faster",
     f"Hi Suresh,\n\nI saw that Chargebee launched usage-based billing. {INTRO}{SIGN}",
     ["Chargebee launched usage-based billing"]),
    ("Razorpay", "Pooja Shah", "pooja@razorpay.example", "Fintech", "A note for Razorpay's enterprise sales team",
     f"Hi Pooja,\n\nI saw that Razorpay hired a new head of enterprise sales. {INTRO}{SIGN}",
     ["Razorpay hired a new head of enterprise sales"]),
]


def seed(count=5):
    init_db()
    run_id = new_run_id()
    ids = []
    for company, contact, email, industry, subject, body, points in SAMPLES[:count]:
        notes = search_company(company)
        found = "error" not in notes
        with conn() as c:
            c.execute("INSERT INTO research (run_id, company, contact_name, email, industry, status, notes, created_at) "
                      "VALUES (?,?,?,?,?,?,?,?)",
                      (run_id, company, contact, email, industry, "ok" if found else "no research", json.dumps(notes), now()))
            cur = c.execute("INSERT INTO drafts (run_id, company, contact_name, email, subject, subject_b, body, personalisation_points, "
                            "status, grounding, tokens, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (run_id, company, contact, email, subject, None, body, json.dumps(points), "DRAFT",
                             json.dumps({"attempts": 1, "issues": [], "verified": True}), 0, now()))
            ids.append(cur.lastrowid)
    with conn() as c:
        c.execute("UPDATE runs SET status='DRAFTED', finished_at=? WHERE run_id=?", (now(), run_id))
    log_step(run_id, "seed sample DRAFT emails for the approval demo", "seed_drafts", {"count": len(ids)}, {"draft_ids": ids})
    return {"run_id": run_id, "ids": ids}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=5)
    out = seed(min(max(ap.parse_args().count, 1), len(SAMPLES)))
    print(f"Seeded {len(out['ids'])} DRAFT emails in {out['run_id']}: ids {out['ids']}")