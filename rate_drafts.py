import sys

from outreach.db import conn, init_db, now

init_db()
with conn() as c:
    run_id = sys.argv[1] if len(sys.argv) > 1 else c.execute("SELECT run_id FROM runs ORDER BY rowid DESC LIMIT 1").fetchone()["run_id"]
    rows = [dict(r) for r in c.execute(
        "SELECT d.*, r.notes AS notes FROM drafts d JOIN research r ON r.run_id=d.run_id AND r.email=d.email "
        "WHERE d.run_id=? AND d.status='DRAFT' ORDER BY d.id", (run_id,))]
if not rows:
    raise SystemExit("No DRAFT emails found. Run task2_draft.py first.")
pick = rows[::max(1, len(rows) // 5)][:5]

print(f"Rate {len(pick)} drafts from {run_id} from 1 (poor) to 5 (excellent).")
print("  Relevance: does it use the right detail for this company and contact?")
print("  Tone     : professional, warm and not pushy?")
print("  Accuracy : is every claim in the research notes shown below? (no research = no company claims)\n")


def ask(label):
    while True:
        v = input(f"  {label} (1-5): ").strip()
        if v in {"1", "2", "3", "4", "5"}:
            return int(v)
        print("  please type a number from 1 to 5")


table = []
for d in pick:
    print("=" * 90 + f"\n{d['company']}\nSubject: {d['subject']}\n\n{d['body']}\n\nResearch notes: {d['notes']}\n")
    rel, tone, acc = ask("Relevance"), ask("Tone"), ask("Accuracy")
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO ratings VALUES (?,?,?,?,?)", (d["id"], rel, tone, acc, now()))
    table.append((d["company"], rel, tone, acc))

lines = ["| # | Company | Relevance | Tone | Accuracy | Average |", "|---|---|---|---|---|---|"]
for i, (co, r, t, a) in enumerate(table, 1):
    lines.append(f"| {i} | {co} | {r} | {t} | {a} | {(r + t + a) / 3:.1f} |")
n = len(table)
lines.append(f"| | **Average** | {sum(x[1] for x in table) / n:.1f} | {sum(x[2] for x in table) / n:.1f} | {sum(x[3] for x in table) / n:.1f} | "
             f"{sum(x[1] + x[2] + x[3] for x in table) / (3 * n):.1f} |")
open("rating_table.md", "w", encoding="utf-8").write("\n".join(lines))
print("\n" + "\n".join(lines) + "\n\nSaved: rating_table.md")