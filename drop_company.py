import json
import sys
from pathlib import Path

p = Path("data/company_data.json")
data = json.loads(p.read_text(encoding="utf-8"))
name = (sys.argv[1] if len(sys.argv) > 1 else "kissflow").lower()
if data.pop(name, None) is None:
    print(f"'{name}' is not in the data (already removed?)")
else:
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Removed '{name}' from data/company_data.json to simulate a company with no search result. Restore with: python make_data.py")