import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
READ = "READ"


def _load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def search_company(name):
    """Mock web search: news, products and pain points from a JSON file."""
    item = _load("company_data.json").get(name.strip().lower())
    return item if item else {"error": f"no information found for company '{name}'"}


def enrich_prospect(email):
    """Bonus: mock LinkedIn summary of a prospect's contact person."""
    item = _load("linkedin.json").get(email.strip().lower())
    return item if item else {"error": f"no LinkedIn profile found for '{email}'"}


def _schema(description, **props):
    return {"description": description, "parameters": {"type": "object", "properties": {k: {"type": v} for k, v in props.items()},
                                                       "required": list(props)}}


REGISTRY = {
    "search_company": {"fn": search_company, "risk": READ,
                       "schema": _schema("Search the web for a company: recent news, products and pain points.", name="string")},
    "enrich_prospect": {"fn": enrich_prospect, "risk": READ,
                        "schema": _schema("Get a short LinkedIn-style summary of a prospect's contact by email address.", email="string")},
}


def get_tool_schemas():
    return [{"type": "function", "function": {"name": n, "description": t["schema"]["description"], "parameters": t["schema"]["parameters"]}}
            for n, t in REGISTRY.items()]


def execute_tool(name, args):
    """Never raises: unknown tools and bad arguments come back as error dicts."""
    tool = REGISTRY.get(name)
    if tool is None:
        return {"error": f"unknown tool '{name}'. Available tools: {list(REGISTRY)}"}
    params = tool["schema"]["parameters"]
    if not isinstance(args, dict) or set(args) != set(params["required"]):
        return {"error": f"'{name}' needs exactly these arguments: {params['required']}"}
    if not all(isinstance(v, str) for v in args.values()):
        return {"error": "all arguments must be strings"}
    try:
        return tool["fn"](**args)
    except Exception as e:
        return {"error": f"tool '{name}' failed: {type(e).__name__}"}