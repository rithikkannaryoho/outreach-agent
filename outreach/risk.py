import json
import re

from . import tools
from .audit import log_step
from .db import conn, init_db, now

READ, WRITE, DELETE_SEND = "READ", "WRITE", "DELETE_SEND"
RISK = {"search_company": READ, "enrich_prospect": READ, "draft_email": WRITE, "send_email": DELETE_SEND}
POLICY = {READ: "runs automatically",
          WRITE: "runs, then notifies (audit log + message)",
          DELETE_SEND: "never executed directly; needs a human decision (status APPROVED)"}
EMAIL_RX = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def risk_of(name):
    return RISK[name]


def check_registry():
    """Every tool in the registry must be classified, with the same level."""
    problems = []
    for name, tool in tools.REGISTRY.items():
        if name not in RISK:
            problems.append(f"tool '{name}' has no risk level")
        elif RISK[name] != tool.get("risk"):
            problems.append(f"tool '{name}': risk table says {RISK[name]}, registry says {tool.get('risk')}")
    return problems


def _draft_email(args, run_id):
    need = ("company", "contact_name", "email", "subject", "body")
    if set(args) != set(need) or not all(isinstance(args[k], str) for k in need):
        return {"error": f"draft_email needs exactly these text arguments: {list(need)}"}
    subject, body, email = args["subject"].strip(), args["body"].strip(), args["email"].strip()
    if not EMAIL_RX.fullmatch(email):
        return {"error": "invalid email address"}
    if not 5 <= len(subject) <= 90:
        return {"error": "subject must be 5 to 90 characters"}
    if not 40 <= len(body) <= 1800:
        return {"error": "body must be 40 to 1800 characters"}
    init_db()
    with conn() as c:
        did = c.execute("INSERT INTO drafts (run_id, company, contact_name, email, subject, subject_b, body, personalisation_points, "
                        "status, grounding, tokens, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (run_id, args["company"].strip(), args["contact_name"].strip(), email, subject, None, body, "[]",
                         "DRAFT", json.dumps({"source": "agent action draft_email"}), 0, now())).lastrowid
    out = {"status": "DRAFT", "draft_id": did, "notification": f"WRITE action draft_email created DRAFT {did} for {args['company'].strip()}"}
    log_step(run_id, "WRITE action runs, then notifies", "draft_email", args, out)
    print(f"  [NOTIFY] {out['notification']}")
    return out


def _send_approved(args, run_id):
    from . import approval, crm
    if set(args) != {"draft_id"} or isinstance(args["draft_id"], bool) or not isinstance(args["draft_id"], int):
        return {"error": "send_email needs exactly one argument: draft_id (a number)"}
    try:
        return crm.send_and_log(args["draft_id"])          # re-checks APPROVED in the database itself
    except (approval.Conflict, approval.NotFound) as e:
        out = {"status": "refused", "executed": False, "message": str(e)}
        log_step(run_id, "send refused: the draft is not APPROVED", "send_email", args, out)
        return out


def execute_agent_tool(name, args, run_id, approved=False):
    """Enforces the risk policy. `approved` is set only by trusted code, never by the model (it is not a tool argument),
    and even then the sender re-checks that the draft really is APPROVED."""
    if name not in RISK:
        out = {"error": f"unknown action '{name}'. Available actions: {list(RISK)}"}
        log_step(run_id, "unknown action refused", name, args if isinstance(args, dict) else {}, out)
        return out
    if not isinstance(args, dict):
        return {"error": "arguments must be a JSON object"}
    level = RISK[name]
    if level == READ:
        out = tools.execute_tool(name, args)
        log_step(run_id, f"READ action {name} runs automatically", name, args, out)
        return out
    if level == WRITE:
        return _draft_email(args, run_id)
    if not approved:
        out = {"status": "approval_required", "executed": False, "risk": DELETE_SEND,
               "message": f"'{name}' is DELETE_SEND and never runs without human approval."}
        log_step(run_id, f"{name} is DELETE_SEND: not executed, a human must approve first", name, args, out)
        return out
    return _send_approved(args, run_id)