import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from .audit import log_step
from .config import PITCH
from .db import conn, now
from .llm import chat
from .prompts import load_prompt

MAX_ATTEMPTS = 3


class EmailDraft(BaseModel):
    subject: str = Field(min_length=5, max_length=90)
    subject_b: Optional[str] = Field(default=None, min_length=5, max_length=90)
    body: str = Field(min_length=60, max_length=1800)
    personalisation_points: list[str] = Field(min_length=1, max_length=5)

    @field_validator("subject", "subject_b", "body")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("personalisation_points")
    @classmethod
    def _points(cls, v):
        v = [p.strip() for p in v]
        if any(len(p) < 3 for p in v):
            raise ValueError("every personalisation point must be a real phrase")
        return v

    @model_validator(mode="after")
    def _ab(self):
        if self.subject_b and self.subject_b.lower() == self.subject.lower():
            raise ValueError("subject_b must differ from subject")
        return self


def notes_text(notes):
    if not notes or "error" in notes:
        return "(no research available)"
    lines = [f"{label}: {item}" for key, label in (("news", "News"), ("products", "Products"), ("pain_points", "Pain point"))
             for item in notes.get(key, [])]
    return "\n".join(lines) or "(no research available)"


NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _nums(text):
    return {m.group().replace(",", "").rstrip(".") for m in NUM.finditer(text)}


def verify(d, notes_str, prospect):
    """LLM fact check. It fails closed: if the checker breaks, the draft is not trusted."""
    msg = (f"RESEARCH NOTES:\n{notes_str}\n\nKNOWN CONTACT DETAILS: company {prospect['company']}, industry {prospect['industry']}, "
           f"contact {prospect['contact_name']}\n\nPITCH (describes the sender):\n{PITCH}\n\nEMAIL:\nSubject: {d.subject}\n{d.body}\n"
           f"Personalisation points: {json.dumps(d.personalisation_points)}")
    raw, tokens = chat([{"role": "system", "content": load_prompt("verifier")}, {"role": "user", "content": msg}],
                       json_mode=True, max_tokens=300)
    try:
        claims = json.loads(raw).get("unsupported_claims", [])
    except (json.JSONDecodeError, AttributeError):
        return ["the fact checker returned an unreadable answer"], tokens
    return [str(c) for c in claims if str(c).strip()], tokens


def check_grounding(d, notes_str, prospect):
    """Guardrail: no number and no claim that is missing from the research notes or the pitch."""
    issues = []
    text = " ".join([d.subject, d.subject_b or "", d.body, *d.personalisation_points])
    unknown = sorted(_nums(text) - (_nums(notes_str) | _nums(PITCH)))
    if unknown:
        issues.append(f"numbers that are not in the research notes or the pitch: {unknown}")
    claims, tokens = verify(d, notes_str, prospect)
    issues += [f"unsupported claim: {c}" for c in claims]
    return issues, tokens


def draft_one(prospect, notes, ab=False):
    notes_str = notes_text(notes)
    tokens, feedback, last, issues_final = 0, "", None, []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        user = load_prompt("draft_user", pitch=PITCH, company=prospect["company"], industry=prospect["industry"],
                           contact_name=prospect["contact_name"], notes=notes_str, feedback=feedback,
                           ab_instruction="Also give a second, different subject line in subject_b for an A/B test." if ab
                           else "Set subject_b to null.")
        raw, t = chat([{"role": "system", "content": load_prompt("draft_system")}, {"role": "user", "content": user}],
                      json_mode=True, max_tokens=700)
        tokens += t
        try:
            d = EmailDraft.model_validate_json(raw)
        except ValidationError as e:
            msgs = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
            feedback = f"YOUR PREVIOUS ANSWER WAS INVALID ({msgs}). Return corrected JSON."
            issues_final = [f"invalid output: {msgs}"]
            continue
        last = d
        issues, t = check_grounding(d, notes_str, prospect)
        tokens += t
        if not issues:
            return {"draft": d, "status": "DRAFT", "attempts": attempt, "issues": [], "tokens": tokens}
        issues_final = issues
        feedback = ("YOUR PREVIOUS DRAFT HAD UNSUPPORTED CLAIMS: " + "; ".join(issues) +
                    ". Rewrite the email using only facts from the research notes and the pitch.")
    return {"draft": last, "status": "BLOCKED_UNGROUNDED" if last else "FAILED", "attempts": MAX_ATTEMPTS,
            "issues": issues_final, "tokens": tokens}


def _work(row, ab):
    notes = json.loads(row["notes"]) if row["status"] == "ok" else None
    try:
        return draft_one(row, notes, ab)
    except Exception as e:
        return {"draft": None, "status": "FAILED", "attempts": 0, "issues": [f"{type(e).__name__}: {str(e)[:100]}"], "tokens": 0}


def run_drafting(run_id, ab=False, workers=3):
    with conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM research WHERE run_id=? ORDER BY id", (run_id,))]
        if not rows:
            raise ValueError(f"no research found for '{run_id}'. Run task1_research.py first.")
        c.execute("DELETE FROM ratings WHERE draft_id IN (SELECT id FROM drafts WHERE run_id=?)", (run_id,))
        c.execute("DELETE FROM drafts WHERE run_id=?", (run_id,))              # a rerun replaces the old drafts
    log_step(run_id, "start drafting emails", "draft_batch", {"prospects": len(rows), "ab_subjects": ab}, {"workers": workers})
    counts, total_tokens = {"DRAFT": 0, "BLOCKED_UNGROUNDED": 0, "FAILED": 0}, 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_work, r, ab): r for r in rows}
        for fut in as_completed(futs):
            r, out = futs[fut], fut.result()
            d = out["draft"]
            with conn() as c:
                c.execute("INSERT INTO drafts (run_id, company, contact_name, email, subject, subject_b, body, personalisation_points, "
                          "status, grounding, tokens, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                          (run_id, r["company"], r["contact_name"], r["email"], d.subject if d else None, d.subject_b if d else None,
                           d.body if d else None, json.dumps(d.personalisation_points) if d else None, out["status"],
                           json.dumps({"attempts": out["attempts"], "issues": out["issues"], "verified": out["status"] == "DRAFT"}),
                           out["tokens"], now()))
            log_step(run_id, f"draft the email for {r['company']}", "draft_email", {"company": r["company"], "research": r["status"]},
                     {"status": out["status"], "attempts": out["attempts"], "issues": out["issues"],
                      "subject": d.subject if d else None}, out["tokens"])
            counts[out["status"]] += 1
            total_tokens += out["tokens"]
            tag = "  [no research: general email, no company claims]" if r["status"] != "ok" else ""
            if out["status"] == "DRAFT":
                print(f"  {r['company']:<16} -> DRAFT (attempt {out['attempts']}){tag}")
            else:
                print(f"  {r['company']:<16} -> {out['status']} after {out['attempts']} attempts: {out['issues']}")
    with conn() as c:
        c.execute("UPDATE runs SET status=? WHERE run_id=?", ("DRAFTED", run_id))
    print(f"\nDrafted {len(rows)} emails: {counts['DRAFT']} DRAFT | {counts['BLOCKED_UNGROUNDED']} BLOCKED_UNGROUNDED | "
          f"{counts['FAILED']} FAILED | tokens {total_tokens}")
    return counts