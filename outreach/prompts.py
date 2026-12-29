import re
from pathlib import Path

PROMPTS = Path(__file__).resolve().parent.parent / "prompts"


def load_prompt(name, **variables):
    text = (PROMPTS / f"{name}.txt").read_text(encoding="utf-8")
    return re.sub(r"\{(\w+)\}", lambda m: str(variables.get(m.group(1), m.group(0))), text)   # single pass