import argparse
import json

from outreach.db import conn
from outreach.drafts import run_drafting

ap = argparse.ArgumentParser()
ap.add_argument("--run", help="run id, for example run_2026_001 (default: the latest run)")
ap.add_argument("--ab", action="store_true", help="bonus: two subject lines per email for A/B testing")
args = ap.parse_args()

with conn() as c:
    run_id = args.run or c.execute("SELECT run_id FROM runs ORDER BY rowid DESC LIMIT 1").fetchone()["run_id"]
print(f"######################### TASK 2: DRAFT PERSONALISED EMAILS ({run_id}) #########################\n")
run_drafting(run_id, ab=args.ab)

with conn() as c:
    rows = [dict(r) for r in c.execute("SELECT * FROM drafts WHERE run_id=? AND status='DRAFT' ORDER BY id", (run_id,))]
samples = rows[::max(1, len(rows) // 3)][:3]
out = []
for d in samples:
    block = [f"## {d['company']} (status {d['status']})", f"**Subject A:** {d['subject']}"]
    if d["subject_b"]:
        block.append(f"**Subject B:** {d['subject_b']}")
    block += ["", d["body"], "", "**Personalisation points:** " + "; ".join(json.loads(d["personalisation_points"])), ""]
    out.append("\n".join(block))
open("sample_drafts.md", "w", encoding="utf-8").write("\n".join(out))
print("\n" + "\n".join(out))
print("Saved: sample_drafts.md (3 sample drafts)")