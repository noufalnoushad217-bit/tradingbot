
"""
Agent Training Control — Research Lab Integration

Preserves the existing local dashboard and connects research commands
to the Deep Research Lab Coordinator.

Safety:
- Research commands only.
- No MT5 order execution.
- No strategy/configuration changes.
- No automatic backtest reruns.
- Dashboard remains local-only.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


HOST = "127.0.0.1"
PORT = 8765

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_PATH = LOG_DIR / "agent_training_ui.log"

logging.basicConfig(
    filename=LOG_PATH,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

LOCK = threading.RLock()
RESEARCH_LOCK = threading.Lock()
SERVER_RESTART_REQUESTED = threading.Event()
SERVER_INSTANCE = None

# Find the actual tradingbot project root without relying on the
# nested UI folder's location.
PROJECT_ROOT = next(
    (
        parent
        for parent in Path(__file__).resolve().parents
        if (
            parent
            / "manager"
            / "modules"
            / "research_lab"
            / "research_coordinator.py"
        ).is_file()
    ),
    None,
)

COORDINATOR = None
COORDINATOR_IMPORT_ERROR = None

if PROJECT_ROOT is not None:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    try:
        from manager.modules.research_lab.research_coordinator import (
            ResearchCoordinator,
        )

        COORDINATOR = ResearchCoordinator()

    except Exception as exc:
        COORDINATOR_IMPORT_ERROR = (
            f"{type(exc).__name__}: {exc}"
        )
        logging.exception("Research Coordinator import failed")

else:
    COORDINATOR_IMPORT_ERROR = (
        "Could not locate the tradingbot project root."
    )


STATE = {
    "status": "IDLE",
    "session_started": None,
    "last_update": None,
    "message": (
        "Dashboard ready. Research integration status is being checked."
    ),
    "research_coordinator_connected": COORDINATOR is not None,
    "research_adapter_error": COORDINATOR_IMPORT_ERROR,
    "training_adapter_connected": False,
    "mt5_orders_enabled": False,
    "agents": [
        {
            "name": "AMD Research",
            "status": "CONNECTED" if COORDINATOR else "NOT CONNECTED",
            "detail": "Reads existing AMD research records.",
        },
        {
            "name": "SMC Research",
            "status": "CONNECTED" if COORDINATOR else "NOT CONNECTED",
            "detail": "Reads existing SMC research records.",
        },
        {
            "name": "Market Regime",
            "status": "CONNECTED" if COORDINATOR else "NOT CONNECTED",
            "detail": "Requires suitable existing OHLC data.",
        },
        {
            "name": "Risk Research",
            "status": "CONNECTED" if COORDINATOR else "NOT CONNECTED",
            "detail": "Analyzes recorded risk and R-multiples.",
        },
        {
            "name": "Research Coordinator",
            "status": "CONNECTED" if COORDINATOR else "ERROR",
            "detail": "Routes commands to research modules.",
        },
        {
            "name": "Trading Manager",
            "status": "MONITOR ONLY",
            "detail": "No execution connection from this dashboard.",
        },
    ],
    "events": [],
    "last_research_summary": None,
    "recent_research": [],
}

LAST_RESEARCH_RESULT = None
ALLOWED_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _saved_latest_research_path() -> Path | None:
    if PROJECT_ROOT is None:
        return None
    return (
        PROJECT_ROOT
        / "manager"
        / "modules"
        / "research_lab"
        / "reports"
        / "research_lab_latest.json"
    )


def _load_saved_latest_research() -> dict | None:
    path = _saved_latest_research_path()
    if path is None or not path.is_file():
        return None
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else None
    except Exception:
        logging.exception("Failed to read saved research_lab_latest.json")
        return None


def _extract_host_without_port(host_header: str) -> str:
    raw = str(host_header or "").strip().lower()
    if not raw:
        return ""
    if raw.startswith("["):
        end = raw.find("]")
        return raw[1:end] if end != -1 else raw
    if ":" in raw:
        return raw.split(":", 1)[0]
    return raw


def _is_local_post_allowed(headers: dict | object) -> bool:
    """Validate Host and Origin/Referer headers for local-only POST requests."""
    get_header = getattr(headers, "get", None)
    if not callable(get_header):
        return False

    host_header = get_header("Host", "")
    if host_header:
        host_only = _extract_host_without_port(host_header)
        if host_only not in ALLOWED_LOCAL_HOSTS:
            return False

    origin = str(get_header("Origin", "") or "").strip()
    if origin:
        parsed = urlparse(origin)
        if parsed.scheme not in {"http", "https"}:
            return False
        if (parsed.hostname or "").lower() not in ALLOWED_LOCAL_HOSTS:
            return False
        return True

    referer = str(get_header("Referer", "") or "").strip()
    if referer:
        parsed = urlparse(referer)
        if parsed.scheme not in {"http", "https"}:
            return False
        if (parsed.hostname or "").lower() not in ALLOWED_LOCAL_HOSTS:
            return False

    return True


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    )


def log_event(message: str) -> None:
    timestamp = utc_now()
    logging.info(message)

    with LOCK:
        STATE["last_update"] = timestamp
        STATE["message"] = message
        STATE["events"].insert(
            0,
            {
                "time": timestamp,
                "message": message,
            },
        )
        STATE["events"] = STATE["events"][:100]


def snapshot() -> dict:
    """Return a JSON-safe status snapshot."""
    with LOCK:
        return json.loads(
            json.dumps(STATE, default=str)
        )


def _short_message(report: dict, limit: int = 180) -> str:
    message = str(
        report.get("message")
        or report.get("conclusion")
        or report.get("status")
        or "Report returned."
    )
    return message[:limit]


def _update_agent_states(result: dict) -> None:
    """Update dashboard labels based on actual research results."""
    reports = result.get("reports")

    if not isinstance(reports, dict):
        reports = {}

        module = str(result.get("module", "")).upper()
        mapping = {
            "AMD_RESEARCH": "amd_research",
            "SMC_RESEARCH": "smc_research",
            "MARKET_REGIME": "market_regime",
            "RISK_RESEARCH": "risk_research",
            "RESEARCH_COORDINATOR": "research_coordinator",
        }

        key = mapping.get(module)
        if key:
            reports[key] = result

    display_names = {
        "amd_research": "AMD Research",
        "smc_research": "SMC Research",
        "market_regime": "Market Regime",
        "risk_research": "Risk Research",
        "research_coordinator": "Research Coordinator",
    }

    with LOCK:
        for key, report in reports.items():
            if not isinstance(report, dict):
                continue

            display_name = display_names.get(key)

            if display_name is None:
                continue

            for agent in STATE["agents"]:
                if agent["name"] != display_name:
                    continue

                status = str(
                    report.get("status", "UNKNOWN")
                ).upper()

                completed = (
                    report.get("research_completed") is True
                )

                if completed:
                    agent["status"] = "REPORT AVAILABLE"
                elif status in {
                    "DATA_UNAVAILABLE",
                    "INSUFFICIENT_DATA",
                    "READ_ERROR",
                    "INVALID_DATA",
                }:
                    agent["status"] = "DATA NEEDED"
                else:
                    agent["status"] = status

                agent["detail"] = _short_message(report)


def _run_research_command(command: str) -> dict:
    """Run research through the Coordinator, never through execution."""
    global LAST_RESEARCH_RESULT

    if COORDINATOR is None:
        return {
            "module": "RESEARCH_COORDINATOR",
            "status": "not_connected",
            "research_completed": False,
            "message": (
                "Research Coordinator could not be imported. "
                + str(COORDINATOR_IMPORT_ERROR)
            ),
            "trading_enabled": False,
            "orders_sent": 0,
        }

    # Prevent two long research commands from running simultaneously.
    if not RESEARCH_LOCK.acquire(blocking=False):
        return {
            "module": "RESEARCH_COORDINATOR",
            "status": "busy",
            "research_completed": False,
            "message": (
                "Another research request is running. "
                "Please wait for it to finish."
            ),
            "trading_enabled": False,
            "orders_sent": 0,
        }

    try:
        result = COORDINATOR.run_command(command)

        if not isinstance(result, dict):
            result = {
                "module": "RESEARCH_COORDINATOR",
                "status": "invalid_result",
                "research_completed": False,
                "message": (
                    "The Coordinator did not return a valid report."
                ),
            }

        result["trading_enabled"] = False
        result["orders_sent"] = 0

        with LOCK:
            LAST_RESEARCH_RESULT = result
        _update_agent_states(result)

        summary = {
            "time": utc_now(),
            "command": command,
            "module": result.get("module", "UNKNOWN"),
            "status": result.get("status", "UNKNOWN"),
            "research_completed": (
                result.get("research_completed") is True
            ),
        }

        with LOCK:
            STATE["last_research_summary"] = summary
            STATE["recent_research"].insert(0, summary)
            STATE["recent_research"] = (
                STATE["recent_research"][:20]
            )

        message = (
            f"Research command: {command} | "
            f"Status: {result.get('status', 'UNKNOWN')} | "
            f"Completed: {summary['research_completed']}"
        )
        log_event(message)

        return result

    except Exception as exc:
        logging.exception("Research command failed")

        result = {
            "module": "RESEARCH_COORDINATOR",
            "status": "error",
            "research_completed": False,
            "message": f"{type(exc).__name__}: {exc}",
            "trading_enabled": False,
            "orders_sent": 0,
        }

        with LOCK:
            LAST_RESEARCH_RESULT = result
        log_event("Research command failed: " + result["message"])

        return result

    finally:
        RESEARCH_LOCK.release()


HTML = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Agent Training Control</title>
<style>
:root{color-scheme:dark;--bg:#0b1220;--panel:#121d30;--line:#263750;--txt:#e7eef8;--muted:#9fb0c7;--accent:#69b7ff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--txt);font:15px/1.5 system-ui,Segoe UI,Arial}
.wrap{max-width:1100px;margin:auto;padding:24px}
.top{display:flex;justify-content:space-between;gap:12px;align-items:center;flex-wrap:wrap}
.tag{border:1px solid var(--line);border-radius:999px;padding:6px 12px;color:#ffd48a}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px;margin:18px 0}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px}
.label{color:var(--muted);font-size:13px}
.value{font-size:23px;font-weight:700;margin-top:4px}
.buttons{display:flex;gap:9px;flex-wrap:wrap;margin-top:15px}
button{border:0;border-radius:8px;padding:10px 16px;background:var(--accent);color:#061323;font-weight:700;cursor:pointer}
button.secondary{background:#273850;color:var(--txt)}
button.danger{background:#6c3340;color:white}
button:disabled{opacity:.45;cursor:not-allowed}
.notice{border-left:4px solid #ffbf5e;background:#292315;padding:14px;border-radius:8px;color:#ffe5ad}
.agents{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:10px}
.agent{padding:13px;border:1px solid var(--line);border-radius:10px}
.agent b{display:block}
.muted{color:var(--muted)}
ul{padding-left:20px}
li{margin:7px 0;overflow-wrap:anywhere}
code{color:#b5ddff}
input{width:100%;padding:12px;border-radius:8px;border:1px solid var(--line);background:#0b1424;color:var(--txt);font:inherit}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0b1424;border:1px solid var(--line);border-radius:8px;padding:12px;max-height:420px;overflow:auto}
footer{color:var(--muted);font-size:12px;margin:24px 0}
</style>
</head>
<body>
<main class="wrap">
<div class="top">
  <div>
    <h1>Agent Training Control</h1>
    <div class="muted">Research Lab · Training monitor · Terminal logs</div>
  </div>
  <span class="tag">SAFE MODE — MT5 ORDERS DISABLED</span>
</div>

<div class="notice">
  <b>Safe research mode:</b> Commands use the Research Coordinator and existing
  research modules. Missing data is reported honestly. This dashboard does not
  send trading orders, modify strategy rules, or rerun backtests automatically.
  The training adapter remains separate and is not connected.
</div>

<div class="grid">
  <section class="card">
    <div class="label">Session status</div>
    <div id="status" class="value">Loading…</div>
  </section>
  <section class="card">
    <div class="label">Research Coordinator</div>
    <div id="coordinator" class="value">Loading…</div>
  </section>
  <section class="card">
    <div class="label">MT5 order execution</div>
    <div id="orders" class="value">Disabled</div>
  </section>
  <section class="card">
    <div class="label">Last update</div>
    <div id="updated" class="value" style="font-size:16px">—</div>
  </section>
</div>

<section class="card">
  <h2>Session controls</h2>
  <div class="muted">
    These buttons manage the dashboard's monitor-only session record.
    They do not start or stop the separate MT5 Demo Runner.
  </div>
  <div class="buttons">
    <button onclick="act('start')">Start Monitor Session</button>
    <button class="secondary" onclick="act('pause')">Pause</button>
    <button class="secondary" onclick="act('resume')">Resume</button>
    <button class="danger" onclick="act('stop')">Stop</button>
    <button class="secondary" onclick="refresh()">Refresh</button>
    <button class="danger" onclick="restartDashboard()">Restart Dashboard</button>
  </div>
  <p id="message" aria-live="polite"></p>
</section>

<section class="card" style="margin-top:14px">
  <h2>Research Command Console</h2>
  <div class="muted">
    Examples: <code>Analyze AMD performance</code>,
    <code>Analyze SMC results</code>,
    <code>Research CPI impact on XAUUSD</code>,
    <code>Analyze drawdown risk</code>,
    <code>Run all research</code>.
  </div>
  <form id="researchForm" onsubmit="sendResearch(event)">
    <label for="researchCommand">Research command</label>
    <input id="researchCommand" maxlength="500"
           placeholder="Type a research command…" required>
    <div class="buttons">
      <button id="researchButton" type="submit">Run Research</button>
      <button class="secondary" type="button" onclick="loadLatestResearch()">
        Show Latest Report
      </button>
    </div>
  </form>
  <p id="researchMessage" aria-live="polite"></p>
  <h3>Latest research report</h3>
  <pre id="researchResult">No research command has been run from this dashboard yet.</pre>
  <h3>Recent research commands</h3>
  <ul id="researchHistory"><li>No research commands recorded.</li></ul>
</section>

<section class="card" style="margin-top:14px">
  <h2>Agent connection status</h2>
  <div id="agents" class="agents"></div>
</section>

<section class="card" style="margin-top:14px">
  <h2>Session event log</h2>
  <div class="muted">
    Full log file: <code>manager/agent_training_ui/logs/agent_training_ui.log</code>
  </div>
  <ul id="events"><li>Loading…</li></ul>
</section>

<footer>
  Local-only server at 127.0.0.1:8765 · Research commands only ·
  No demo/live orders are sent by this UI.
</footer>
</main>

<script>
async function refresh(){
  try{
    const response=await fetch('/api/status');
    const state=await response.json();

    document.getElementById('status').textContent=state.status;
    document.getElementById('coordinator').textContent=
      state.research_coordinator_connected?'Connected':'Not connected';
    document.getElementById('orders').textContent=
      state.mt5_orders_enabled?'Enabled':'Disabled';
    document.getElementById('updated').textContent=state.last_update||'—';
    document.getElementById('message').textContent=state.message||'';

    document.getElementById('agents').innerHTML=state.agents.map(agent=>
      `<div class="agent"><b>${esc(agent.name)}</b>
       <span>${esc(agent.status)}</span>
       <div class="muted">${esc(agent.detail)}</div></div>`
    ).join('');

    document.getElementById('events').innerHTML=
      (state.events.length?state.events:[{time:'—',message:'No events yet'}])
      .map(event=>`<li><span class="muted">${esc(event.time)}</span> — ${esc(event.message)}</li>`)
      .join('');

    document.getElementById('researchHistory').innerHTML=
      (state.recent_research.length?state.recent_research:[])
      .map(item=>`<li><span class="muted">${esc(item.time)}</span> —
        <b>${esc(item.status)}</b> — ${esc(item.command)}
        — ${esc(item.module)}</li>`)
      .join('')||'<li>No research commands recorded.</li>';

  }catch(error){
    document.getElementById('message').textContent=
      'Dashboard API error: '+error;
  }
}

function esc(value){
  return String(value??'').replace(/[&<>"']/g,char=>({
    '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'
  }[char]));
}

async function act(action){
  try{
    const response=await fetch('/api/'+action,{method:'POST'});
    const result=await response.json();
    document.getElementById('message').textContent=result.message;
    await refresh();
  }catch(error){
    document.getElementById('message').textContent='Request failed: '+error;
  }
}

async function restartDashboard(){
  if(!confirm('Restart the dashboard server now? The dashboard page will reconnect automatically. The separate MT5 Demo Runner will not be stopped or restarted.')) return;
  const message=document.getElementById('message');
  message.textContent='Restart requested. Waiting for the dashboard server to restart…';
  try{
    const response=await fetch('/api/restart',{method:'POST'});
    const result=await response.json();
    message.textContent=result.message||'Restarting dashboard…';
    setTimeout(()=>location.reload(),2500);
    setTimeout(()=>location.reload(),5000);
  }catch(error){
    // The server may close the connection while restarting; reload and reconnect.
    message.textContent='Dashboard is restarting. Reconnecting…';
    setTimeout(()=>location.reload(),2500);
    setTimeout(()=>location.reload(),5000);
  }
}

async function sendResearch(event){
  event.preventDefault();

  const input=document.getElementById('researchCommand');
  const button=document.getElementById('researchButton');
  const output=document.getElementById('researchResult');
  const message=document.getElementById('researchMessage');
  const command=input.value.trim();

  if(!command){
    message.textContent='Please enter a research command.';
    return;
  }

  button.disabled=true;
  message.textContent='Research request in progress…';
  output.textContent='Waiting for the Research Coordinator response…';

  try{
    const response=await fetch('/api/research/command',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({command})
    });

    const result=await response.json();
    output.textContent=JSON.stringify(result,null,2);
    message.textContent=
      `Status: ${result.status||'unknown'} | `+
      `Research completed: ${result.research_completed===true}`;

    await refresh();

  }catch(error){
    message.textContent='Research request failed: '+error;
    output.textContent=String(error);
  }finally{
    button.disabled=false;
  }
}

async function loadLatestResearch(){
  const output=document.getElementById('researchResult');
  const message=document.getElementById('researchMessage');

  try{
    const response=await fetch('/api/research/results');
    const result=await response.json();

    output.textContent=JSON.stringify(result,null,2);
    message.textContent=result.available
      ?'Latest stored report loaded.'
      :'No research report is available yet.';
  }catch(error){
    message.textContent='Could not load the latest report: '+error;
  }
}

refresh();
setInterval(refresh,3000);
</script>
</body>
</html>'''


class Handler(BaseHTTPRequestHandler):
    def _send(
        self,
        code: int,
        body: bytes,
        content_type: str,
    ) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code: int, body: dict) -> None:
        payload = json.dumps(
            body,
            ensure_ascii=False,
            default=str,
        ).encode("utf-8")

        self._send(
            code,
            payload,
            "application/json; charset=utf-8",
        )

    def do_GET(self):
        global LAST_RESEARCH_RESULT

        path = urlparse(self.path).path

        if path == "/":
            return self._send(
                200,
                HTML.encode("utf-8"),
                "text/html; charset=utf-8",
            )

        if path == "/api/status":
            return self._send_json(200, snapshot())

        if path == "/api/research/results":
            with LOCK:
                result = LAST_RESEARCH_RESULT
                source = "memory" if result is not None else None

            if result is None:
                saved = _load_saved_latest_research()
                if saved is not None:
                    result = saved
                    source = "disk"

            available = result is not None

            return self._send_json(
                200,
                {
                    "available": available,
                    "source": source,
                    "result": result,
                    "trading_enabled": False,
                    "orders_sent": 0,
                },
            )

        self._send_json(
            404,
            {"error": "not found"},
        )

    def do_POST(self):
        if not _is_local_post_allowed(self.headers):
            return self._send_json(
                403,
                {
                    "ok": False,
                    "status": "forbidden",
                    "message": "Cross-origin or non-local POST request rejected.",
                },
            )

        path = urlparse(self.path).path

        if path == "/api/restart":
            if SERVER_INSTANCE is None:
                return self._send_json(
                    503,
                    {"ok": False, "message": "Server restart is unavailable."},
                )

            if SERVER_RESTART_REQUESTED.is_set():
                return self._send_json(
                    200,
                    {"ok": True, "message": "Dashboard restart is already in progress."},
                )

            SERVER_RESTART_REQUESTED.set()
            self._send_json(
                200,
                {
                    "ok": True,
                    "message": "Dashboard server is restarting. The page will reconnect automatically.",
                    "trading_enabled": False,
                    "orders_sent": 0,
                },
            )

            # Let the HTTP response finish before shutting down the server.
            threading.Timer(1.0, SERVER_INSTANCE.shutdown).start()
            log_event("Dashboard restart requested from the UI.")
            return

        if path == "/api/research/command":
            content_length = self.headers.get("Content-Length", "")

            try:
                length = int(content_length)
            except (TypeError, ValueError):
                return self._send_json(
                    400,
                    {"status": "invalid_request",
                     "message": "Invalid request length."},
                )

            if length <= 0 or length > 12000:
                return self._send_json(
                    413,
                    {"status": "invalid_request",
                     "message": "Request body is empty or too large."},
                )

            try:
                raw = self.rfile.read(length)
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return self._send_json(
                    400,
                    {"status": "invalid_request",
                     "message": "Expected a valid JSON request."},
                )

            if not isinstance(payload, dict):
                return self._send_json(
                    400,
                    {"status": "invalid_request",
                     "message": "Request must be a JSON object."},
                )

            command = payload.get("command")

            if (
                not isinstance(command, str)
                or not command.strip()
                or len(command) > 500
            ):
                return self._send_json(
                    400,
                    {"status": "invalid_command",
                     "message": "Provide a command up to 500 characters."},
                )

            result = _run_research_command(command.strip())

            return self._send_json(
                200,
                {
                    **result,
                    "trading_enabled": False,
                    "orders_sent": 0,
                },
            )

        actions = {
            "/api/start": "start",
            "/api/pause": "pause",
            "/api/resume": "resume",
            "/api/stop": "stop",
        }

        action = actions.get(path)

        if not action:
            return self._send_json(
                404,
                {"error": "not found"},
            )

        with LOCK:
            current = STATE["status"]

            if action == "start":
                if current.startswith("RUNNING") or current.startswith("PAUSED"):
                    message = "A monitor session is already active."
                else:
                    STATE["status"] = "RUNNING (MONITOR ONLY)"
                    STATE["session_started"] = utc_now()
                    message = (
                        "Monitor session started. This does not control "
                        "the separate MT5 Demo Runner."
                    )

            elif action == "pause":
                if current.startswith("RUNNING"):
                    STATE["status"] = "PAUSED (MONITOR ONLY)"
                    message = (
                        "Dashboard monitor session paused. "
                        "The separate Demo Runner is unaffected."
                    )
                else:
                    message = "Cannot pause: no running monitor session."

            elif action == "resume":
                if current.startswith("PAUSED"):
                    STATE["status"] = "RUNNING (MONITOR ONLY)"
                    message = (
                        "Dashboard monitor session resumed. "
                        "The separate Demo Runner is unaffected."
                    )
                else:
                    message = "Cannot resume: monitor session is not paused."

            else:
                STATE["status"] = "STOPPED"
                message = (
                    "Dashboard monitor session stopped. "
                    "The separate Demo Runner is unaffected; "
                    "no MT5 orders were sent."
                )

        log_event(message)

        self._send_json(
            200,
            {
                "ok": True,
                "message": message,
                "state": snapshot(),
            },
        )

    def log_message(self, fmt, *args):
        logging.info(
            "HTTP %s - %s",
            self.address_string(),
            fmt % args,
        )


def main():
    global SERVER_INSTANCE
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    SERVER_INSTANCE = server

    print("Agent Training Control UI:", f"http://{HOST}:{PORT}")
    print("Research Coordinator connected:", COORDINATOR is not None)

    if COORDINATOR_IMPORT_ERROR:
        print("Research integration issue:", COORDINATOR_IMPORT_ERROR)

    print("MT5 orders from dashboard: DISABLED")
    print("Existing demo_runner.py is not controlled by this server.")
    print(f"Logs: {LOG_PATH}")

    try:
        server.serve_forever(poll_interval=0.5)

    except KeyboardInterrupt:
        print("\nDashboard server stopped.")

    finally:
        server.server_close()
        SERVER_INSTANCE = None

    if SERVER_RESTART_REQUESTED.is_set():
        print("Restarting dashboard process to reload the latest Python code…")
        # Replace this process with a fresh Python process running the same script.
        # This re-imports the Research Coordinator and its modules from disk.
        os.execv(sys.executable, [sys.executable, *sys.argv])


if __name__ == "__main__":
    main()
