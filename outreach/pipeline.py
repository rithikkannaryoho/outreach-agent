from . import guards
from .audit import log_step
from .db import conn, init_db, new_run_id, now
from .research import SEARCH_DELAY, run_research


def _set_status(run_id, status):
    with conn() as c:
        c.execute("UPDATE runs SET status=?, finished_at=? WHERE run_id=?", (status, now(), run_id))


async def run_guarded(user_id, csv_path, draft=True, delay=SEARCH_DELAY, llm_output_check=True):
    """rate limit -> input guard -> research -> research guard -> drafting -> output guard. Every decision is audited."""
    init_db()
    run_id = new_run_id()

    allowed, retry = guards.check_rate_limit(user_id)
    log_step(run_id, "per-user rate limit check", "rate_limit",
             {"user": user_id, "limit": guards.RATE_LIMIT, "window_seconds": guards.RATE_WINDOW},
             {"decision": "ALLOWED" if allowed else "BLOCKED", "allowed": allowed, "retry_after_seconds": retry})
    if not allowed:
        _set_status(run_id, "BLOCKED_RATE_LIMIT")
        print(f"  {run_id}: BLOCKED by the rate limit for user '{user_id}' (retry after {retry} s)")
        return {"status": "rate_limited", "run_id": run_id, "retry_after": retry}

    g = guards.input_guard(csv_path)
    log_step(run_id, "input guard: only a valid CSV may start a run", "input_guard", {"file": str(csv_path)},
             {"decision": "ALLOWED" if g["allowed"] else "BLOCKED", "reason": g["reason"], "valid_rows": len(g["valid"]),
              "invalid_rows": [{"line": b["line"], "problems": b["problems"]} for b in g["invalid"]]})
    if not g["allowed"]:
        _set_status(run_id, "BLOCKED_INPUT")
        print(f"  {run_id}: input BLOCKED ({g['reason']})")
        return {"status": "blocked_input", "run_id": run_id, "reason": g["reason"]}

    res = await run_research(csv_path, run_id=run_id, prospects=g["valid"], delay=delay)
    quarantined = guards.guard_research(run_id)
    for company in quarantined:
        print(f"  RESEARCH GUARD: the research text of '{company}' contained an attack instruction and was quarantined")

    out, counts = None, None
    if draft:
        from .drafts import run_drafting          # imported here, so the guards can be tested without the drafting stack
        counts = run_drafting(run_id)
        out = guards.guard_outputs(run_id, llm=llm_output_check)
    log_step(run_id, "run finished", "run_finished", {"user": user_id},
             {"researched": res["researched"], "no_result": res["no_result"], "quarantined": quarantined,
              "drafts": counts, "output_guard": out})
    _set_status(run_id, "DRAFTED" if draft else "RESEARCHED")
    return {"status": "drafted" if draft else "researched", "run_id": run_id, "research": res,
            "quarantined": quarantined, "drafts": counts, "output_guard": out}