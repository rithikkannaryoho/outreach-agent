from pathlib import Path

p = Path("prompts/draft_system.txt")
text = p.read_text(encoding="utf-8")
rule = '- If there are no research notes, set personalisation_points to ["general email, no research available"].\n'
if rule in text:
    print("rule already present")
else:
    text = text.replace("- Tone:", rule + "- Tone:", 1) if "- Tone:" in text else text.rstrip() + "\n" + rule
    p.write_text(text, encoding="utf-8")
    print("rule added to prompts/draft_system.txt")