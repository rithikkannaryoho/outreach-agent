from pathlib import Path

NEEDED = {
    "Base (needed for everything)": ["outreach/db.py", "outreach/audit.py", "outreach/prospects.py", "outreach/tools.py",
                                     "outreach/research.py", "outreach/approval.py", "outreach/crm.py", "outreach/config.py",
                                     "seed_drafts.py", "app_ui.py", "make_data.py"],
    "Drafting stack (only the real-model demo needs it)": ["outreach/llm.py", "outreach/prompts.py", "outreach/drafts.py",
                                                           "prompts/draft_system.txt", "prompts/draft_user.txt", "prompts/verifier.txt"],
}
for group, files in NEEDED.items():
    missing = [f for f in files if not Path(f).exists()]
    print(f"{group}: " + ("all present" if not missing else "MISSING -> " + ", ".join(missing)))