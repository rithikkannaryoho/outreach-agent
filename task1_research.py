import asyncio

from outreach.audit import get_run
from outreach.db import conn
from outreach.research import run_research

print("######################### TASK 1: RESEARCH STEP #########################\n")
res = asyncio.run(run_research())

with conn() as c:
    rows = c.execute("SELECT company, status FROM research WHERE run_id=? ORDER BY id", (res["run_id"],)).fetchall()
print("\nResearch rows stored in the database (linked to the run id):")
for r in rows:
    print(f"  {res['run_id']} | {r['company']:<16} | {r['status']}")
get_run(res["run_id"])