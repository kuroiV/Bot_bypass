"""Authenticated web dashboard for connecting and monitoring the Discord bot."""
from __future__ import annotations

import asyncio
import base64
import hmac
import json
import logging
import os
import time
from pathlib import Path

from aiohttp import web
from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger("cancer666.dashboard")
TOKEN_FILE = Path(os.getenv("BOT_TOKEN_FILE", "data/discord-token.enc"))
ADMIN_PASSWORD = os.getenv("DASHBOARD_PASSWORD", "")
ENCRYPTION_KEY = os.getenv("TOKEN_ENCRYPTION_KEY", "")
HOST = os.getenv("DASHBOARD_HOST", "127.0.0.1")
PORT = int(os.getenv("DASHBOARD_PORT", "8080"))

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CANCER666 • Control Center</title><style>
:root{color-scheme:dark;--bg:#090a0d;--panel:#111319;--line:#252832;--muted:#858b99;--red:#f04452;--green:#38d996}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 80% -20%,#30151b 0,transparent 42%),var(--bg);color:#f4f5f7;font:14px Inter,system-ui,sans-serif}
.layout{display:grid;grid-template-columns:220px 1fr;min-height:100vh}.side{border-right:1px solid var(--line);padding:25px 17px;background:#0b0c10}.brand{font-weight:850;letter-spacing:1.8px;font-size:17px}.brand b{color:var(--red)}.tag{color:var(--muted);font-size:10px;letter-spacing:2px;margin:5px 0 36px}.nav{padding:11px 12px;border-radius:8px;color:#b8bdc8;margin:5px 0}.nav.active{background:#251317;color:#ff727d;border:1px solid #4b222a}.side small{display:block;color:#626875;margin-top:40px;line-height:1.7}
main{padding:28px clamp(16px,4vw,48px);max-width:1500px;width:100%;margin:auto}.top{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:26px}.eyebrow{color:var(--red);font-size:10px;letter-spacing:2px;font-weight:800}h1{font-size:25px;margin:5px 0}p{color:var(--muted);margin:5px 0}.pill{border:1px solid var(--line);border-radius:99px;padding:8px 12px;color:var(--muted);font-size:12px}.dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:#687080;margin-right:7px}.dot.on{background:var(--green);box-shadow:0 0 12px #38d996}
.grid{display:grid;grid-template-columns:repeat(12,1fr);gap:14px}.card{background:linear-gradient(145deg,#151820,#101217);border:1px solid var(--line);border-radius:12px;padding:19px;min-width:0}.status{grid-column:span 8}.connect{grid-column:span 4}.metric{grid-column:span 3}.events{grid-column:span 8}.config{grid-column:span 4}.cardhead{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px}.card h2{font-size:13px;margin:0;letter-spacing:.3px}.muted{color:var(--muted)}.big{font-size:27px;font-weight:750;margin:8px 0}.sub{font-size:11px;color:var(--muted)}.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:20px}
button{border:1px solid #353a45;background:#20232c;color:#f4f5f7;border-radius:7px;padding:10px 13px;font-weight:700;cursor:pointer}button.primary{background:var(--red);border-color:var(--red);color:white}button:disabled{opacity:.4;cursor:not-allowed}
input{width:100%;background:#090b10;border:1px solid #303541;color:white;border-radius:7px;padding:11px;margin:9px 0 12px;outline:none}input:focus{border-color:var(--red)}label{font-size:11px;color:#aab0bc}.hint{font-size:10px;line-height:1.6}.eventlist{height:245px;overflow:auto;font:11px ui-monospace,monospace}.event{padding:10px 0;border-bottom:1px solid #222630;display:flex;gap:12px}.time{color:#656c79;white-space:nowrap}.ok{color:var(--green)}.bad{color:#ff6874}.warning{color:#eab96a}.hidden{display:none}
@media(max-width:850px){.layout{grid-template-columns:1fr}.side{display:none}.status,.connect,.events,.config{grid-column:span 12}.metric{grid-column:span 6}main{padding:20px 14px}.top{align-items:flex-start;flex-direction:column}}
</style></head><body><div class="layout"><aside class="side"><div class="brand">CANCER<b>666</b></div><div class="tag">CONTROL CENTER / 01</div><div class="nav active">◈ &nbsp; Overview</div><div class="nav">⌁ &nbsp; Bot connection</div><div class="nav">▤ &nbsp; Activity logs</div><div class="nav">⚙ &nbsp; Settings</div><small>UNIVERSAL LINK RESOLVER<br>PRIVATE INSTANCE • LOCAL CONTROL</small></aside>
<main><div class="top"><div><div class="eyebrow">SYSTEM OVERVIEW</div><h1>Bot Control Center</h1><p>Manage your Discord connection and monitor resolver activity.</p></div><div class="pill"><i class="dot" id="dot"></i><span id="state">Checking connection…</span></div></div>
<div class="grid">
<section class="card status"><div class="cardhead"><h2>DISCORD GATEWAY</h2><span class="sub" id="identity">NOT CONNECTED</span></div><div class="big" id="botname">Bot is offline</div><p id="detail">Connect your Discord bot to start receiving slash commands.</p><div class="actions"><button class="primary" id="start" onclick="action('start')">Start bot</button><button id="restart" onclick="action('restart')">Restart</button><button id="stop" onclick="action('stop')">Stop bot</button></div></section>
<section class="card connect"><div class="cardhead"><h2>CONNECT DISCORD BOT</h2><span class="sub">TOKEN SETUP</span></div><label for="token">DISCORD BOT TOKEN</label><input id="token" type="password" placeholder="Paste bot token here" autocomplete="new-password"><button class="primary" style="width:100%" onclick="connectBot()">Save &amp; connect</button><p class="hint">Token is encrypted on the server and never sent back to this page. Keep it private. Use a bot token from Discord Developer Portal.</p><div id="connectmsg" class="sub"></div></section>
<div class="card metric"><div class="sub">TOTAL REQUESTS</div><div class="big" id="total">—</div><div class="sub">All-time resolver usage</div></div>
<div class="card metric"><div class="sub">GUILD COUNT</div><div class="big" id="guilds">—</div><div class="sub">Servers connected</div></div>
<div class="card metric"><div class="sub">LATENCY</div><div class="big" id="latency">—</div><div class="sub">Discord gateway ping</div></div>
<div class="card metric"><div class="sub">UPTIME</div><div class="big" id="uptime">—</div><div class="sub">Current bot session</div></div>
<section class="card events"><div class="cardhead"><h2>LIVE EVENT STREAM</h2><span class="sub">AUTO REFRESH • 3 SEC</span></div><div class="eventlist" id="events"><div class="muted">Waiting for dashboard events…</div></div></section>
<section class="card config"><div class="cardhead"><h2>RUNTIME INFO</h2></div><p class="sub">APPLICATION</p><div style="margin:8px 0 18px">CANCER666 Link Resolver</div><p class="sub">COMMANDS</p><div style="margin:8px 0 18px">/bypass · /history · /providers · /stats</div><p class="sub">SECURITY</p><div class="ok" style="margin:8px 0">● Encrypted token storage</div><p class="hint">Dashboard uses HTTP Basic authentication. For remote access, put it behind HTTPS and a trusted reverse proxy.</p></section>
</div></main></div>
<script>
async function api(path,body){const r=await fetch(path,{method:body?'POST':'GET',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});const d=await r.json().catch(()=>({error:'Invalid server response'}));if(!r.ok)throw Error(d.error||'Request failed');return d}
function uptime(s){if(!s)return '—';let h=Math.floor(s/3600),m=Math.floor(s%3600/60);return h+'h '+m+'m'}
async function refresh(){try{let d=await api('/api/status');let on=d.connected;document.getElementById('dot').className='dot '+(on?'on':'');document.getElementById('state').textContent=on?'CONNECTED':'OFFLINE';document.getElementById('identity').textContent=d.user||'NOT CONNECTED';document.getElementById('botname').textContent=on?d.user:'Bot is offline';document.getElementById('detail').textContent=on?'Gateway connected and accepting slash commands.':'Connect your Discord bot to start receiving slash commands.';document.getElementById('guilds').textContent=d.guilds;document.getElementById('latency').textContent=d.latency==null?'—':Math.round(d.latency)+' ms';document.getElementById('uptime').textContent=uptime(d.uptime);document.getElementById('total').textContent=d.total;document.getElementById('start').disabled=on;document.getElementById('stop').disabled=!on;document.getElementById('restart').disabled=!on;
let ev=await api('/api/events');document.getElementById('events').innerHTML=ev.items.map(x=>'<div class="event"><span class="time">'+x.time+'</span><span class="'+(x.level==='ERROR'?'bad':x.level==='WARNING'?'warning':'ok')+'">'+x.level+'</span><span>'+escapeHtml(x.message)+'</span></div>').join('')||'<div class="muted">No events yet.</div>';
}catch(e){document.getElementById('state').textContent='DASHBOARD ERROR';}}
function escapeHtml(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function connectBot(){let t=document.getElementById('token').value.trim(),m=document.getElementById('connectmsg');if(!t){m.textContent='Paste your Discord bot token first.';return}try{await api('/api/connect',{token:t});document.getElementById('token').value='';m.textContent='Token saved securely. Starting bot…';await refresh()}catch(e){m.textContent=e.message}}
async function action(a){try{await api('/api/'+a,{});await refresh()}catch(e){alert(e.message)}}
refresh();setInterval(refresh,3000);
</script></body></html>"""


class Dashboard:
    def __init__(self, bot, store):
        if not ADMIN_PASSWORD:
            raise RuntimeError("Set DASHBOARD_PASSWORD before starting the dashboard.")
        if not ENCRYPTION_KEY:
            raise RuntimeError("Set TOKEN_ENCRYPTION_KEY (Fernet key) before starting the dashboard.")
        self.bot, self.store = bot, store
        self.fernet = Fernet(ENCRYPTION_KEY.encode())
        self.task = None
        self.started_at = None
        self.events = []
        self.app = web.Application(middlewares=[self.auth])
        self.app.router.add_get("/", self.index)
        self.app.router.add_get("/api/status", self.status)
        self.app.router.add_get("/api/events", self.get_events)
        self.app.router.add_post("/api/connect", self.connect)
        self.app.router.add_post("/api/start", self.start)
        self.app.router.add_post("/api/stop", self.stop)
        self.app.router.add_post("/api/restart", self.restart)

    @web.middleware
    async def auth(self, request, handler):
        header = request.headers.get("Authorization", "")
        try:
            scheme, encoded = header.split(" ", 1)
            user, password = base64.b64decode(encoded).decode().split(":", 1)
        except Exception:
            return web.Response(status=401, headers={"WWW-Authenticate": 'Basic realm="CANCER666 Dashboard"'})
        if scheme.lower() != "basic" or not hmac.compare_digest(password, ADMIN_PASSWORD):
            return web.Response(status=401, headers={"WWW-Authenticate": 'Basic realm="CANCER666 Dashboard"'})
        return await handler(request)

    def log_event(self, message, level="INFO"):
        self.events.insert(0, {"time": time.strftime("%H:%M:%S"), "level": level, "message": str(message)[:240]})
        self.events[:] = self.events[:80]

    async def index(self, request):
        return web.Response(text=PAGE, content_type="text/html")

    def read_token(self):
        try:
            return self.fernet.decrypt(TOKEN_FILE.read_bytes()).decode()
        except (OSError, InvalidToken):
            return ""

    async def connect(self, request):
        try:
            data = await request.json()
            token = str(data.get("token", "")).strip()
            if len(token) < 40 or len(token) > 200:
                raise ValueError("Token format looks invalid.")
            TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
            TOKEN_FILE.write_bytes(self.fernet.encrypt(token.encode()))
            try:
                TOKEN_FILE.chmod(0o600)
            except OSError:
                pass
            self.log_event("Discord token encrypted and saved.")
            await self._start(token)
            return web.json_response({"ok": True})
        except (ValueError, json.JSONDecodeError) as exc:
            return web.json_response({"error": str(exc)}, status=400)
        except Exception as exc:
            self.log_event("Bot connection failed: " + str(exc), "ERROR")
            return web.json_response({"error": "Could not connect bot: " + str(exc)[:180]}, status=400)

    async def _start(self, token=None):
        if self.task and not self.task.done():
            return
        token = token or self.read_token()
        if not token:
            raise ValueError("No saved bot token. Paste one above.")
        self.task = asyncio.create_task(self.bot.start(token))
        self.started_at = time.time()
        await asyncio.sleep(0.8)
        if self.task.done():
            exc = self.task.exception()
            if exc:
                raise RuntimeError(str(exc))
        self.log_event("Discord bot connection started.")

    async def start(self, request):
        try:
            await self._start()
            return web.json_response({"ok": True})
        except Exception as exc:
            return web.json_response({"error": str(exc)}, status=400)

    async def stop(self, request):
        if self.bot.is_ready():
            await self.bot.close()
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        self.log_event("Bot stopped by dashboard.", "WARNING")
        return web.json_response({"ok": True})

    async def restart(self, request):
        await self.stop(request)
        try:
            await self._start()
            return web.json_response({"ok": True})
        except Exception as exc:
            return web.json_response({"error": str(exc)}, status=400)

    async def status(self, request):
        try:
            stats = await self.store.stats()
            total = stats.get("total", 0)
        except Exception:
            total = 0
        ready = self.bot.is_ready()
        return web.json_response({
            "connected": ready,
            "user": str(self.bot.user) if ready else None,
            "guilds": len(self.bot.guilds) if ready else 0,
            "latency": self.bot.latency * 1000 if ready else None,
            "uptime": int(time.time() - self.started_at) if ready and self.started_at else 0,
            "total": total,
        })

    async def get_events(self, request):
        return web.json_response({"items": self.events})

    async def run(self):
        runner = web.AppRunner(self.app)
        await runner.setup()
        site = web.TCPSite(runner, HOST, PORT)
        await site.start()
        self.log_event(f"Dashboard listening on http://{HOST}:{PORT}")
        log.info("Dashboard listening on http://%s:%s", HOST, PORT)
        token = self.read_token()
        if token:
            try:
                await self._start(token)
            except Exception as exc:
                self.log_event("Saved token could not connect: " + str(exc), "ERROR")
        await asyncio.Event().wait()
