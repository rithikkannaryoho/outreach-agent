from pathlib import Path

t = Path("app_ui.py").read_text(encoding="utf-8")
print("imports runner:        ", "from outreach import approval, runner" in t)
print("has /api/report route: ", '@app.get("/api/report")' in t)
print("route is above PAGE:   ", t.find('@app.get("/api/report")') != -1 and t.find('@app.get("/api/report")') < t.find('PAGE = r"""'))