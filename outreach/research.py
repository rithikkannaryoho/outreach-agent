
import asyncio
import json
import time

from .audit import log_step
from .db import conn, init_db, new_run_id, now
from .prospects import load_prospects
from .tools import execute_tool

LIMIT = 3
SEARCH_DELAY = 0.5


async def _search(p, sem, stats):
    async with sem:
        stats["active"] += 1
        stats["peak"] = max(stats["peak"], stats["active"])
        try:
            await asyncio.sleep(stats["delay"])
            result = await asyncio.to_thread(
                execute_tool,
                "search_company",
                {"name": p["company"]}
            )
        except Exception as e:
            result = {"error": f"search failed: {type(e).__name__}"}
        finally:
            stats["active"] -= 1

    return p, result


async def run_research(
    path="data/prospects.csv",
    limit=LIMIT,
    delay=SEARCH_DELAY,
    run_id=None,
    prospects=None
):
    init_db()

    invalid = []

    if prospects is None:
        prospects, invalid = load_prospects(path)

    run_id = run_id or new_run_id()

    log_step(
    run_id,
    "load the prospect list and validate it",
    "load_prospects",
    {
        "file": str(path),
        "valid": len(prospects),
        "invalid_skipped": len(invalid),
        "invalid_lines": [b["line"] for b in invalid]
    },
    {
        "status": "success",
        "message": "Prospect list loaded and validated"
    }
)

    print(
        f"Run {run_id}: {len(prospects)} prospects loaded "
        f"({len(invalid)} invalid skipped). Searching {limit} at a time.\n"
    )

    sem = asyncio.Semaphore(limit)
    stats = {"active": 0, "peak": 0, "delay": delay}

    t0 = time.perf_counter()

    tasks = [
        asyncio.create_task(_search(p, sem, stats))
        for p in prospects
    ]

    ok = missing = 0

    for n, fut in enumerate(asyncio.as_completed(tasks), 1):
        p, result = await fut

        found = "error" not in result
        ok += found
        missing += not found

        with conn() as c:
            c.execute(
                "INSERT INTO research "
                "(run_id, company, contact_name, email, industry, status, notes, created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    p["company"],
                    p["contact_name"],
                    p["email"],
                    p["industry"],
                    "ok" if found else "no research",
                    json.dumps(result, ensure_ascii=False),
                    now()
                )
            )

        log_step(
            run_id,
            f"research {p['company']}" +
            ("" if found else " (no result, continue and mark 'no research')"),
            "search_company",
            {"name": p["company"], "contact": p["email"]},
            result
        )

        print(
            f"  [{n}/{len(prospects)}] {p['company']:<16} -> "
            + ("research saved" if found else f"NO RESEARCH ({result['error']})")
        )

    took = time.perf_counter() - t0

    with conn() as c:
        c.execute(
            "UPDATE runs SET finished_at=?, status=?, total=?, researched=?, "
            "no_result=? WHERE run_id=?",
            (
                now(),
                "RESEARCH_DONE",
                len(prospects),
                ok,
                missing,
                run_id
            )
        )

    log_step(
        run_id,
        "research step finished",
        "summary",
        {"limit": limit},
        {
            "researched": ok,
            "no_result": missing,
            "total": len(prospects),
            "peak_concurrency": stats["peak"]
        }
    )

    print(f"\nResearched {ok}/{len(prospects)} prospects ({missing} no result)")
    print(f"Run id: {run_id}")

    print(
        f"Concurrency limit {limit}: peak simultaneous searches = "
        f"{stats['peak']} | time {took:.1f} s "
        f"(one at a time it would take about {len(prospects) * delay:.1f} s)"
    )

    assert stats["peak"] <= limit

    return {
        "run_id": run_id,
        "researched": ok,
        "no_result": missing,
        "peak": stats["peak"]
    }
