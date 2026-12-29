import json

from outreach.prospects import load_prospects
from outreach.tools import REGISTRY, execute_tool, get_tool_schemas

print("######################### WEEK 6 DAY 3 TASK 4: PROJECT START #########################")
valid, invalid = load_prospects()
print(f"Loaded {len(valid)} prospects ({len(invalid)} invalid row{'s' if len(invalid) != 1 else ''} skipped)")
for bad in invalid:
    print(f"  invalid row (file line {bad['line']}): {bad['row']} -> {'; '.join(bad['problems'])}")
print("  first prospect:", valid[0])

print("\n=== mock web search ===")
print("search_company('Acme') ->", json.dumps(execute_tool("search_company", {"name": "Acme"})))
print("search_company('Unknown Ltd') ->", execute_tool("search_company", {"name": "Unknown Ltd"}))

print("\n=== registry (risk levels) ===")
for name, t in REGISTRY.items():
    print(f"  {name}: risk {t['risk']}")
print(f"get_tool_schemas() -> {[s['function']['name'] for s in get_tool_schemas()]}")
print("execute_tool('delete_all', {}) ->", execute_tool("delete_all", {}))
print("execute_tool('search_company', {}) ->", execute_tool("search_company", {}))

print("\n=== BONUS: LinkedIn enrichment for every valid prospect ===")
for p in valid:
    print(f"  {p['contact_name']} ({p['company']}): {execute_tool('enrich_prospect', {'email': p['email']})['summary']}")