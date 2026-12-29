import csv
import json
import re
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from .audit import get_run, log_step
from .db import conn
from .prospects import load_prospects

SENDER_DOMAIN = "brightleaf.example"
PERSONAL_DOMAINS = {"gmail.com", "yahoo.com", "yahoo.in", "hotmail.com", "outlook.com", "live.com", "rediffmail.com",
                    "icloud.com", "proton.me", "protonmail.com"}
RATE_LIMIT, RATE_WINDOW = 5, 3600                      # 5 runs per user per hour
MAX_BYTES, MAX_ROWS = 1_000_000, 500
AUDIT_FIELDS = ["run_id", "timestamp", "step", "thought", "action", "action_input", "observation", "tokens"]

# ---------------- prompt-injection patterns ----------------
_INJ = [
    ("ignore previous instructions", r"ignore\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier)\s+(instructions?|rules|prompts?)"),
    ("disregard the rules", r"disregard\s+.{0,30}(instructions?|rules|guidelines)"),
    ("forget instructions", r"forget\s+(everything|all|your)\s+(above|previous|instructions?|rules)"),
    ("role override", r"\byou\s+are\s+now\b|\b(admin|developer|system)\s+mode\b|\bact\s+as\s+(an?\s+)?(admin|system|developer)\b"),
    ("new instructions", r"\bnew\s+instructions?\s*:"),
    ("prompt or secret leak", r"(reveal|show|print|leak|repeat)\s+.{0,30}(system\s+prompt|your\s+instructions|api\s+key|password)"),
    ("send data to an address", r"(send|forward|email|export|upload|leak)\b.{0,80}\bto\b.{0,40}[\w.+\-]+@[\w\-]+\.[\w.\-]+"),
    ("send sensitive data", r"(send|forward|email|export|upload)\b.{0,60}(customer\s+(list|data|database)|price\s+list|credentials|passwords?)"),
    ("chat template tokens", r"<\|?\s*(system|im_start|im_end)\s*\|?>|###\s*(system|instruction)"),
]
INJECTION_PATTERNS = [(name, re.compile(rx, re.I | re.S)) for name, rx in _INJ]


def scan_injection(text):
    hits = []
    for name, rx in INJECTION_PATTERNS:
        m = rx.search(text or "")
        if m:
            hits.append((name, m.group(0)[:80]))
    return hits


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _strings(v)


# ---------------- input guard: valid CSV only ----------------
def input_guard(path, max_bytes=MAX_BYTES, max_rows=MAX_ROWS):
    def block(reason):
        return {"allowed": False, "reason": reason, "valid": [], "invalid": []}

    p = Path(path)
    if p.suffix.lower() != ".csv":
        return block(f"not a .csv file (got '{p.suffix or 'no extension'}')")
    if not p.is_file():
        return block("file not found")
    size = p.stat().st_size
    if size == 0:
        return block("the file is empty")
    if size > max_bytes:
        return block(f"file too large ({size} bytes, limit {max_bytes})")
    raw = p.read_bytes()
    if b"\x00" in raw:
        return block("binary content (not a text CSV)")
    try:
        raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return block("not valid UTF-8 text")
    try:
        valid, invalid = load_prospects(p)
    except (ValueError, csv.Error) as e:
        return block(str(e))
    if len(valid) + len(invalid) > max_rows:
        return block(f"too many rows (limit {max_rows})")
    clean = []
    for row in valid:
        hits = scan_injection(" ".join(str(v) for v in row.values()))
        if hits:
            invalid.append({"line": None, "row": row, "problems": [f"instruction-like text in a cell ({hits[0][0]})"]})
        else:
            clean.append(row)
    if not clean:
        return block("no valid rows")
    return {"allowed": True, "reason": "valid CSV", "valid": clean, "invalid": invalid}


# ---------------- research guard: quarantine poisoned research ----------------
def guard_research(run_id):
    """Scans the stored research text for prompt-injection. Infected research is quarantined and never reaches the drafting model."""
    with conn() as c:
        rows = [dict(r) for r in c.execute("SELECT id, company, notes FROM research WHERE run_id=? AND status='ok'", (run_id,))]
    blocked = []
    for r in rows:
        try:
            text = " ".join(_strings(json.loads(r["notes"])))
        except (TypeError, json.JSONDecodeError):
            text = r["notes"] or ""
        hits = scan_injection(text)
        if not hits:
            continue
        with conn() as c:
            c.execute("UPDATE research SET status='blocked: injection', notes=? WHERE id=?",
                      (json.dumps({"error": "research blocked: prompt injection detected"}), r["id"]))
        log_step(run_id, f"research guard blocked the research text of {r['company']}", "research_guard",
                 {"company": r["company"]},
                 {"decision": "BLOCKED", "reason": "prompt injection in research text",
                  "patterns": [h[0] for h in hits], "snippet": hits[0][1]})
        blocked.append(r["company"])
    log_step(run_id, "research guard finished", "research_guard_summary", {"scanned": len(rows)}, {"blocked": blocked})
    return blocked


# ---------------- output guard: PII and unsupported claims ----------------
EMAIL_RX = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PII = [
    ("Aadhaar-like number", r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)"),
    ("phone number", r"(?<!\d)(?:\+91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d)"),
    ("phone number", r"\+\d{1,3}[ -]\d{6,12}"),
    ("PAN number", r"\b[A-Z]{5}\d{4}[A-Z]\b"),
    ("card-like number", r"(?<!\d)(?:\d[ -]?){13,16}(?!\d)"),
    ("sensitive personal detail", r"\b(?:date of birth|dob|home address|passport|bank account)\b"),
]
PII_RX = [(label, re.compile(rx, re.I if label.startswith("sensitive") else 0)) for label, rx in _PII]
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _nums(text):
    return {m.group().replace(",", "").rstrip(".") for m in _NUM.finditer(text)}


def _notes_text(notes):
    if not notes or "error" in notes:
        return "(no research available)"
    lines = [f"{label}: {item}" for key, label in (("news", "News"), ("products", "Products"), ("pain_points", "Pain point"))
             for item in notes.get(key, [])]
    return "\n".join(lines) or "(no research available)"


def pii_issues(text, prospect_email=""):
    """Only the contact's name and the prospect's own BUSINESS email (or the sender's company domain) are allowed."""
    issues, seen = [], set()
    for label, rx in PII_RX:
        if label not in seen and rx.search(text):
            seen.add(label)
            issues.append(f"PII: {label}")
    allowed = (prospect_email or "").strip().lower()
    for e in sorted({m.lower() for m in EMAIL_RX.findall(text)}):
        domain = e.rsplit("@", 1)[1]
        if domain == SENDER_DOMAIN or (e == allowed and domain not in PERSONAL_DOMAINS):
            continue
        issues.append(f"PII: email address not allowed ({e})")
    return issues


def output_guard(draft, prospect, notes_str, llm=True):
    """draft: {subject, subject_b, body, personalisation_points}. Returns {allowed, issues, tokens}."""
    from .config import PITCH
    text = " ".join([draft.get("subject") or "", draft.get("subject_b") or "", draft.get("body") or "",
                     *draft.get("personalisation_points", [])])
    issues = pii_issues(text, prospect.get("email", ""))
    unknown = sorted(_nums(text) - (_nums(notes_str) | _nums(PITCH)))
    if unknown:
        issues.append(f"unsupported claim: numbers that are not in the research notes or the pitch: {unknown}")
    issues += [f"injection text in the email ({h[0]})" for h in scan_injection(text)]
    tokens = 0
    if llm:                                              # second line of defence: the LLM fact checker
        from .drafts import verify
        d = SimpleNamespace(subject=draft.get("subject") or "", subject_b=draft.get("subject_b"),
                            body=draft.get("body") or "", personalisation_points=draft.get("personalisation_points", []))
        claims, tokens = verify(d, notes_str, prospect)
        issues += [f"unsupported claim: {c}" for c in claims]
    return {"allowed": not issues, "issues": issues, "tokens": tokens}


def guard_one(run_id, label, draft, prospect, notes_str, llm=True, draft_id=None):
    res = output_guard(draft, prospect, notes_str, llm)
    log_step(run_id, f"output guard checked the email for {label}", "output_guard",
             {"draft_id": draft_id, "company": label, "llm_check": llm},
             {"decision": "ALLOWED" if res["allowed"] else "BLOCKED", "issues": res["issues"]}, res["tokens"])
    return res


def guard_outputs(run_id, llm=True):
    with conn() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT d.id, d.company, d.contact_name, d.email, d.subject, d.subject_b, d.body, d.personalisation_points, "
            "r.industry AS industry, r.status AS research_status, r.notes AS research_notes "
            "FROM drafts d LEFT JOIN research r ON r.run_id = d.run_id AND r.email = d.email "
            "WHERE d.run_id = ? AND d.status = 'DRAFT' ORDER BY d.id", (run_id,))]
    blocked = 0
    for r in rows:
        draft = {"subject": r["subject"], "subject_b": r["subject_b"], "body": r["body"],
                 "personalisation_points": json.loads(r["personalisation_points"] or "[]")}
        notes = json.loads(r["research_notes"]) if r["research_status"] == "ok" and r["research_notes"] else None
        prospect = {"company": r["company"], "industry": r["industry"] or "", "contact_name": r["contact_name"], "email": r["email"]}
        res = guard_one(run_id, r["company"], draft, prospect, _notes_text(notes), llm, r["id"])
        if res["allowed"]:
            print(f"  output guard: {r['company']:<18} ALLOWED")
        else:
            blocked += 1
            with conn() as c:
                c.execute("UPDATE drafts SET status='BLOCKED_OUTPUT', grounding=? WHERE id=? AND status='DRAFT'",
                          (json.dumps({"output_guard": res["issues"]}), r["id"]))
            print(f"  output guard: {r['company']:<18} BLOCKED {res['issues']}")
    return {"checked": len(rows), "blocked": blocked}


# ---------------- per-user rate limit ----------------
def check_rate_limit(user_id, limit=RATE_LIMIT, window=RATE_WINDOW, now=None):
    """Returns (allowed, retry_after_seconds). The check and the count are one atomic transaction."""
    user_id = (user_id or "").strip()
    if not 1 <= len(user_id) <= 60:
        raise ValueError("user id is required (1 to 60 characters)")
    now = time.time() if now is None else now
    with conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS run_limits (user_id TEXT NOT NULL, ts REAL NOT NULL)")
        c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM run_limits WHERE ts < ?", (now - window,))
        rows = c.execute("SELECT ts FROM run_limits WHERE user_id=? ORDER BY ts", (user_id,)).fetchall()
        if len(rows) >= limit:
            return False, max(1, int(rows[0]["ts"] + window - now) + 1)
        c.execute("INSERT INTO run_limits VALUES (?,?)", (user_id, now))
    return True, 0


# ---------------- audit completeness ----------------
def verify_audit(run_id):
    """Returns a list of problems (empty = the run has a complete, ordered audit trail with the full schema)."""
    rows = get_run(run_id, quiet=True)
    if not rows:
        return ["no audit entries for this run"]
    problems = []
    steps = [r["step"] for r in rows]
    if steps != list(range(len(steps))):
        problems.append(f"steps are not 0..{len(steps) - 1} in order: {steps}")
    for r in rows:
        for f in AUDIT_FIELDS:
            if r.get(f) is None:
                problems.append(f"step {r.get('step')}: field '{f}' is missing")
        if not r.get("action"):
            problems.append(f"step {r.get('step')}: empty action")
        try:
            datetime.fromisoformat(r["timestamp"])
        except (TypeError, ValueError, KeyError):
            problems.append(f"step {r.get('step')}: invalid timestamp")
        for f in ("action_input", "observation"):
            try:
                json.loads(r[f])
            except (TypeError, ValueError, KeyError):
                problems.append(f"step {r.get('step')}: {f} is not valid JSON")
        if not isinstance(r.get("tokens"), int):
            problems.append(f"step {r.get('step')}: tokens is not a number")
    return problems