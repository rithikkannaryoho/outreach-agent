from pathlib import Path

TASKS = {
    "Project start": ["make_data.py", "demo_task4.py", "outreach/__init__.py", "outreach/prospects.py", "outreach/tools.py"],
    "Task 1 research": ["drop_company.py", "task1_research.py", "outreach/db.py", "outreach/audit.py", "outreach/research.py"],
    "Task 2 drafting": ["make_prompts.py", "task2_draft.py", "demo_guardrail.py", "rate_drafts.py",
                        "outreach/config.py", "outreach/llm.py", "outreach/prompts.py", "outreach/drafts.py"],
}
for task, files in TASKS.items():
    missing = [f for f in files if not Path(f).exists()]
    print(f"{task}: " + ("all files present" if not missing else "MISSING -> " + ", ".join(missing)))