from pydantic import ValidationError

from outreach.drafts import EmailDraft, check_grounding, notes_text
from outreach.tools import search_company

print("=== 1. Pydantic rejects invalid structured output ===")
try:
    EmailDraft(subject="Hi", body="too short", personalisation_points=[])
except ValidationError as e:
    for x in e.errors():
        print(f"  rejected: {'.'.join(map(str, x['loc']))}: {x['msg']}")

notes = notes_text(search_company("Acme"))
prospect = {"company": "Acme", "industry": "Industrial automation", "contact_name": "Meera Iyer"}
print("\nResearch notes for Acme:\n" + notes)

good = EmailDraft(subject="Congratulations on the new automation contract",
                  body="Hi Meera, I saw that Acme won a large automation contract in Pune. BrightLeaf helps sales teams research prospects "
                       "and write personalised outreach. Would a 20-minute demo next week suit you? Best, The BrightLeaf team",
                  personalisation_points=["Acme won a large automation contract in Pune"])
bad = EmailDraft(subject="Congratulations on your 5,000 customers",
                 body="Hi Meera, congratulations on winning the national innovation award and on reaching 5,000 customers. "
                      "BrightLeaf helps sales teams write personalised outreach. Would a 20-minute demo suit you? Best, The BrightLeaf team",
                 personalisation_points=["Won the national innovation award", "Has 5,000 customers"])

for label, d in (("2. A grounded draft", good), ("3. A draft with invented claims", bad)):
    issues, _ = check_grounding(d, notes, prospect)
    print(f"\n=== {label} ===\n  guardrail result: " + ("PASSED, no unsupported claims" if not issues else "BLOCKED"))
    for i in issues:
        print("   -", i)