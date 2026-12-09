#!/usr/bin/env python3
"""agent_dashboard — local lifecycle UI for the issue-agent daemon.

Thin HTTP server: GET /  -> single-file dark dashboard (inline HTML/JS, no
CDN, auto-refresh every 5s); GET /api/lifecycle -> JSON built by
agent_dashboard_core (pure logic lives there for testability).

python3.9+ / standard library only. Binds 127.0.0.1 ONLY.

  python3 agent_dashboard.py [--port 8321]
"""

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import agent_dashboard_core as core

DEFAULT_PORT = 8321

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>issue-agent · lifecycle</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#0d1117;--panel:#161b22;--line:#21262d;--txt:#c9d1d9;--dim:#8b949e;
--ok:#3fb950;--bad:#f85149;--warn:#d29922;--acc:#58a6ff;--mono:ui-monospace,Menlo,monospace}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);
font:13px/1.45 -apple-system,system-ui,sans-serif;padding:16px}
h1{font-size:15px;margin:0 0 2px}.sub{color:var(--dim);font-size:11px;margin-bottom:14px}
h2{font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:var(--dim);
margin:18px 0 6px}
table{border-collapse:collapse;width:100%}
th{font-size:11px;color:var(--dim);text-align:left;padding:4px 8px;border-bottom:1px solid var(--line)}
td{padding:5px 8px;border-bottom:1px solid var(--line);vertical-align:top}
code{font-family:var(--mono);font-size:11px;color:var(--acc)}
.pill{display:inline-block;padding:1px 8px;border-radius:9px;font-size:11px}
.ok{background:rgba(63,185,80,.15);color:var(--ok)}
.bad{background:rgba(248,81,73,.15);color:var(--bad)}
.warn{background:rgba(210,153,34,.15);color:var(--warn)}
.dim{color:var(--dim)} .panel{background:var(--panel);border:1px solid var(--line);
border-radius:8px;padding:10px 6px}
#refreshed{color:var(--dim);font-size:10px}
.warnbar{border:1px solid var(--warn);border-radius:8px;padding:6px 10px;margin-bottom:10px;color:var(--warn)}
a{color:var(--acc);text-decoration:none}
</style></head><body>
<h1>issue-agent — lifecycle</h1>
<div class="sub">local ground floor · refreshes every 5s · <span id="refreshed">—</span></div>
<div id="warnbar"></div>
<h2>In-flight runs</h2><div class="panel" id="inflight"></div>
<h2>Queue</h2><div class="panel" id="queue"></div>
<h2>Recent runs (25)</h2><div class="panel" id="runs"></div>
<h2>Stream health</h2><div class="panel" id="stream"></div>
<h2>Daemon</h2><div class="panel" id="daemon"></div>
<script>
const esc=s=>(s==null)?'':String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmtS=s=>s==null?'—':(s<90?s+'s':(s<5400?(s/60).toFixed(1)+'m':(s/3600).toFixed(1)+'h'));
const shortIso=s=>s?esc(String(s).replace('T',' ').slice(0,19)):'—';
const rel=window.location.pathname.includes('/issue-agent/')?'':'issue-agent/';
function pill(status){if(!status)return '<span class="pill warn">in-flight</span>';
const cls=status==='success'?'ok':(status==='failed'?'bad':'warn');
return '<span class="pill '+cls+'">'+esc(status)+'</span>';}
function timeline(r){const parts=[];
if(r.seen_iso)parts.push('seen '+shortIso(r.seen_iso));
if(r.queued_iso)parts.push('queued'+(r.position!=null?' #'+esc(r.position):'')+' '+shortIso(r.queued_iso));
if(r.started_iso)parts.push('<b>started</b> '+shortIso(r.started_iso));
(r.model_retries||[]).forEach(m=>parts.push('retry '+esc(m.model)+' (exit '+esc(m.exit_code)+')'));
if(r.exit_iso)parts.push('<b>agent_exit</b> '+shortIso(r.exit_iso)+' code '+esc(r.exit_code));
if(r.finished_iso)parts.push('<b>finished</b> '+shortIso(r.finished_iso)+' '+fmtS(r.duration_s));
if(!parts.length)parts.push('<span class="dim">(no timeline)</span>');
return parts.join(' → ');}
function runRow(r,live){const now=live?null:(r.duration_s!=null?r.duration_s:r.exit_duration_s);
return '<tr><td>'+pill(r.status)+(r.flagged?' <span class="pill warn">'+esc(r.flagged)+'</span>':'')+
'</td><td>#'+esc(r.issue)+'</td><td class="dim">'+esc(String(r.repo||'').split('/')[1]||r.repo||'')+'</td>'+
'<td>'+esc(r.event||'')+'/'+esc(r.action||'')+'</td><td>'+esc(r.run_id)+'</td>'+
'<td>'+(r.models&&r.models.length?esc(r.models.join(',')):(r.model?esc(r.model):'<span class="dim">—</span>'))+'</td>'+
'<td>'+shortIso(r.started_iso)+'</td><td>'+(now==null?'<span class="dim">elapsed: live</span>':fmtS(now))+'</td>'+
'<td><code>'+esc(r.log_rel||'')+'</code>'+(r.log_size!=null?' <span class="dim">('+esc(r.log_size)+'B)</span>':'')+'</td></tr>';}
async function poll(){try{const res=await fetch('/api/lifecycle',{cache:'no-store'});
const d=await res.json();render(d);}catch(e){document.getElementById('refreshed').textContent='fetch failed: '+e;}}
function render(d){document.getElementById('refreshed').textContent='updated '+esc(d.generated_ts)+
' · parse_errors='+esc(d.parse_errors);
document.getElementById('warnbar').innerHTML=d.parse_errors>0?'<div class="warnbar">⚠ '+esc(d.parse_errors)+
' malformed daemon-log lines were skipped (parse_errors>0)</div>':'';
const inf=document.getElementById('inflight');
if(!d.in_flight.length)inf.innerHTML='<span class="dim">idle — no agent running</span>';
else inf.innerHTML='<table><tr><th>status</th><th>issue</th><th>repo</th><th>event</th><th>run</th><th>model</th><th>started</th><th>duration</th><th>transcript</th></tr>'+
d.in_flight.map(r=>runRow(r,true)).join('')+'</table>';
const q=document.getElementById('queue');
if(!d.queue.length)q.innerHTML='<span class="dim">empty</span>';
else q.innerHTML='<table><tr><th>position</th><th>issue</th><th>event/action</th><th>repo</th><th>run</th><th>queued at</th></tr>'+
d.queue.map(qe=>'<tr><td>#'+esc(qe.position)+'</td><td>#'+esc(qe.issue)+'</td><td>'+
esc(qe.event)+'/'+esc(qe.action)+'</td><td class="dim">'+esc(String(qe.repo||'').split('/')[1]||'')+
'</td><td>'+esc(qe.run_id!=null?qe.run_id:'—')+'</td><td>'+shortIso(qe.ts)+'</td></tr>').join('')+'</table>';
const rr=document.getElementById('runs');
if(!d.recent_runs.length)rr.innerHTML='<span class="dim">no runs recorded</span>';
else{let rows='';const byIssue={};d.assignments&&Object.entries(d.assignments).
forEach(([k,v])=>byIssue[k]=v);
d.recent_runs.forEach(r=>{const k=r.repo+'#'+r.issue;if(byIssue[k])r.flagged=r.flagged||null;
rows+=runRow(r,false)+'<tr><td colspan="9" class="dim" style="font-size:11px">'+timeline(r)+
'</td></tr>';});
rr.innerHTML='<table><tr><th>status</th><th>issue</th><th>repo</th><th>event</th><th>run</th><th>model</th><th>started</th><th>duration</th><th>transcript</th></tr>'+rows+'</table>';}
const s=d.stream||{};const st=document.getElementById('stream');
st.innerHTML='<table><tr><th>status</th><th>last open</th><th>last error</th><th>current gap</th><th>last recovery</th></tr>'+
'<tr><td>'+(s.status==='down'?'<span class="pill bad">down</span>':(s.status==='up'?'<span class="pill ok">up</span>':'<span class="pill warn">unknown</span>'))+
'</td><td>'+shortIso(s.last_open_iso)+'</td><td>'+(s.last_bad_iso?shortIso(s.last_bad_iso)+
' <span class="bad">'+esc(s.last_bad_reason&&s.last_bad_reason.error||'')+'</span>':'<span class="dim">—</span>')+
'</td><td>'+(s.current_gap_s==null?'—':fmtS(s.current_gap_s)+(s.down_since_iso?' <span class="dim">(down since '+shortIso(s.down_since_iso)+')</span>':''))+
'</td><td>'+(s.last_recovered?'gap '+fmtS(s.last_recovered.gap_s)+' · window <code>'+esc(s.last_recovered.missed_window)+'</code>':'<span class="dim">none recorded</span>')+'</td></tr></table>';
const dd=d.daemon;const dm=document.getElementById('daemon');
if(!dd)dm.innerHTML='<span class="dim">no `started` line found (daemon not restarted since log appeared)</span>';
else{dm.innerHTML='<table><tr><th>PID</th><th>version</th><th>model chain</th><th>uptime</th><th>started</th><th>watched repos</th></tr>'+
'<tr><td>'+esc(dd.pid)+'</td><td>'+esc(dd.version)+'</td><td><code>'+esc((dd.model_chain||[]).join(' → '))+'</code></td>'+
'<td>'+fmtS(dd.uptime_s)+'</td><td>'+shortIso(dd.started_iso)+'</td><td>'+esc(dd.repos)+'</td></tr></table>';}
document.title='issue-agent · '+(d.in_flight.length?d.in_flight.length+' in flight':'idle');}
poll();setInterval(poll,5000);
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "agent-dashboard/1.0"

    def log_message(self, fmt, *args):  # keep launchd-style logs quiet
        pass

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        try:
            if path == "/" or path == "/index.html":
                self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/api/lifecycle":
                try:
                    payload = core.build_lifecycle()
                except Exception as e:  # never crash the server
                    payload = {"error": "lifecycle_build_failed",
                               "detail": repr(e)[:200], "parse_errors": 0}
                self._send(200,
                           json.dumps(payload, default=str).encode("utf-8"),
                           "application/json; charset=utf-8")
            else:
                self._send(404, b'{"error":"not_found"}',
                           "application/json; charset=utf-8")
        except Exception as e:
            try:
                self._send(500, json.dumps({"error": repr(e)[:200]}).encode(),
                           "application/json; charset=utf-8")
            except Exception:
                pass


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    httpd.daemon_threads = True
    print("agent_dashboard: http://{host}:{port}/  (localhost only)".format(
        host=args.host, port=args.port), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
