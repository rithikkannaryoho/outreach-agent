import importlib.util

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from outreach import approval, runner

crm = None
if importlib.util.find_spec("outreach.crm") is not None:      # Task 5: importing it registers the send-and-log step
    from outreach import crm
approval.init_approval_db()
if crm:
    crm.ensure_ready()

app = FastAPI(title="Outreach approval")


class Approve(BaseModel):
    reviewer: str = Field(min_length=2, max_length=60)


class EditApprove(Approve):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)


class Reject(Approve):
    reason: str = Field(min_length=1, max_length=500)


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except approval.NotFound as e:
        raise HTTPException(404, str(e))
    except approval.Conflict as e:
        raise HTTPException(409, str(e))
    except approval.Invalid as e:
        raise HTTPException(400, str(e))


@app.get("/", response_class=HTMLResponse)
def home():
    return PAGE


@app.get("/api/info")
def info():
    return {"crm": crm is not None}


@app.get("/api/counts")
def counts():
    return approval.counts()


@app.get("/api/drafts")
def drafts(status: str = "DRAFT"):
    return _call(approval.list_drafts, status)


@app.post("/api/drafts/{draft_id}/approve")
def approve(draft_id: int, body: Approve):
    return _call(approval.approve, draft_id, body.reviewer)


@app.post("/api/drafts/{draft_id}/edit-approve")
def edit_approve(draft_id: int, body: EditApprove):
    return _call(approval.approve, draft_id, body.reviewer, body.subject, body.body)


@app.post("/api/drafts/{draft_id}/reject")
def reject(draft_id: int, body: Reject):
    return _call(approval.reject, draft_id, body.reviewer, body.reason)


@app.post("/api/drafts/{draft_id}/send")
def send(draft_id: int):
    """Sending needs an APPROVED draft: anything else is 403 Forbidden. The same rule is repeated inside the sender."""
    if crm is None:
        raise HTTPException(404, "the CRM module is not installed")
    try:
        out = crm.send_and_log(draft_id)
    except approval.NotFound as e:
        raise HTTPException(404, str(e))
    except approval.Conflict as e:
        raise HTTPException(403, str(e))
    if out["status"] == "crm_unavailable":
        raise HTTPException(503, out["message"])
    if out["status"] == "limit_reached":
        raise HTTPException(429, out["message"])
    return out


@app.get("/api/crm")
def crm_activities():
    if crm is None:
        raise HTTPException(404, "the CRM module (Task 5) is not installed")
    return crm.list_activities()

@app.get("/api/report")
def report():
    """Bonus: runs with the number of drafts, approvals and rejections."""
    return runner.build_report()


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Outreach approval</title>
<style>
:root{--bg:#f4f5f7;--card:#fff;--ink:#1d2433;--muted:#5f6b7a;--line:#dfe3e8;--pri:#2457c5;--ok:#0f7a4a;--bad:#b42318;--warn:#a15c07}
*{box-sizing:border-box}
body{margin:0;font-family:Segoe UI,system-ui,Arial,sans-serif;background:var(--bg);color:var(--ink)}
header{background:#fff;border-bottom:1px solid var(--line);padding:12px 24px;display:flex;gap:20px;align-items:center;flex-wrap:wrap}
h1{font-size:20px;margin:0}
header label{font-size:14px;color:var(--muted)}
header input{margin-left:8px;padding:6px 10px;border:1px solid var(--line);border-radius:6px;font-size:14px;width:200px}
main{max-width:900px;margin:0 auto;padding:16px}
.tabs{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0 16px}
.tab{padding:7px 14px;border:1px solid var(--line);background:#fff;border-radius:20px;cursor:pointer;font-size:14px}
.tab.active{background:var(--pri);color:#fff;border-color:var(--pri)}
.msg{padding:10px 14px;border-radius:8px;margin-bottom:12px;font-size:14px}
.msg.ok{background:#e7f6ee;color:var(--ok);border:1px solid #b7e2cb}
.msg.bad{background:#fdecea;color:var(--bad);border:1px solid #f4c2bd}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin-bottom:14px}
.row{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}
h2{margin:0;font-size:18px}
.muted{color:var(--muted);font-size:13px}
.label{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);margin:12px 0 4px}
.research{background:#f7f8fa;border-left:3px solid var(--pri);padding:8px 12px;font-size:14px;border-radius:4px}
.subject{font-weight:600}
.body{white-space:pre-wrap;font-family:inherit;margin:0;font-size:14px;line-height:1.5}
.badge{padding:3px 10px;border-radius:12px;font-size:12px;font-weight:600;background:#eef0f4}
.badge.DRAFT{background:#fff4e0;color:var(--warn)}.badge.APPROVED{background:#e3efff;color:var(--pri)}
.badge.SENT{background:#e7f6ee;color:var(--ok)}.badge.REJECTED{background:#fdecea;color:var(--bad)}
.actions{display:flex;gap:8px;margin-top:14px;flex-wrap:wrap}
button{padding:8px 14px;border-radius:6px;border:1px solid var(--line);background:#fff;cursor:pointer;font-size:14px}
button.pri{background:var(--ok);color:#fff;border-color:var(--ok)}
button.edit{background:var(--pri);color:#fff;border-color:var(--pri)}
button.danger{background:#fff;color:var(--bad);border-color:var(--bad)}
button.danger.solid{background:var(--bad);color:#fff}
.inp{width:100%;padding:8px 10px;border:1px solid var(--line);border-radius:6px;font:inherit;font-size:14px}
.hist{margin-top:12px;font-size:13px;color:var(--muted);border-top:1px dashed var(--line);padding-top:8px}
</style>
</head>
<body>
<header>
  <h1>Outreach approval</h1>
  <label>Reviewer <input id="reviewer" placeholder="type your name"></label>
</header>
<main>
  <div id="msg" class="msg" hidden></div>
  <div id="tabs" class="tabs"></div>
  <div id="list"></div>
</main>
<script>
const STATES = ['DRAFT', 'APPROVED', 'REJECTED', 'SENT', 'ALL'];
let current = 'DRAFT', cache = [], counts = {}, editId = null, rejectId = null, crmOn = false;

function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  for (const kid of kids) e.append(kid);      // text is appended as text, never as HTML
  return e;
}
function say(text, bad) {
  const m = document.getElementById('msg');
  m.textContent = text;
  m.className = 'msg ' + (bad ? 'bad' : 'ok');
  m.hidden = !text;
}
async function api(path, method = 'GET', body) {
  const r = await fetch(path, {method, headers: {'Content-Type': 'application/json'}, body: body ? JSON.stringify(body) : undefined});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail));
  return data;
}
function reviewer() {
  const v = document.getElementById('reviewer').value.trim();
  if (v.length < 2) { say('Type your reviewer name at the top first (at least 2 characters).', true); return null; }
  return v;
}
async function act(path, body, okText) {
  try {
    const r = await api(path, 'POST', body);
    let t = okText;
    if (r.send) {
      if (r.send.status === 'sent') t += ' Email sent (mock) and logged in the CRM.';
      else if (r.send.status === 'already_sent') t += ' Already sent earlier, nothing was sent twice.';
      else t += ' Not sent: ' + (r.send.message || r.send.status);
    }
    editId = null; rejectId = null;
    say(t, false);
  } catch (e) { say(e.message, true); }
  await load();
}
function historyBlock(d) {
  if (!d.history.length) return null;
  const box = el('div', {class: 'hist'});
  for (const h of d.history) {
    let t = `${h.decision} by ${h.reviewer} on ${h.decided_at.replace('T', ' ').replace('+00:00', ' UTC')}`;
    if (h.reason) t += ` | reason: ${h.reason}`;
    box.append(el('div', {}, t));
  }
  return box;
}
function card(d) {
  const c = el('div', {class: 'card'});
  c.append(el('div', {class: 'row'},
    el('div', {}, el('h2', {}, d.company), el('div', {class: 'muted'}, `${d.contact_name} <${d.email}> | ${d.run_id}`)),
    el('span', {class: 'badge ' + d.status}, d.status)));
  c.append(el('div', {class: 'label'}, 'Research summary'), el('div', {class: 'research'}, d.research_summary));
  if (d.status === 'DRAFT' && editId === d.id) {
    const s = el('input', {class: 'inp', value: d.subject});
    const b = el('textarea', {class: 'inp', rows: '10'});
    b.value = d.body;
    c.append(el('div', {class: 'label'}, 'Edit subject'), s, el('div', {class: 'label'}, 'Edit body'), b,
      el('div', {class: 'actions'},
        el('button', {class: 'edit', onclick: () => {
          const r = reviewer();
          if (r) act(`/api/drafts/${d.id}/edit-approve`, {reviewer: r, subject: s.value, body: b.value}, 'Draft edited and approved.');
        }}, 'Save and approve'),
        el('button', {onclick: () => { editId = null; render(); }}, 'Cancel')));
  } else {
    c.append(el('div', {class: 'label'}, 'Subject'), el('div', {class: 'subject'}, d.subject || '(none)'),
      el('div', {class: 'label'}, 'Body'), el('pre', {class: 'body'}, d.body || ''));
  }
  if (d.status === 'DRAFT' && rejectId === d.id) {
    const r = el('textarea', {class: 'inp', rows: '3', placeholder: 'Why is this email rejected? (required)'});
    c.append(el('div', {class: 'label'}, 'Reason for rejection'), r, el('div', {class: 'actions'},
      el('button', {class: 'danger solid', onclick: () => {
        const who = reviewer();
        if (!who) return;
        if (r.value.trim().length < 3) { say('A reason is required to reject an email.', true); return; }
        act(`/api/drafts/${d.id}/reject`, {reviewer: who, reason: r.value.trim()}, 'Draft rejected.');
      }}, 'Confirm reject'),
      el('button', {onclick: () => { rejectId = null; render(); }}, 'Cancel')));
  } else if (d.status === 'DRAFT' && editId !== d.id) {
    c.append(el('div', {class: 'actions'},
      el('button', {class: 'pri', onclick: () => { const r = reviewer(); if (r) act(`/api/drafts/${d.id}/approve`, {reviewer: r}, 'Draft approved.'); }}, 'Approve'),
      el('button', {class: 'edit', onclick: () => { editId = d.id; rejectId = null; say(''); render(); }}, 'Edit and Approve'),
      el('button', {class: 'danger', onclick: () => { rejectId = d.id; editId = null; say(''); render(); }}, 'Reject')));
  }
  if (d.status === 'APPROVED' && crmOn) {
    c.append(el('div', {class: 'actions'}, el('button', {class: 'pri', onclick: () => act(`/api/drafts/${d.id}/send`, null, 'Send requested.')}, 'Send now')));
  }
  const h = historyBlock(d);
  if (h) c.append(h);
  return c;
}
function render() {
  document.getElementById('tabs').replaceChildren(...STATES.map(s =>
    el('button', {class: 'tab' + (s === current ? ' active' : ''), onclick: () => { current = s; editId = null; rejectId = null; say(''); load(); }},
       `${s} (${counts[s] ?? 0})`)));
  document.getElementById('list').replaceChildren(...(cache.length ? cache.map(card) : [el('p', {class: 'muted'}, `No ${current} emails.`)]));
}
async function load() {
  try {
    [cache, counts] = await Promise.all([api('/api/drafts?status=' + current), api('/api/counts')]);
    render();
  } catch (e) { say(e.message, true); }
}
(async () => { try { crmOn = (await api('/api/info')).crm; } catch (e) {} load(); })();
</script>
</body>
</html>"""