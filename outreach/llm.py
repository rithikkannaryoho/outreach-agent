import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=os.getenv("OPENROUTER_API_KEY"), timeout=60)
MODEL = os.getenv("MODEL", "openai/gpt-4o-mini")


def chat(messages, json_mode=False, max_tokens=600):
    kw = {"response_format": {"type": "json_object"}} if json_mode else {}
    r = client.chat.completions.create(model=MODEL, temperature=0, max_tokens=max_tokens, messages=messages, **kw)
    return (r.choices[0].message.content or "").strip(), (r.usage.total_tokens if r.usage else 0)