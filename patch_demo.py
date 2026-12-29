from pathlib import Path

p = Path("demo_task6.py")
t = p.read_text(encoding="utf-8")
old = "if not problems else problems))"
new = 'if not problems else "PROBLEMS: " + "; ".join(problems)))'
if old in t:
    p.write_text(t.replace(old, new), encoding="utf-8")
    print("demo_task6.py fixed")
else:
    print("pattern not found (already fixed?)")