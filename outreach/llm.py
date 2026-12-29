import os
import threading

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=os.getenv("OPENROUTER_API_KEY") or "missing-key", timeout=60)
MODEL = os.getenv("MODEL", "openai/gpt-4o-mini")
PRICE_IN, PRICE_OUT = 0.15, 0.60          # USD per 1M tokens (gpt-4o-mini; check openrouter.ai/models)
USAGE = {"in": 0, "out": 0, "calls": 0}
LIMIT = {"max_cost_usd": None}
_lock = threading.Lock()


class BudgetExceeded(RuntimeError):
    """Raised BEFORE a model call when the cost cap of the current run is used up."""


def cost_usd():
    return (USAGE["in"] * PRICE_IN + USAGE["out"] * PRICE_OUT) / 1_000_000


def reset_usage(max_cost_usd=None):
    with _lock:
        USAGE.update({"in": 0, "out": 0, "calls": 0})
        LIMIT["max_cost_usd"] = max_cost_usd


def chat(messages, json_mode=False, max_tokens=600):
    cap = LIMIT["max_cost_usd"]
    if cap is not None and cost_usd() >= cap:
        raise BudgetExceeded(f"run cost cap reached (${cost_usd():.4f} >= ${cap:.4f})")
    kw = {"response_format": {"type": "json_object"}} if json_mode else {}
    r = client.chat.completions.create(model=MODEL, temperature=0, max_tokens=max_tokens, messages=messages, **kw)
    with _lock:
        USAGE["calls"] += 1
        if r.usage:
            USAGE["in"] += r.usage.prompt_tokens
            USAGE["out"] += r.usage.completion_tokens
    return (r.choices[0].message.content or "").strip(), (r.usage.total_tokens if r.usage else 0)