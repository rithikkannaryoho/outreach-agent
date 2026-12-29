import csv
import re
from pathlib import Path

REQUIRED = ["company", "contact_name", "email", "industry", "size"]
EMAIL_RX = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def load_prospects(path="data/prospects.csv"):
    """Returns (valid_rows, invalid_rows). Invalid rows are reported with their line number and the reasons."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"prospect file not found: {path}")
    valid, invalid, seen = [], [], set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        absent = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
        if absent:
            raise ValueError(f"the CSV is missing required columns: {absent}")
        for line, row in enumerate(reader, start=2):               # line 1 is the header
            clean = {k: (row.get(k) or "").strip() for k in REQUIRED}
            problems = [f"{k} is empty" for k in REQUIRED if not clean[k]]
            if clean["email"]:
                if not EMAIL_RX.fullmatch(clean["email"]):
                    problems.append(f"invalid email '{clean['email']}'")
                elif clean["email"].lower() in seen:
                    problems.append("duplicate email")
            if clean["size"] and not (clean["size"].isdigit() and int(clean["size"]) > 0):
                problems.append(f"size must be a positive whole number, got '{clean['size']}'")
            if problems:
                invalid.append({"line": line, "row": clean, "problems": problems})
                continue
            seen.add(clean["email"].lower())
            clean["size"] = int(clean["size"])
            valid.append(clean)
    return valid, invalid