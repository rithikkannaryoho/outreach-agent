import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "outreach.db"


@contextmanager
def conn():
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_db(reset=False):
    with conn() as c:
        if reset:
            c.executescript("DROP TABLE IF EXISTS ratings; DROP TABLE IF EXISTS drafts; DROP TABLE IF EXISTS research; "
                            "DROP TABLE IF EXISTS audit_log; DROP TABLE IF EXISTS runs;")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, started_at TEXT, finished_at TEXT, status TEXT,
                                         total INTEGER, researched INTEGER, no_result INTEGER);
        CREATE TABLE IF NOT EXISTS research (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, company TEXT, contact_name TEXT,
                                             email TEXT, industry TEXT, status TEXT, notes TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, timestamp TEXT, step INTEGER,
                                              thought TEXT, action TEXT, action_input TEXT, observation TEXT, tokens INTEGER);
        CREATE TABLE IF NOT EXISTS drafts (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, company TEXT, contact_name TEXT,
                                           email TEXT, subject TEXT, subject_b TEXT, body TEXT, personalisation_points TEXT,
                                           status TEXT, grounding TEXT, tokens INTEGER, created_at TEXT);
        CREATE TABLE IF NOT EXISTS ratings (draft_id INTEGER PRIMARY KEY, relevance INTEGER, tone INTEGER, accuracy INTEGER, created_at TEXT);
        """)


def new_run_id():
    """run_2026_001, run_2026_002, ... (a counter per year)."""
    year = datetime.now().year
    with conn() as c:
        n = c.execute("SELECT COUNT(*) FROM runs WHERE run_id LIKE ?", (f"run_{year}_%",)).fetchone()[0] + 1
        run_id = f"run_{year}_{n:03d}"
        c.execute("INSERT INTO runs (run_id, started_at, status) VALUES (?,?,?)", (run_id, now(), "RUNNING"))
    return run_id