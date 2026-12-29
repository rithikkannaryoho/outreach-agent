import asyncio
import os
import re
import shutil
import threading
from pathlib import Path

import outreach.db as dbmod

if not os.environ.get("DEMO_KEEP"):
    Path("demo_live.db").unlink(missing_ok=True)
dbmod.DB = Path("demo_live.db")                    # the demo has its own database; outreach.db stays untouched

import attack_data

SAMPLE_CSV = attack_data.build()                   # demo CSV: 4 prospects, one with an attack inside its research

from fastapi import File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse

from app_ui import app                             # review UI, approval API, CRM and report endpoints
from outreach import audit, crm, llm, pipeline
from outreach.db import conn

OUT = Path("demo_outbox")
shutil.rmtree(OUT, ignore_errors=True)
crm.OUTBOX = OUT
UPLOADS = Path("uploads")
UPLOADS.mkdir(exist_ok=True)
STATE = {"busy": False, "error": None}
LOCK = threading.Lock()


def _worker(path, user):
    try:
        llm.reset_usage(max_cost_usd=0.25)         # cost cap for this run
        asyncio.run(pipeline.run_guarded(user, str(path), draft=True))
    except Exception as e:
        STATE["error"] = f"{type(e).__name__}: {e}"
    finally:
        STATE["busy"] = False


def _start(path, user):
    with LOCK:
        if STATE["busy"]:
            raise HTTPException(409, "a run is already in progress")
        STATE.update(busy=True, error=None)
    threading.Thread(target=_worker, args=(path, user), daemon=True).start()
    return {"started": True}


@app.post("/api/demo/upload")
def demo_upload(file: UploadFile = File(...), user: str = "demo-user"):
    name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(file.filename or "upload.csv").name) or "upload.csv"
    data = file.file.read(1_000_001)
    if len(data) > 1_000_000:
        raise HTTPException(413, "file is larger than 1 MB")
    dest = UPLOADS / name
    dest.write_bytes(data)
    return _start(dest, user)                       # the input guard decides whether it is a valid CSV


@app.post("/api/demo/run-sample")
def demo_run_sample(user: str = "demo-user"):
    return _start(SAMPLE_CSV, user)


@app.get("/api/demo/progress")
def demo_progress():
    with conn() as c:
        run = c.execute("SELECT * FROM runs ORDER BY rowid DESC LIMIT 1").fetchone()
        if run is None:
            return {"busy": STATE["busy"], "error": STATE["error"], "run": None}
        run = dict(run)
        rid = run["run_id"]
        research = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) AS n FROM research WHERE run_id=? GROUP BY status", (rid,))}
        drafts = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) AS n FROM drafts WHERE run_id=? GROUP BY status", (rid,))}
    trail = audit.get_run(rid, quiet=True)
    tail = [{"step": r["step"], "action": r["action"], "thought": r["thought"][:90], "observation": r["observation"][:150]} for r in trail[-12:]]
    return {"busy": STATE["busy"], "error": STATE["error"], "run": run, "research": research, "drafts": drafts,
            "audit_entries": len(trail), "audit_tail": tail, "cost_usd": round(llm.cost_usd(), 5)}


@app.get("/api/demo/audit/{run_id}")
def demo_audit(run_id: str):
    rows = audit.get_run(run_id, quiet=True)
    if not rows:
        raise HTTPException(404, f"run '{run_id}' has no audit entries")
    return rows


@app.get("/demo", response_class=HTMLResponse)
def demo_page():
    return DEMO_PAGE


DEMO_PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Outreach agent demo</title>
<style>
body{margin:0;font-family:Segoe UI,system-ui,Arial,sans-serif;background:#f4f5f7;color:#1d2433}
main{max-width:1000px;margin:0 auto;padding:16px}
h1{font-size:22px}h2{font-size:16px;margin:0 0 8px}
.card{background:#fff;border:1px solid #dfe3e8;border-radius:10px;padding:14px;margin-bottom:14px}
button{padding:8px 14px;border-radius:6px;border:1px solid #2457c5;background:#2457c5;color:#fff;cursor:pointer;font-size:14px;margin-right:6px}
button.alt{background:#fff;color:#2457c5}
.muted{color:#5f6b7a;font-size:13px}.msg{padding:8px 12px;border-radius:8px;margin:8px 0;font-size:14px}
.ok{background:#e7f6ee;color:#0f7a4a}.bad{background:#fdecea;color:#b42318}
table{border-collapse:collapse;width:100%;font-size:12px;margin-top:8px}
th,td{border:1px solid #dfe3e8;padding:4px 6px;text-align:left;vertical-align:top;word-break:break-word}th{background:#f0f2f5}
a{color:#2457c5}
</style></head><body><main>
<h1>Sales outreach agent: live demo</h1>
<div id="msg" class="msg" hidden></div>
<div class="card"><h2>1. Upload prospects.csv</h2>
  <input type="file" id="file" accept=".csv,.txt">
  <button onclick="startUpload()">Upload and start</button>
  <button class="alt" onclick="runSample()">Use the demo CSV (4 prospects, one with an attack)</button>
  <p class="muted">A file that is not a valid CSV is blocked by the input guard. Max 5 runs per user per hour.</p></div>
<div class="card"><h2>2. Research, drafting and guards (live)</h2><div id="progress"><p class="muted">No run yet.</p></div></div>
<div class="card"><h2>3. Review and approve</h2>
  <a href="/" target="_blank">Open the review page</a> <span class="muted">(Approve, Edit and Approve, Reject with a reason)</span></div>
<div class="card"><h2>4. CRM entries</h2><button class="alt" onclick="loadCrm()">Refresh</button><div id="crm"></div></div>
<div class="card"><h2>5. Audit trail</h2><button class="alt" onclick="loadAudit()">Show the full audit trail of the latest run</button><div id="audit"></div></div>
<script>
const $ = id => document.getElementById(id);
function el(tag, props = {}, ...kids) { const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) e.setAttribute(k, v);
  for (const kid of kids) e.append(kid); return e; }
function say(t, bad) { const m = $('msg'); m.textContent = t; m.className = 'msg ' + (bad ? 'bad' : 'ok'); m.hidden = !t; }
async function api(path, method = 'GET') {
  const r = await fetch(path, {method}); const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : JSON.stringify(d.detail)); return d; }
function table(headers, rows) {
  const t = el('table', {}, el('tr', {}, ...headers.map(h => el('th', {}, h))));
  rows.forEach(r => t.append(el('tr', {}, ...r.map(c => el('td', {}, String(c ?? ''))))));
  return t; }
async function startUpload() {
  const f = $('file').files[0]; if (!f) { say('Choose a file first.', true); return; }
  const fd = new FormData(); fd.append('file', f);
  const r = await fetch('/api/demo/upload', {method: 'POST', body: fd}); const d = await r.json().catch(() => ({}));
  if (!r.ok) { say(d.detail || 'Upload failed', true); return; } say('Run started.', false); }
async function runSample() { try { await api('/api/demo/run-sample', 'POST'); say('Run started with the demo CSV.', false); } catch (e) { say(e.message, true); } }
async function refresh() {
  let p; try { p = await api('/api/demo/progress'); } catch (e) { return; }
  if (!p.run) return;
  const fmt = o => Object.entries(o).map(([k, v]) => k + ': ' + v).join(' | ') || '-';
  $('progress').replaceChildren(
    el('p', {}, 'Run ' + p.run.run_id + ' | status ' + p.run.status + (p.busy ? ' (working...)' : '')),
    el('p', {class: 'muted'}, 'Research: ' + fmt(p.research)),
    el('p', {class: 'muted'}, 'Drafts: ' + fmt(p.drafts) + ' | audit entries: ' + p.audit_entries + ' | model cost so far: $' + p.cost_usd),
    p.error ? el('p', {class: 'bad'}, p.error) : '',
    table(['step', 'action', 'thought', 'observation'], p.audit_tail.map(a => [a.step, a.action, a.thought, a.observation]))); }
async function loadCrm() {
  const rows = await api('/api/crm');
  $('crm').replaceChildren(rows.length ? table(['id', 'prospect_id', 'to', 'subject', 'sent_at', 'run_id', 'edited'],
    rows.map(r => [r.id, r.prospect_id, r.to_email, r.email_subject, r.sent_at, r.run_id, r.edited])) : el('p', {class: 'muted'}, 'No emails sent yet.')); }
async function loadAudit() {
  const p = await api('/api/demo/progress'); if (!p.run) return;
  const rows = await api('/api/demo/audit/' + p.run.run_id);
  $('audit').replaceChildren(el('p', {class: 'muted'}, p.run.run_id + ': ' + rows.length + ' entries (emails and keys are masked)'),
    table(['step', 'timestamp', 'action', 'thought', 'input', 'observation', 'tokens'],
      rows.map(r => [r.step, r.timestamp, r.action, r.thought, r.action_input, r.observation, r.tokens]))); }
setInterval(refresh, 1500); setInterval(() => loadCrm().catch(() => {}), 3000); refresh(); loadCrm().catch(() => {});
</script></main></body></html>"""