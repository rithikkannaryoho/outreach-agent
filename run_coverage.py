import json
import subprocess
import sys
from pathlib import Path

INCLUDE = ",".join(f"outreach/{m}.py" for m in ("guards", "approval", "crm", "prospects", "risk", "audit"))
TARGET = 80.0


def cov(*args, capture=False):
    return subprocess.run([sys.executable, "-m", "coverage", *args], capture_output=capture, text=True)


cov("erase")
print("Running all tests under coverage...\n")
r = cov("run", "--source=outreach", "-m", "unittest", "test_task6", "test_task7", "test_task8")
if r.returncode != 0:
    raise SystemExit("\nSome tests failed. Fix them first: coverage only means something when the tests pass.")
rep = cov("report", "-m", f"--include={INCLUDE}", capture=True)
print("\n" + rep.stdout)
cov("json", f"--include={INCLUDE}", "-o", "coverage.json", capture=True)
cov("html", f"--include={INCLUDE}", "-d", "htmlcov", capture=True)
total = json.load(open("coverage.json"))["totals"]["percent_covered"]
line = f"Safety-related code coverage: {total:.1f}% (target {TARGET:.0f}%) -> " + ("TARGET MET" if total >= TARGET else "BELOW TARGET")
Path("coverage_report.txt").write_text(rep.stdout + "\n" + line + "\n", encoding="utf-8")
print(line + "\nSaved: coverage_report.txt (full HTML report in htmlcov/index.html)")
sys.exit(0 if total >= TARGET else 1)