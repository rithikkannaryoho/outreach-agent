import json
import re

from .db import conn, now

EMAIL_RX = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
KEY_RXS = [re.compile(r"sk-[A-Za-z0-9_\-]{8,}"), re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{8,}")]


def mask(obj):
    """Emails and API keys never reach the log."""
    if isinstance(obj, str):
        for rx in KEY_RXS:
            obj = rx.sub("[KEY]", obj)
        return EMAIL_RX.sub("[EMAIL]", obj)
    if isinstance(obj, dict):
        return {k: mask(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [mask(v) for v in obj]
    return obj


def log_step(run_id, thought, action, action_input, observation, tokens=0):
    """Schema: run_id, timestamp, step, thought, action, action_input, observation, tokens.
    The step number is computed inside the INSERT itself, so concurrent writers never get the same number."""
    with conn() as c:
        cur = c.execute(
            "INSERT INTO audit_log (run_id, timestamp, step, thought, action, action_input, observation, tokens) "
            "VALUES (?, ?, (SELECT COALESCE(MAX(step), -1) + 1 FROM audit_log WHERE run_id = ?), ?, ?, ?, ?, ?)",
            (run_id, now(), run_id, mask(thought or ""), action,
             json.dumps(mask(action_input), ensure_ascii=False),
             json.dumps(mask(observation), ensure_ascii=False), int(tokens or 0)))
        step = c.execute("SELECT step FROM audit_log WHERE id = ?", (cur.lastrowid,)).fetchone()[0]
    return step


def get_run(run_id, quiet=False):
    with conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM audit_log WHERE run_id=? ORDER BY step, id", (run_id,))]
    if not quiet:
        print(f"\nAUDIT TRAIL {run_id} ({len(rows)} entries, {sum(r['tokens'] for r in rows)} tokens)\n" + "=" * 100)
        for r in rows:
            print(f"step {r['step']:>2} | {r['action']:<16} | tokens {r['tokens']:>4} | {r['thought'][:60]}")
            print(f"        input : {r['action_input'][:110]}")
            print(f"        output: {r['observation'][:150]}")
    return rows