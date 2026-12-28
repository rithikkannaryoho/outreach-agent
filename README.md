# Multi-Step Sales Outreach Agent
Reads a prospect list, researches each company with tools, and drafts outreach (built step by step).

- data/prospects.csv: 10 prospects (+1 deliberately invalid row for the validation demo)
- outreach/prospects.py: CSV reader with validation
- outreach/tools.py: tool registry (all READ level for now): search_company, enrich_prospect
- make_data.py: regenerates the sample data files
- demo_task4.py: run it to see the output