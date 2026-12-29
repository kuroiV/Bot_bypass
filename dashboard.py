"""Authenticated dashboard for securely connecting and monitoring one Discord bot."""
from __future__ import annotations

import asyncio
import base64
import hmac
import ipaddress
import json
import logging
import math
import os
import platform
import time
import tempfile
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

import discord
from aiohttp import web
from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger("cancer666.dashboard")
EVENTS = deque(maxlen=150)


class DashboardLogHandler(logging.Handler):
    def emit(self, record):
        EVENTS.appendleft({
            "time": time.strftime("%H:%M:%S", time.localtime(record.created)),
            "level": record.levelname,
            "message": self.format(record)[:300],
        })


if not any(isinstance(handler, DashboardLogHandler) for handler in logging.getLogger().handlers):
    logging.getLogger().addHandler(DashboardLogHandler())


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bot Bypass • Control Center</title>
<style>
:root{color-scheme:dark;--bg:#090a0d;--panel:#11141b;--panel2:#181c25;--line:#282e3a;--muted:#8992a3;--text:#f3f5f8;--red:#f04452;--green:#39d99a;--amber:#f1b64c}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px Inter,system-ui,-apple-system,Segoe UI,sans-serif}
.shell{display:grid;grid-template-columns:224px minmax(0,1fr);min-height:100vh}.side{position:sticky;top:0;height:100vh;padding:20px 13px;background:#0d0f14;border-right:1px solid var(--line)}
.brand{display:flex;align-items:center;gap:10px;padding:3px 8px 22px;font-weight:850;letter-spacing:.08em}.mark{width:34px;height:34px;border-radius:10px;background:linear-gradient(145deg,#ff5965,#a71929);display:grid;place-items:center}
.navlabel{padding:15px 10px 7px;color:#626c80;font-size:10px;font-weight:800;letter-spacing:.14em}.nav{display:flex;gap:11px;align-items:center;padding:10px 11px;margin:3px 0;border-radius:8px;color:#aeb6c5;text-decoration:none}.nav.active,.nav:hover{background:#25171c;color:#fff}.nav.active{box-shadow:inset 2px 0 var(--red)}
main{min-width:0;padding:24px clamp(14px,3vw,38px)}.top{display:flex;align-items:center;justify-content:space-between;gap:14px;margin-bottom:24px}.eyebrow{color:var(--red);font-size:10px;font-weight:850;letter-spacing:.16em}.h1{font-size:25px;font-weight:800;margin:5px 0}.small{color:var(--muted);font-size:12px}.pill{display:inline-flex;align-items:center;gap:7px;border:1px solid var(--line);background:#151922;border-radius:99px;padding:7px 11px;color:#c2cad7;font-size:12px}.dot{width:7px;height:7px;border-radius:50%;background:#687184}.dot.on{background:var(--green);box-shadow:0 0 10px #39d99a88}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px;min-width:0}.bars{display:flex;align-items:end;gap:10px;height:116px;padding:12px 4px 0}.barcol{flex:1;display:flex;flex-direction:column;align-items:center;gap:6px;min-width:0}.bartrack{height:82px;width:100%;display:flex;align-items:end;background:#1a202b;border-radius:5px;overflow:hidden}.barfill{width:100%;min-height:2px;background:linear-gradient(180deg,#ff6874,#b51d31);border-radius:5px 5px 0 0}.barlabel{font-size:10px;color:var(--muted)}.barvalue{font-size:10px;color:#d6dce6}.metric{font-size:25px;font-weight:800;margin:11px 0 4px}.section{margin-top:14px}.sectionhead{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:12px}.sectionhead h2,.card h2{font-size:14px;margin:0}.split{display:grid;grid-template-columns:1.15fr .85fr;gap:12px}.botrow{display:flex;align-items:center;gap:13px}.avatar{width:48px;height:48px;border-radius:14px;background:#252b37;display:grid;place-items:center;font-weight:800;font-size:20px}.botname{font-weight:800;font-size:16px}.field{display:flex;flex-direction:column;gap:7px;margin:14px 0}.field label{font-size:11px;color:#bac2d0;font-weight:750;letter-spacing:.05em}.field input,.field textarea{width:100%;border:1px solid #333b49;background:#090c12;color:white;padding:12px;border-radius:8px;outline:none;font:inherit;resize:vertical}.field textarea:focus{border-color:var(--red)}.field input:focus{border-color:var(--red)}
button{cursor:pointer;border:1px solid #343b49;background:#202632;color:var(--text);padding:9px 12px;border-radius:8px;font-weight:700}button:hover{filter:brightness(1.12)}button.primary{background:var(--red);border-color:var(--red);color:white}button.good{background:#123b2d;border-color:#1d684b;color:#9af0c3}button:disabled{opacity:.45;cursor:not-allowed}.actions{display:flex;gap:8px;flex-wrap:wrap}.notice{padding:11px 12px;border-radius:8px;background:#1a202b;color:#b9c3d2;font-size:12px;line-height:1.55}.page{display:none}.page.show{display:block}.tablewrap{overflow:auto}table{border-collapse:collapse;width:100%;font-size:12px}th,td{text-align:left;padding:10px 9px;border-bottom:1px solid var(--line);white-space:nowrap}th{color:#7e899c;font-weight:750}.log{font:12px ui-monospace,monospace;color:#b5bfce;padding:8px 0;border-bottom:1px solid #242a34;overflow-wrap:anywhere}.tag{border-radius:6px;padding:3px 6px;font-size:10px;background:#222936;color:#c3ccda}.hidden{display:none!important}.toast{position:fixed;right:16px;bottom:16px;background:#202938;border:1px solid #3a465a;padding:12px 15px;border-radius:9px;max-width:90vw;z-index:10}
@media(max-width:900px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.split{grid-template-columns:1fr}}
@media(max-width:650px){.shell{grid-template-columns:1fr}.side{position:relative;height:auto;padding:10px;border-right:0;border-bottom:1px solid var(--line)}.brand{padding:0 5px 9px}.navs{display:flex;gap:3px;overflow:auto}.nav{white-space:nowrap;padding:9px}.nav span{display:none}.navlabel{display:none}main{padding:16px 12px}.top{align-items:flex-start;flex-direction:column}.card{padding:13px}.metric{font-size:22px}}
</style></head><body><div class="shell">
<aside class="side"><div class="brand"><div class="mark">B</div><div>BOT BYPASS<div class="small">CONTROL CENTER</div></div></div>
<div class="navlabel">WORKSPACE</div><div class="navs">
<a class="nav active" href="#overview" data-page="overview">◫ <span>Overview</span></a>
<a class="nav" href="#connect" data-page="connect">⌁ <span>Connect Bot</span></a>
<a class="nav" href="#monitor" data-page="monitor">◉ <span>Monitoring</span></a>
<a class="nav" href="#settings" data-page="settings">⚙ <span>Bypass Settings</span></a>
<a class="nav" href="#commands" data-page="commands">⌘ <span>Commands</span></a>
<a class="nav" href="#servers" data-page="servers">▦ <span>Servers</span></a>
<a class="nav" href="#history" data-page="history">◷ <span>History & Logs</span></a>
<a class="nav" href="#security" data-page="security">⬡ <span>Security</span></a>
<a class="nav" href="#system" data-page="system">▤ <span>System</span></a></div>
<div class="navlabel">INSTANCE</div><div class="notice">Single bot instance<br><span class="small">Multi-bot management is not enabled yet.</span></div></aside>
<main><header class="top"><div><div class="eyebrow">DISCORD AUTOMATION / CONTROL</div><div class="h1" id="pagetitle">Overview</div><div class="small">Manage your resolver bot from one place.</div></div><div class="actions"><span class="pill"><i class="dot" id="topdot"></i><span id="topstatus">Checking status…</span></span><button onclick="refresh()">↻ Refresh</button></div></header>

<section class="page show" id="page-overview"><div class="grid">
<div class="card"><div class="small">BOT STATUS</div><div class="metric" id="mstatus">—</div><div class="small">Discord gateway</div></div>
<div class="card"><div class="small">SERVERS</div><div class="metric" id="mguilds">0</div><div class="small">Guilds connected</div></div>
<div class="card"><div class="small">LATENCY</div><div class="metric" id="mping">—</div><div class="small">Gateway heartbeat</div></div>
<div class="card"><div class="small">TOTAL REQUESTS</div><div class="metric" id="mrequests">0</div><div class="small">Resolver requests<div class="card section"><div class="sectionhead"><h2>Usage · last 7 days</h2><span class="small">Resolver requests per day</span></div><div class="bars" id="dailychart"><div class="small">Loading usage…</div></div></div><div class="card section"><div class="sectionhead"><h2>Provider performance</h2><span class="small">Success, failures and average resolver time</span></div><div class="grid" style="grid-template-columns:repeat(3,minmax(0,1fr))"><div><div class="small">AVG RESOLUTION</div><div class="metric" id="avgduration">—</div></div><div><div class="small">SUCCESSFUL</div><div class="metric" id="successfultotal">0</div></div><div><div class="small">UNSUCCESSFUL</div><div class="metric" id="failedtotal">0</div></div></div><div class="tablewrap"><table><thead><tr><th>PROVIDER</th><th>TOTAL</th><th>SUCCESS</th><th>FAILED</th><th>AVG TIME</th></tr></thead><tbody id="providerrows"><tr><td colspan="5" class="small">No provider data yet.</td></tr></tbody></table></div></div><div class="sectionhead" style="margin-top:18px"><h3>Provider health · last 24 hours</h3><span class="small">Based on real resolver outcomes</span></div><div class="tablewrap"><table><thead><tr><th>PROVIDER</th><th>HEALTH</th><th>ATTEMPTS</th><th>SUCCESS RATE</th><th>LAST RESULT</th><th>LAST ATTEMPT</th></tr></thead><tbody id="healthrows"><tr><td colspan="6" class="small">No provider activity in the last 24 hours.</td></tr></tbody></table></div>
<div class="split section"><div class="card"><div class="sectionhead"><h2>Discord connection</h2><button onclick="showPage('connect')">Manage</button></div><div class="botrow"><div class="avatar" id="botavatar">B</div><div><div class="botname" id="botname">No bot connected</div><div class="small" id="botdetail">Connect a token to get started</div></div></div><div class="row section"><span class="small">Uptime</span><b id="uptime">—</b></div><div class="row section"><span class="small">Last successful connection</span><b id="lastconnect">Never</b></div><div class="row section"><span class="small">Last connection error</span><b id="lasterror">None</b></div><div class="row section"><span class="small">Connection</span><span class="pill"><i class="dot" id="botdot"></i><span id="botstate">Disconnected</span></span></div></div>
<div class="card"><div class="sectionhead"><h2>Quick actions</h2></div><div class="actions"><button class="primary" onclick="showPage('connect')">Connect bot</button><button onclick="disconnectBot()">Disconnect</button><button onclick="refresh()">Refresh status</button></div><p class="small">Connect or disconnect the bot without editing source code.</p></div></div>
<div class="card section"><div class="sectionhead"><h2>Recent system events</h2><button onclick="showPage('monitor')">View all</button></div><div id="recentlogs"><div class="small">No events yet.</div></div></div></section>

<section class="page" id="page-connect"><div class="card"><div class="eyebrow">DISCORD AUTHENTICATION</div><h2 style="margin-top:6px">Connect your Discord bot</h2><p class="small">Paste the Bot Token from Discord Developer Portal. The server encrypts it before saving. The token is never returned to this page.</p>
<div class="field"><label for="token">DISCORD BOT TOKEN</label><input id="token" type="password" autocomplete="new-password" placeholder="Paste Discord bot token here"></div>
<div class="actions"><button class="primary" id="connectbtn" onclick="connectBot()">Save & Connect Bot</button><button onclick="disconnectBot()">Disconnect</button><button class="danger" onclick="forgetSavedToken()">Forget Saved Token</button></div>
<div class="notice section">Disconnect stops the running bot but keeps its encrypted token for automatic reconnect on restart. Forget Saved Token stops the bot and permanently deletes the saved encrypted token. Use a Discord Bot Token, not your personal account token. Keep this dashboard private. For remote access, use HTTPS behind a trusted reverse proxy.</div><div class="row section"><span class="small">Current connection</span><b id="connectstate">Not connected</b></div></div></section>

<section class="page" id="page-monitor"><div class="card section"><div class="sectionhead"><h2>Live resolver requests</h2><span class="small" id="activecount">0 active</span></div><div class="tablewrap"><table><thead><tr><th>REQUEST</th><th>PROVIDER</th><th>HOST</th><th>ELAPSED</th></tr></thead><tbody id="activerequests"><tr><td colspan="4" class="small">No requests currently running.</td></tr></tbody></table></div></div><div class="grid"><div class="card"><div class="small">STATUS</div><div class="metric" id="sstatus">—</div></div><div class="card"><div class="small">UPTIME</div><div class="metric" id="suptime">—</div></div><div class="card"><div class="small">LATENCY</div><div class="metric" id="sping">—</div></div><div class="card"><div class="small">GUILDS</div><div class="metric" id="sguilds">0</div></div></div><div class="card section"><div class="sectionhead"><h2>Recent events • auto-refresh every 5s</h2><button onclick="refresh()">Refresh logs</button></div><div class="field"><label for="loglevel">FILTER SEVERITY</label><select id="loglevel" onchange="renderLogs()"><option value="ALL">All events</option><option value="ERROR">Errors</option><option value="WARNING">Warnings</option><option value="INFO">Info</option></select></div><div id="alllogs"><div class="small">Waiting for events…</div></div></div></section>

<section class="page" id="page-settings"><div class="card"><h2>Resolver configuration</h2><p class="small">Timeout and redirect limits apply immediately to new requests. Concurrent limit remains controlled by .env.</p><div class="field"><label for="settingtimeout">REQUEST TIMEOUT (SECONDS)</label><input id="settingtimeout" type="number" min="2" max="45" step="1" value="12"></div><div class="field"><label for="settingredirects">MAXIMUM REDIRECTS</label><input id="settingredirects" type="number" min="1" max="20" step="1" value="10"></div><div class="sectionhead"><h2>Rate limit manager</h2><span class="small">Applies immediately and survives restart</span></div><div class="grid" style="grid-template-columns:repeat(2,minmax(0,1fr))"><div class="field"><label for="ratelimit">MAX REQUESTS PER USER</label><input id="ratelimit" type="number" min="1" max="100" step="1" value="5"></div><div class="field"><label for="ratewindow">WINDOW (SECONDS)</label><input id="ratewindow" type="number" min="5" max="3600" step="5" value="60"></div></div><div class="actions"><button class="primary" onclick="saveResolverSettings()">Save all settings</button><button onclick="refresh()">Reload values</button></div><div class="row section"><span>Concurrent resolves</span><b id="concurrentval">—</b></div><div class="notice section">Rate limits are scoped per user and server (DMs use a separate scope). Existing resolver safeguards remain active. Settings are stored in the local SQLite database.</div><div class="section"><div class="sectionhead"><h2>Configuration backup</h2><span class="small">JSON · secrets excluded</span></div><p class="small">Export resolver limits and access rules, or restore them from a previous backup. Discord tokens and dashboard credentials are never included.</p><div class="actions"><button onclick="exportConfig()">Export configuration</button><label class="pill" for="configfile" style="cursor:pointer">Choose backup JSON</label><input id="configfile" type="file" accept="application/json,.json" hidden onchange="importConfig(this)"></div></div><div class="section"><div class="sectionhead"><h2>Access control</h2><span class="small">Deny rules override allow rules</span></div><div class="grid" style="grid-template-columns:repeat(2,minmax(0,1fr))"><div class="field"><label for="allowusers">WHITELIST USERS · DISCORD IDs</label><textarea id="allowusers" rows="4" placeholder="One Discord user ID per line"></textarea></div><div class="field"><label for="allowguilds">WHITELIST SERVERS · DISCORD IDs</label><textarea id="allowguilds" rows="4" placeholder="One server ID per line"></textarea></div><div class="field"><label for="denyusers">BLACKLIST USERS · DISCORD IDs</label><textarea id="denyusers" rows="4" placeholder="One Discord user ID per line"></textarea></div><div class="field"><label for="denyguilds">BLACKLIST SERVERS · DISCORD IDs</label><textarea id="denyguilds" rows="4" placeholder="One server ID per line"></textarea></div></div><div class="actions"><button class="primary" onclick="saveAccessPolicy()">Save access rules</button></div><div class="notice section">Whitelist users or servers skip the request quota. Blacklisted users or servers cannot use /bypass. IDs must be 17–20 digits; each list supports up to 500 entries. A blacklist entry always takes priority.</div></div><div class="section"><div class="sectionhead"><h2>Recently rate-limited users</h2><span class="small">Latest 100 rejected requests · IDs masked</span></div><div class="tablewrap"><table><thead><tr><th>TIME</th><th>USER</th><th>SCOPE</th><th>RETRY AFTER</th></tr></thead><tbody id="blockedrows"><tr><td colspan="4" class="small">No blocked requests recorded.</td></tr></tbody></table></div></div></div></section>

<section class="page" id="page-commands"><div class="card"><h2>Slash commands</h2><div class="tablewrap"><table><thead><tr><th>COMMAND</th><th>DESCRIPTION</th><th>ACCESS</th></tr></thead><tbody><tr><td>/bypass</td><td>Resolve a supported public URL</td><td><span class="tag">Everyone</span></td></tr><tr><td>/history</td><td>Show your recent resolutions</td><td><span class="tag">User</span></td></tr><tr><td>/providers</td><td>List recognized providers</td><td><span class="tag">Everyone</span></td></tr><tr><td>/stats</td><td>Show resolver usage statistics</td><td><span class="tag">Manage Server</span></td></tr></tbody></table></div><p class="small">Command definitions are in main.py and sync when the bot connects.</p></div></section>

<section class="page" id="page-servers"><div class="card"><h2>Connected Discord servers</h2><div class="tablewrap"><table><thead><tr><th>SERVER</th><th>SERVER ID</th><th>MEMBERS</th></tr></thead><tbody id="guildrows"><tr><td colspan="3" class="small">Connect the bot to view servers.</td></tr></tbody></table></div></div></section>

<section class="page" id="page-history"><div class="card"><div class="sectionhead"><h2>Recent resolver history</h2><div class="actions"><button onclick="loadHistory()">↻ Reload</button><button onclick="exportHistory()">Export CSV</button><button class="danger" onclick="clearHistory()">Clear history</button></div></div><div class="field"><label for="historysearch">SEARCH HISTORY</label><input id="historysearch" type="search" placeholder="Filter provider, status, URL…" oninput="renderHistory()"></div><div class="small" id="historycount">No records loaded.</div><div class="tablewrap"><table><thead><tr><th>TIME</th><th>PROVIDER</th><th>STATUS</th><th>SOURCE</th><th>DESTINATION</th></tr></thead><tbody id="historyrows"><tr><td colspan="5" class="small">No history loaded.</td></tr></tbody></table></div></div></section>

<section class="page" id="page-security"><div class="card"><h2>Security status</h2><div class="row section"><span>Dashboard authentication</span><span class="tag">HTTP Basic Auth</span></div><div class="row section"><span>Token storage</span><span class="tag">Fernet encrypted</span></div><div class="row section"><span>Token returned to browser</span><span class="tag">Never</span></div><div class="row section"><span>Default bind address</span><span class="tag">127.0.0.1</span></div><div class="notice section">Keep DASHBOARD_PASSWORD and TOKEN_ENCRYPTION_KEY private. Back up the encryption key securely. Without it, saved tokens cannot be decrypted.</div></div><div class="card section"><div class="sectionhead"><h2>Admin audit log</h2><div class="actions"><button onclick="loadAudit()">↻ Reload</button><button onclick="exportAudit()">Export CSV</button></div></div><p class="small">Records successful dashboard changes, including bot token lifecycle and resolver/access settings. Secrets and raw Discord IDs are never stored here. Keeps the latest 1,000 events.</p><div class="grid" style="grid-template-columns:1.5fr 1fr"><div class="field"><label for="auditsearch">SEARCH AUDIT LOG</label><input id="auditsearch" type="search" placeholder="Search actor, action, target…" oninput="renderAudit()"></div><div class="field"><label for="auditfilter">FILTER ACTION</label><select id="auditfilter" onchange="renderAudit()"><option value="ALL">All actions</option><option value="BOT_TOKEN_CONNECTED">Token connected</option><option value="BOT_DISCONNECTED">Bot disconnected</option><option value="BOT_TOKEN_FORGOTTEN">Token forgotten</option><option value="SETTINGS_UPDATED">Settings updated</option><option value="RESOLVER_HISTORY_CLEARED">History cleared</option></select></div></div><div class="small" id="auditcount">No records loaded.</div><div class="tablewrap"><table><thead><tr><th>TIME</th><th>ACTOR</th><th>ACTION</th><th>TARGET</th><th>DETAILS</th></tr></thead><tbody id="auditrows"><tr><td colspan="5" class="small">Loading audit events…</td></tr></tbody></table></div></div></section>

<section class="page" id="page-system"><div class="grid"><div class="card"><div class="small">PYTHON</div><div class="metric" id="pyver">—</div></div><div class="card"><div class="small">PLATFORM</div><div class="metric" style="font-size:17px" id="platform">—</div></div><div class="card"><div class="small">DATABASE</div><div class="metric" style="font-size:17px">SQLite</div></div><div class="card"><div class="small">PROCESS</div><div class="metric" style="font-size:17px">Active</div></div></div><div class="card section"><h2>Runtime controls</h2><p class="small">Stop or start the bot from Connect Bot. Restart the dashboard process from the terminal to reload code or environment changes.</p><div class="actions"><button class="danger" onclick="disconnectBot()">Stop bot</button><button onclick="refresh()">Refresh runtime</button></div></div></section>
</main></div><div class="toast hidden" id="toast"></div>
<script>
const $=id=>document.getElementById(id);
function toast(s){$('toast').textContent=s;$('toast').classList.remove('hidden');setTimeout(()=>$('toast').classList.add('hidden'),3500)}
async function api(path,body){const r=await fetch(path,{method:body?'POST':'GET',headers:body?{'Content-Type':'application/json'}:{'Accept':'application/json'},body:body?JSON.stringify(body):undefined});const d=await r.json().catch(()=>({}));if(!r.ok)throw Error(d.error||('HTTP '+r.status));return d}
function esc(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function short(v){v=String(v??'');return v.length>54?v.slice(0,51)+'…':v}
let eventItems=[];function logline(x){return '<div class="log"><span class="small">'+esc(x.time)+'</span> <b>'+esc(x.level)+'</b> '+esc(x.message)+'</div>'}function renderLogs(){const level=$('loglevel')?.value||'ALL';const items=eventItems.filter(x=>level==='ALL'||x.level===level);$('alllogs').innerHTML=items.length?items.map(logline).join(''):'<div class="small">No events at this severity.</div>';}
function renderDaily(items){const days=Array.isArray(items)?items:[];const max=Math.max(1,...days.map(x=>Number(x.amount)||0));$('dailychart').innerHTML=days.length?days.map(x=>{const n=Number(x.amount)||0;const h=n?Math.max(4,Math.round(n/max*100)):2;return '<div class="barcol"><span class="barvalue">'+n+'</span><div class="bartrack"><div class="barfill" style="height:'+h+'%"></div></div><span class="barlabel">'+esc(String(x.day).slice(5))+'</span></div>'}).join(''):'<div class="small">No usage data yet.</div>'}
function renderActiveRequests(items){const rows=Array.isArray(items)?items:[];$('activecount').textContent=rows.length+' active';$('activerequests').innerHTML=rows.length?rows.map(x=>'<tr><td><code>'+esc(x.id)+'</code></td><td>'+esc(x.provider)+'</td><td>'+esc(x.host)+'</td><td>'+Number(x.elapsed_ms||0)+' ms</td></tr>').join(''):'<tr><td colspan="4" class="small">No requests currently running.</td></tr>'}
function renderProviders(stats){const p=stats?.performance||{};$('avgduration').textContent=(Number(p.avg_duration_ms)||0)+' ms';$('successfultotal').textContent=Number(p.successful)||0;$('failedtotal').textContent=Number(p.failed)||0;const rows=Array.isArray(stats?.providers)?stats.providers:[];$('providerrows').innerHTML=rows.length?rows.map(x=>'<tr><td>'+esc(x.provider)+'</td><td>'+Number(x.amount||0)+'</td><td>'+Number(x.successful||0)+'</td><td>'+Number(x.failed||0)+'</td><td>'+Number(x.avg_duration_ms||0)+' ms</td></tr>').join(''):'<tr><td colspan="5" class="small">No provider data yet.</td></tr>'}const health=Array.isArray(stats?.provider_health)?stats.provider_health:[];$('healthrows').innerHTML=health.length?health.map(x=>'<tr><td>'+esc(x.provider)+'</td><td><span class="pill">'+esc(String(x.health||'UNKNOWN').replaceAll('_',' '))+'</span></td><td>'+Number(x.attempts_24h||0)+'</td><td>'+Number(x.success_rate_24h||0)+'%</td><td>'+esc(x.last_status||'—')+'</td><td>'+esc(x.last_attempt||'—')+'</td></tr>').join(''):'<tr><td colspan="6" class="small">No provider activity in the last 24 hours.</td></tr>'}
function showPage(p){document.querySelectorAll('.page').forEach(x=>x.classList.remove('show'));$('page-'+p).classList.add('show');document.querySelectorAll('.nav').forEach(x=>x.classList.toggle('active',x.dataset.page===p));$('pagetitle').textContent=({overview:'Overview',connect:'Connect Bot',monitor:'Monitoring',settings:'Bypass Settings',commands:'Commands',servers:'Servers',history:'History & Logs',security:'Security',system:'System'})[p]||p;location.hash=p;if(p==='history')loadHistory();if(p==='security')loadAudit()}
document.querySelectorAll('.nav').forEach(a=>a.addEventListener('click',e=>{e.preventDefault();showPage(a.dataset.page)}));
async function connectBot(){const token=$('token').value.trim();if(!token){toast('Enter a bot token first.');return}const b=$('connectbtn');b.disabled=true;b.textContent='Connecting…';try{const d=await api('/api/connect',{token});$('token').value='';toast(d.message||'Connection request accepted.');await refresh()}catch(e){toast(e.message)}finally{b.disabled=false;b.textContent='Save & Connect Bot'}}
async function saveResolverSettings(){const timeout=Number($('settingtimeout').value),max_redirects=Number($('settingredirects').value),rate_limit=Number($('ratelimit').value),rate_window=Number($('ratewindow').value);try{const d=await api('/api/settings',{timeout,max_redirects,rate_limit,rate_window});toast(d.message||'Settings saved.');await refresh()}catch(e){toast(e.message)}}
function idList(id){return $(''+id).value.split(/[\s,]+/).map(x=>x.trim()).filter(Boolean)}
async function saveAccessPolicy(){const whitelist_users=idList('allowusers'),whitelist_guilds=idList('allowguilds'),blacklist_users=idList('denyusers'),blacklist_guilds=idList('denyguilds');try{const d=await api('/api/settings',{whitelist_users,whitelist_guilds,blacklist_users,blacklist_guilds});toast(d.message||'Access rules saved.');await refresh()}catch(e){toast(e.message)}}
async function exportConfig(){try{const r=await fetch('/api/config/export',{headers:{'Accept':'application/json'}});if(!r.ok)throw Error('Could not export configuration.');const blob=await r.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='bot-bypass-config.json';document.body.appendChild(a);a.click();a.remove();URL.revokeObjectURL(url);toast('Configuration backup exported.')}catch(e){toast(e.message)}}
async function importConfig(input){const file=input.files?.[0];if(!file)return;if(file.size>256*1024){toast('Backup file is too large (max 256 KB).');input.value='';return}if(!confirm('Restore settings from this backup? Current resolver and access settings will be replaced.')){input.value='';return}try{const backup=JSON.parse(await file.text());const d=await api('/api/config/import',backup);toast(d.message||'Configuration restored.');await refresh()}catch(e){toast(e.message)}finally{input.value=''}}

async function disconnectBot(){try{const d=await api('/api/disconnect',{});toast(d.message);await refresh()}catch(e){toast(e.message)}}
async function forgetSavedToken(){if(!confirm('This will stop the bot and permanently delete its saved encrypted token. Continue?'))return;try{const d=await api('/api/token/forget',{});toast(d.message);await refresh()}catch(e){toast(e.message)}}
let historyItems=[];
function renderHistory(){const q=($('historysearch')?.value||'').trim().toLowerCase();const items=historyItems.filter(x=>[x.created_at,x.provider,x.status,x.original_url,x.destination_url].some(v=>String(v??'').toLowerCase().includes(q)));$('historycount').textContent=items.length+' of '+historyItems.length+' records';$('historyrows').innerHTML=items.length?items.map(x=>'<tr><td>'+esc(x.created_at)+'</td><td>'+esc(x.provider)+'</td><td>'+esc(x.status)+'</td><td title="'+esc(x.original_url)+'">'+esc(short(x.original_url))+'</td><td title="'+esc(x.destination_url)+'">'+esc(short(x.destination_url))+'</td></tr>').join(''):'<tr><td colspan="5" class="small">No matching history.</td></tr>'}
async function loadHistory(){try{const d=await api('/api/history');historyItems=Array.isArray(d.items)?d.items:[];renderHistory()}catch(e){toast(e.message)}}
let auditItems=[];
function renderAudit(){const q=($('auditsearch')?.value||'').trim().toLowerCase(),action=$('auditfilter')?.value||'ALL';const rows=auditItems.filter(x=>(action==='ALL'||x.action===action)&&[x.created_at,x.actor,x.action,x.target,x.details].some(v=>String(v??'').toLowerCase().includes(q)));$('auditcount').textContent=rows.length+' of '+auditItems.length+' events';$('auditrows').innerHTML=rows.length?rows.map(x=>'<tr><td>'+esc(x.created_at)+'</td><td>'+esc(x.actor)+'</td><td><span class="tag">'+esc(x.action)+'</span></td><td>'+esc(x.target)+'</td><td style="white-space:normal;min-width:220px">'+esc(x.details)+'</td></tr>').join(''):'<tr><td colspan="5" class="small">No matching admin actions.</td></tr>'}
async function loadAudit(){try{const d=await api('/api/audit');auditItems=Array.isArray(d.items)?d.items:[];renderAudit()}catch(e){toast(e.message)}}
function exportAudit(){if(!auditItems.length){toast('No audit events to export.');return}const columns=['created_at','actor','action','target','details'];const safe=v=>{let s=String(v??'');if(/^[\s]*[=+\-@\t\r]/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"'};const csv=[columns.join(','),...auditItems.map(x=>columns.map(k=>safe(x[k])).join(','))].join('\r\n');const blob=new Blob(['\uFEFF',csv],{type:'text/csv;charset=utf-8'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='bot-bypass-audit.csv';document.body.appendChild(a);a.click();a.remove();URL.revokeObjectURL(url);toast('Audit CSV export started.')}
function exportHistory(){if(!historyItems.length){toast('No history to export.');return}const columns=['created_at','provider','status','original_url','destination_url'];const safe=v=>{let s=String(v??'');if(/^[\s]*[=+\-@\t\r]/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"'};const csv=[columns.join(','),...historyItems.map(x=>columns.map(k=>safe(x[k])).join(','))].join('\r\n');const blob=new Blob(['\uFEFF',csv],{type:'text/csv;charset=utf-8'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='bot-bypass-history.csv';document.body.appendChild(a);a.click();a.remove();URL.revokeObjectURL(url);toast('CSV export started.')}

async function clearHistory(){if(!confirm('Permanently clear all resolver history and reset usage totals?'))return;try{const d=await api('/api/history/clear',{});toast(d.message||'History cleared.');await loadHistory();await refresh()}catch(e){toast(e.message)}}
async function refresh(){try{const d=await api('/api/status');const b=d.bot;renderDaily(d.stats.daily);renderProviders(d.stats);renderActiveRequests(d.active_requests);const blocked=Array.isArray(d.rate_limited)?d.rate_limited:[];$('blockedrows').innerHTML=blocked.length?blocked.map(x=>'<tr><td>'+esc(x.time)+'</td><td>'+esc(x.user)+'</td><td>'+esc(x.scope)+'</td><td>'+Number(x.retry_after||0)+' sec</td></tr>').join(''):'<tr><td colspan="4" class="small">No blocked requests recorded.</td></tr>';$('lastconnect').textContent=d.connection?.last_connected_at||'Never';$('lasterror').textContent=d.connection?.last_error||'None';const on=b.connected;$('mstatus').textContent=on?'ONLINE':'OFFLINE';$('mguilds').textContent=b.guilds;$('mping').textContent=on?Math.round(b.latency*1000)+' ms':'—';$('mrequests').textContent=d.stats.total;$('botname').textContent=b.name||'No bot connected';$('botdetail').textContent=b.id?'ID '+b.id:'Connect a token to get started';$('botavatar').textContent=(b.name||'B').slice(0,1).toUpperCase();$('uptime').textContent=b.uptime||'—';$('botstate').textContent=on?'Connected':'Disconnected';$('connectstate').textContent=on?'Connected':'Not connected';$('topstatus').textContent=on?'Bot online':'Bot offline';$('topdot').className='dot '+(on?'on':'');$('botdot').className='dot '+(on?'on':'');$('sstatus').textContent=on?'ONLINE':'OFFLINE';$('suptime').textContent=b.uptime||'—';$('sping').textContent=on?Math.round(b.latency*1000)+' ms':'—';$('sguilds').textContent=b.guilds;$('timeoutval')&&($('timeoutval').textContent=d.config.timeout+' sec');$('redirectval')&&($('redirectval').textContent=d.config.max_redirects);if($('settingtimeout'))$('settingtimeout').value=d.config.timeout;if($('settingredirects'))$('settingredirects').value=d.config.max_redirects;if($('ratelimit'))$('ratelimit').value=d.config.rate_limit;if($('ratewindow'))$('ratewindow').value=d.config.rate_window;const policy=d.access_policy||{};if($('allowusers'))$('allowusers').value=(policy.whitelist_users||[]).join('\\n');if($('allowguilds'))$('allowguilds').value=(policy.whitelist_guilds||[]).join('\\n');if($('denyusers'))$('denyusers').value=(policy.blacklist_users||[]).join('\\n');if($('denyguilds'))$('denyguilds').value=(policy.blacklist_guilds||[]).join('\\n');$('concurrentval').textContent=d.config.max_concurrent;$('pyver').textContent=d.system.python;$('platform').textContent=d.system.platform;$('guildrows').innerHTML=b.guild_list.length?b.guild_list.map(g=>'<tr><td>'+esc(g.name)+'</td><td>'+esc(g.id)+'</td><td>'+g.members+'</td></tr>').join(''):'<tr><td colspan="3" class="small">No servers available.</td></tr>';$('recentlogs').innerHTML=d.events.slice(0,5).map(logline).join('')||'<div class="small">No events yet.</div>';eventItems=Array.isArray(d.events)?d.events:[];renderLogs();if($('page-security')?.classList.contains('show'))renderAudit(d.audit_events)}catch(e){$('topstatus').textContent='Dashboard error';toast(e.message)}}
const initial=location.hash.slice(1);if(initial&&$('page-'+initial))showPage(initial);refresh();setInterval(refresh,5000);
</script></body></html>"""


class Dashboard:
    def __init__(self, bot, store, resolver=None, request_monitor=None, rate_limiter=None, access_policy=None):
        self.bot = bot
        self.store = store
        self.resolver = resolver
        self.request_monitor = request_monitor
        self.rate_limiter = rate_limiter
        self.access_policy = access_policy
        self.host = os.getenv("DASHBOARD_HOST", "127.0.0.1").strip()
        if not self.host:
            raise ValueError("DASHBOARD_HOST must not be empty")
        try:
            host_ip = ipaddress.ip_address(self.host.strip("[]"))
            is_loopback = host_ip.is_loopback
        except ValueError:
            is_loopback = self.host.lower() == "localhost"
        self.remote_binding = not is_loopback
        allow_remote = os.getenv("DASHBOARD_ALLOW_REMOTE", "").strip().lower() in {"1", "true", "yes"}
        if self.remote_binding and not allow_remote:
            raise ValueError(
                "Non-loopback dashboard binding requires DASHBOARD_ALLOW_REMOTE=true "
                "and a trusted HTTPS reverse proxy"
            )
        raw_proxies = os.getenv("DASHBOARD_TRUSTED_PROXY_IPS", "127.0.0.1,::1")
        try:
            self.trusted_proxy_ips = {
                ipaddress.ip_address(value.strip())
                for value in raw_proxies.split(",") if value.strip()
            }
        except ValueError as exc:
            raise ValueError(
                "DASHBOARD_TRUSTED_PROXY_IPS must be a comma-separated list of IP addresses"
            ) from exc
        if not self.trusted_proxy_ips:
            raise ValueError("DASHBOARD_TRUSTED_PROXY_IPS must contain at least one IP address")
        try:
            self.port = int(os.getenv("DASHBOARD_PORT", "8080"))
        except ValueError as exc:
            raise ValueError("DASHBOARD_PORT must be an integer from 1 to 65535") from exc
        if not 1 <= self.port <= 65535:
            raise ValueError("DASHBOARD_PORT must be an integer from 1 to 65535")
        self.password = os.getenv("DASHBOARD_PASSWORD", "")
        self.encryption_key = os.getenv("TOKEN_ENCRYPTION_KEY", "")
        self.token_path = Path(os.getenv("BOT_TOKEN_FILE", "data/discord-token.enc"))
        self.bot_task: asyncio.Task | None = None
        self.bot_was_closed = False
        self.started_at: float | None = None
        self.connect_lock = asyncio.Lock()
        self.auth_failures = {}
        self.auth_last_seen = {}
        self.auth_lockout_seconds = 60
        self.auth_max_attempts = 5
        self.last_error = None
        self.last_connected_at = None

    def _fernet(self):
        if not self.encryption_key or self.encryption_key.startswith("replace-"):
            raise web.HTTPServiceUnavailable(text="TOKEN_ENCRYPTION_KEY is not configured.")
        try:
            return Fernet(self.encryption_key.encode("ascii"))
        except (ValueError, TypeError, UnicodeEncodeError) as exc:
            raise web.HTTPServiceUnavailable(text="TOKEN_ENCRYPTION_KEY is invalid.") from exc

    def _request_client_key(self, request) -> str:
        peer_value = request.remote or "unknown"
        try:
            peer = ipaddress.ip_address(peer_value)
        except ValueError:
            return peer_value
        forwarded_proto = request.headers.get("X-Forwarded-Proto", "").split(",", 1)[0].strip().lower()
        if peer in self.trusted_proxy_ips and forwarded_proto == "https":
            forwarded_for = request.headers.get("X-Forwarded-For", "").split(",", 1)[0].strip()
            try:
                return str(ipaddress.ip_address(forwarded_for))
            except ValueError:
                pass
        return str(peer)

    def _is_trusted_https_proxy(self, request) -> bool:
        if not self.remote_binding:
            return True
        try:
            peer = ipaddress.ip_address(request.remote or "")
        except ValueError:
            return False
        forwarded_proto = request.headers.get("X-Forwarded-Proto", "").split(",", 1)[0].strip().lower()
        forwarded_for = request.headers.get("X-Forwarded-For", "").split(",", 1)[0].strip()
        try:
            ipaddress.ip_address(forwarded_for)
        except ValueError:
            return False
        return peer in self.trusted_proxy_ips and forwarded_proto == "https"

    def _prune_auth_failures(self, now=None):
        now = time.monotonic() if now is None else now
        expired = [
            key for key, (attempts, locked_until) in self.auth_failures.items()
            if locked_until <= now and now - self.auth_last_seen.get(key, now) > 900
        ]
        for key in expired:
            self.auth_failures.pop(key, None)
            self.auth_last_seen.pop(key, None)
        # Bound memory even if many distinct clients send invalid credentials.
        if len(self.auth_failures) > 2048:
            for key in list(self.auth_failures):
                if len(self.auth_failures) <= 2048:
                    break
                attempts, locked_until = self.auth_failures[key]
                if locked_until <= now:
                    self.auth_failures.pop(key, None)
                    self.auth_last_seen.pop(key, None)

    @web.middleware
    async def auth_middleware(self, request, handler):
        response = None
        client_key = request.remote or "unknown"
        now = time.monotonic()
        if not self._is_trusted_https_proxy(request):
            response = web.Response(
                status=403,
                text="Remote dashboard access requires HTTPS through a configured trusted proxy.",
            )
        elif self.remote_binding:
            forwarded_for = request.headers["X-Forwarded-For"].split(",", 1)[0].strip()
            client_key = str(ipaddress.ip_address(forwarded_for))
        if response is None:
            self._prune_auth_failures(now)
            if client_key in self.auth_failures or len(self.auth_failures) < 2048:
                self.auth_last_seen[client_key] = now
            attempts, locked_until = self.auth_failures.get(client_key, (0, 0.0))
            if locked_until > now:
                response = web.Response(
                    status=429,
                    text="Too many login attempts. Try again later.",
                    headers={"Retry-After": str(max(1, int(locked_until - now)))},
                )
            elif (len(self.password) < 16
                  or self.password.startswith("change-this")):
                response = web.Response(
                    status=503,
                    text="Set a DASHBOARD_PASSWORD with at least 16 characters in .env.",
                )
            else:
                header = request.headers.get("Authorization", "")
                try:
                    scheme, encoded = header.split(" ", 1)
                    decoded = base64.b64decode(encoded, validate=True).decode("utf-8")
                    username, supplied = decoded.split(":", 1)
                    username = username.strip()[:64] or "dashboard-admin"
                except (ValueError, UnicodeDecodeError):
                    scheme, supplied = "", ""

                if scheme.lower() != "basic" or not hmac.compare_digest(supplied, self.password):
                    attempts += 1
                    if attempts >= self.auth_max_attempts:
                        locked_until = now + self.auth_lockout_seconds
                        attempts = 0
                        log.warning(
                            "Dashboard login temporarily locked for client %s", client_key
                        )
                    if client_key in self.auth_failures or len(self.auth_failures) < 2048:
                        self.auth_failures[client_key] = (attempts, locked_until)
                    else:
                        # Fail closed when the bounded lockout table is saturated.
                        locked_until = now + self.auth_lockout_seconds
                    response = web.Response(
                        status=429 if locked_until > now else 401,
                        text=(
                            "Too many login attempts. Try again later."
                            if locked_until > now else "Unauthorized"
                        ),
                        headers={
                            "WWW-Authenticate": 'Basic realm="Bot Bypass Dashboard"',
                            **(
                                {"Retry-After": str(self.auth_lockout_seconds)}
                                if locked_until > now else {}
                            ),
                        },
                    )
                else:
                    self.auth_failures.pop(client_key, None)
                    self.auth_last_seen.pop(client_key, None)
                    request["dashboard_actor"] = username

        # State-changing dashboard requests must prove same-origin intent.
        # Missing Origin is accepted only when Fetch Metadata explicitly says
        # same-origin; absent metadata is not sufficient CSRF protection.
        if response is None and request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("Origin")
            fetch_site = request.headers.get("Sec-Fetch-Site", "").lower()
            if origin:
                try:
                    parsed = urlsplit(origin)
                    valid_origin = (
                        parsed.scheme in {"http", "https"}
                        and bool(parsed.netloc)
                        and parsed.netloc.lower() == request.host.lower()
                        and not parsed.path
                        and not parsed.query
                        and not parsed.fragment
                        and parsed.username is None
                        and parsed.password is None
                    )
                except ValueError:
                    valid_origin = False
                if not valid_origin:
                    response = web.Response(status=403, text="Cross-origin request blocked.")
            elif fetch_site != "same-origin":
                response = web.Response(status=403, text="Request origin could not be verified.")

        if response is None:
            try:
                response = await handler(request)
            except web.HTTPException as exc:
                response = exc
            except Exception as exc:
                log.error("Dashboard request handler failed: %s", type(exc).__name__)
                response = web.Response(status=500, text="Internal server error.")

        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; connect-src 'self'; "
            "img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; "
            "form-action 'self'"
        )
        return response

    async def index(self, request):
        return web.Response(text=PAGE, content_type="text/html")

    async def status(self, request):
        connected = self.bot.is_ready() and not self.bot.is_closed()
        user = self.bot.user if connected else None
        uptime = None
        if connected and self.started_at:
            seconds = max(0, int(time.time() - self.started_at))
            uptime = f"{seconds // 86400}d {(seconds % 86400) // 3600}h {(seconds % 3600) // 60}m"
        guilds = [
            {"name": guild.name, "id": str(guild.id),
             "members": guild.member_count or len(guild.members)}
            for guild in self.bot.guilds
        ] if connected else []
        stats = await self.store.stats()
        return web.json_response({
            "bot": {
                "connected": connected, "name": user.name if user else None,
                "id": str(user.id) if user else None,
                "latency": self.bot.latency if connected else None,
                "guilds": len(guilds), "guild_list": guilds, "uptime": uptime,
            },
            "stats": stats, "events": list(EVENTS),
            "audit_events": await self.store.recent_audit_events(limit=100)
                if hasattr(self.store, "recent_audit_events") else [],
            "active_requests": self.request_monitor.snapshot() if self.request_monitor else [],
            "rate_limited": self.rate_limiter.blocked_snapshot() if self.rate_limiter else [],
            "access_policy": self.access_policy.snapshot() if self.access_policy else {},
            "connection": {"last_connected_at": self.last_connected_at, "last_error": self.last_error},
            "config": {
                "timeout": self.resolver.timeout if self.resolver else float(os.getenv("RESOLVE_TIMEOUT", "12")),
                "max_redirects": self.resolver.max_redirects if self.resolver else int(os.getenv("MAX_REDIRECTS", "10")),
                "max_retries": self.resolver.max_retries if self.resolver else int(os.getenv("MAX_RETRIES", "2")),
                "max_concurrent": os.getenv("MAX_CONCURRENT_RESOLVES", "4"),
                "rate_limit": self.rate_limiter.limit if self.rate_limiter else int(os.getenv("BYPASS_RATE_LIMIT", "5")),
                "rate_window": self.rate_limiter.window_seconds if self.rate_limiter else int(os.getenv("BYPASS_RATE_WINDOW", "60")),
            },
            "system": {"python": platform.python_version(), "platform": platform.system()},
        })

    async def _start_bot(self, token: str):
        if self.bot_was_closed or self.bot.is_closed():
            raise web.HTTPConflict(text="This bot process has been stopped. Restart python main.py before connecting again.")
        if self.bot_task and not self.bot_task.done():
            if self.bot.is_ready():
                raise web.HTTPConflict(text="A bot is already connected.")
            raise web.HTTPConflict(text="A Discord connection attempt is already running.")
        self.bot_task = asyncio.create_task(self.bot.start(token), name="discord-bot")
        self.bot_task.add_done_callback(self._bot_task_finished)
        ready_task = asyncio.create_task(self.bot.wait_until_ready())
        try:
            done, _ = await asyncio.wait(
                {self.bot_task, ready_task}, timeout=25,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if self.bot_task in done:
                error = self.bot_task.exception()
                if error:
                    raise error
                raise RuntimeError("Discord bot stopped before becoming ready.")
            if ready_task not in done:
                log.warning("Discord connection is still pending after 25 seconds.")
                return False
            self.started_at = time.time()
            self.last_connected_at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.started_at))
            self.last_error = None
            log.info("Discord bot connected as %s", self.bot.user)
            return True
        finally:
            if not ready_task.done():
                ready_task.cancel()
            await asyncio.gather(ready_task, return_exceptions=True)

    def _bot_task_finished(self, task: asyncio.Task):
        if task.cancelled():
            self.started_at = None
            self.last_error = "Discord bot task was cancelled."
            return
        try:
            error = task.exception()
        except asyncio.CancelledError:
            self.started_at = None
            self.last_error = "Discord bot task was cancelled."
            return
        if error:
            self.started_at = None
            self.last_error = f"{type(error).__name__}: {str(error)[:180]}"
            log.error("Discord bot task ended with %s", type(error).__name__)
        elif not self.bot_was_closed:
            self.started_at = None
            self.last_error = "Discord bot task exited unexpectedly."
            log.warning(self.last_error)

    async def _audit(self, request, action, target="dashboard", details=""):
        if hasattr(self.store, "add_audit_event"):
            actor = request.get("dashboard_actor", "dashboard-admin") if request is not None else "system"
            try:
                await self.store.add_audit_event(actor, action, target, details)
            except Exception:
                log.exception("Could not persist dashboard audit event: %s", action)

    async def connect(self, request):
        try:
            data = await request.json()
        except (ValueError, TypeError):
            raise web.HTTPBadRequest(text="Request body must be valid JSON.")
        token = data.get("token") if isinstance(data, dict) else None
        if not isinstance(token, str):
            raise web.HTTPBadRequest(text="A Discord bot token is required.")
        token = token.strip()
        if len(token) < 40 or len(token) > 256 or any(ch.isspace() for ch in token):
            raise web.HTTPBadRequest(text="Token format looks invalid.")
        async with self.connect_lock:
            fernet = self._fernet()
            self.token_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                ready = await self._start_bot(token)
            except discord.LoginFailure:
                self.last_error = "Discord rejected the bot token."
                raise web.HTTPUnauthorized(text="Discord rejected the token. Use a Bot Token from Developer Portal.")
            except web.HTTPException:
                raise
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {str(exc)[:180]}"
                log.exception("Discord bot connection failed")
                raise web.HTTPBadGateway(text=f"Discord connection failed: {type(exc).__name__}.") from exc
            encrypted = fernet.encrypt(token.encode("utf-8"))
            try:
                self._save_encrypted_token(encrypted)
            except Exception as exc:
                self.last_error = "Encrypted bot token could not be saved; connection rolled back."
                log.exception("Could not persist encrypted Discord bot token; rolling back connection")
                try:
                    await self._disconnect_bot_locked()
                except Exception:
                    log.exception("Could not fully roll back Discord connection after token persistence failure")
                raise web.HTTPInternalServerError(
                    text="The bot connected, but its encrypted token could not be saved. The connection was stopped; check server storage permissions."
                ) from exc
            message = "Bot connected successfully." if ready else "Connection is pending. Check Monitoring in a moment."
            await self._audit(request, "BOT_TOKEN_CONNECTED", "discord-bot", "Encrypted token saved; token value intentionally excluded.")
            return web.json_response({"ok": True, "message": message}, status=200 if ready else 202)

    async def disconnect(self, request):
        async with self.connect_lock:
            await self._disconnect_bot_locked()
        await self._audit(request, "BOT_DISCONNECTED", "discord-bot", "Bot stop requested from dashboard.")
        return web.json_response({"ok": True, "message": "Bot disconnected. Restart python main.py before connecting it again."})

    async def _disconnect_bot_locked(self):
        if self.bot_task and not self.bot_task.done():
            self.bot_was_closed = True
            close_failed = False
            if not self.bot.is_closed():
                try:
                    await asyncio.wait_for(self.bot.close(), timeout=10)
                except Exception:
                    close_failed = True
                    log.exception("Could not close Discord client; cancelling bot task")
            if close_failed:
                self.bot_task.cancel()
                await asyncio.gather(self.bot_task, return_exceptions=True)
            else:
                try:
                    await asyncio.wait_for(self.bot_task, timeout=10)
                except asyncio.TimeoutError:
                    self.bot_task.cancel()
                    await asyncio.gather(self.bot_task, return_exceptions=True)
                except Exception as exc:
                    log.debug(
                        "Bot task ended during disconnect (%s)", type(exc).__name__
                    )
            self.bot_was_closed = True
            self.started_at = None
            log.info("Discord bot disconnected from dashboard")
        elif self.bot_task is None:
            log.info("Disconnect requested while no bot was running")
        else:
            self.started_at = None
            if not self.bot.is_closed():
                self.bot_was_closed = True
                try:
                    await asyncio.wait_for(self.bot.close(), timeout=10)
                except Exception:
                    log.exception("Could not close Discord client after bot task exit")

    async def forget_saved_token(self, request):
        async with self.connect_lock:
            await self._disconnect_bot_locked()
            try:
                self.token_path.unlink(missing_ok=True)
            except OSError as exc:
                log.exception("Could not delete saved Discord token file")
                raise web.HTTPInternalServerError(text="Bot disconnected, but the saved token file could not be deleted.") from exc
            log.warning("Saved Discord bot token permanently deleted from dashboard")
        await self._audit(request, "BOT_TOKEN_FORGOTTEN", "discord-bot", "Encrypted token file deleted; token value intentionally excluded.")
        return web.json_response({"ok": True, "message": "Saved token permanently deleted. Restart python main.py before connecting another bot."})

    async def history(self, request):
        items = await self.store.recent_history(limit=100)
        return web.json_response({"items": items})

    async def audit_history(self, request):
        items = await self.store.recent_audit_events(limit=200) if hasattr(self.store, "recent_audit_events") else []
        return web.json_response({"items": items})

    async def update_settings(self, request):
        try:
            data = await request.json()
        except (ValueError, TypeError):
            raise web.HTTPBadRequest(text="Request body must be valid JSON.")
        if not isinstance(data, dict):
            raise web.HTTPBadRequest(text="Settings must be a JSON object.")
        allowed_fields = {
            "timeout", "max_redirects", "rate_limit", "rate_window",
            "whitelist_users", "whitelist_guilds", "blacklist_users", "blacklist_guilds",
        }
        if set(data) - allowed_fields:
            raise web.HTTPBadRequest(text="Settings contain unsupported fields.")
        for key in ("max_redirects", "rate_limit", "rate_window"):
            if key in data and type(data[key]) is not int:
                raise web.HTTPBadRequest(text=f"{key} must be an integer.")
        if "timeout" in data:
            timeout_value = data["timeout"]
            if (isinstance(timeout_value, bool) or not isinstance(timeout_value, (int, float))
                    or not math.isfinite(timeout_value)):
                raise web.HTTPBadRequest(text="timeout must be a finite number.")

        timeout = self.resolver.timeout if self.resolver else float(os.getenv("RESOLVE_TIMEOUT", "12"))
        max_redirects = self.resolver.max_redirects if self.resolver else int(os.getenv("MAX_REDIRECTS", "10"))
        rate_limit = self.rate_limiter.limit if self.rate_limiter else int(os.getenv("BYPASS_RATE_LIMIT", "5"))
        rate_window = self.rate_limiter.window_seconds if self.rate_limiter else int(os.getenv("BYPASS_RATE_WINDOW", "60"))
        try:
            if "timeout" in data:
                timeout = float(data["timeout"])
            if "max_redirects" in data:
                max_redirects = int(data["max_redirects"])
            if "rate_limit" in data:
                rate_limit = int(data["rate_limit"])
            if "rate_window" in data:
                rate_window = int(data["rate_window"])
        except (TypeError, ValueError, OverflowError):
            raise web.HTTPBadRequest(text="Settings values must be valid numbers.")
        if not 2 <= timeout <= 45 or not 1 <= max_redirects <= 20:
            raise web.HTTPBadRequest(text="Timeout must be 2–45 seconds and redirects 1–20.")
        if not 1 <= rate_limit <= 100 or not 5 <= rate_window <= 3600:
            raise web.HTTPBadRequest(text="Rate limit must be 1–100 and window 5–3600 seconds.")

        current_policy = self.access_policy.snapshot() if self.access_policy else {
            "whitelist_users": [], "whitelist_guilds": [],
            "blacklist_users": [], "blacklist_guilds": [],
        }
        policy_values = {
            key: data.get(key, current_policy[key])
            for key in ("whitelist_users", "whitelist_guilds", "blacklist_users", "blacklist_guilds")
        }
        try:
            if self.access_policy:
                from access_control import AccessPolicy
                candidate = AccessPolicy(**policy_values)
                policy_values = candidate.snapshot()
        except (TypeError, ValueError) as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc

        saved_values = {
            "timeout": timeout, "max_redirects": max_redirects,
            "rate_limit": rate_limit, "rate_window": rate_window,
        }
        saved_values.update({key: json.dumps(value) for key, value in policy_values.items()})
        if hasattr(self.store, "set_settings"):
            await self.store.set_settings(saved_values)

        if self.resolver:
            self.resolver.timeout = timeout
            self.resolver.max_redirects = max_redirects
        if self.rate_limiter:
            self.rate_limiter.configure(rate_limit, rate_window)
        if self.access_policy:
            self.access_policy.configure(**policy_values)
        changed = sorted(data.keys())
        policy_counts = ", ".join(f"{key}={len(policy_values[key])}" for key in policy_values)
        details = (
            f"Updated fields: {', '.join(changed)}; timeout={timeout:g}s; "
            f"redirects={max_redirects}; rate_limit={rate_limit}/{rate_window}s; "
            f"access-list counts: {policy_counts}. IDs and secrets are not copied into the audit log."
        )
        await self._audit(request, "SETTINGS_UPDATED", "resolver-and-access-policy", details)
        log.info(
            "Runtime settings updated: timeout=%s, max_redirects=%s, rate_limit=%s, rate_window=%s, access rules saved",
            timeout, max_redirects, rate_limit, rate_window,
        )
        return web.json_response({"ok": True, "message": "Resolver, rate limit and access rules saved."})

    async def export_config(self, request):
        saved = await self.store.get_settings() if hasattr(self.store, "get_settings") else {}
        policy = self.access_policy.snapshot() if self.access_policy else {
            "whitelist_users": [], "whitelist_guilds": [],
            "blacklist_users": [], "blacklist_guilds": [],
        }
        defaults = {
            "timeout": self.resolver.timeout if self.resolver else 12.0,
            "max_redirects": self.resolver.max_redirects if self.resolver else 10,
            "rate_limit": self.rate_limiter.limit if self.rate_limiter else 5,
            "rate_window": self.rate_limiter.window_seconds if self.rate_limiter else 60,
        }
        try:
            settings = {
                "timeout": float(saved.get("timeout", defaults["timeout"])),
                "max_redirects": int(saved.get("max_redirects", defaults["max_redirects"])),
                "rate_limit": int(saved.get("rate_limit", defaults["rate_limit"])),
                "rate_window": int(saved.get("rate_window", defaults["rate_window"])),
            }
            if (not math.isfinite(settings["timeout"])
                    or not 2 <= settings["timeout"] <= 45
                    or not 1 <= settings["max_redirects"] <= 20
                    or not 1 <= settings["rate_limit"] <= 100
                    or not 5 <= settings["rate_window"] <= 3600):
                raise ValueError("Persisted settings are outside supported limits")
        except (TypeError, ValueError, OverflowError):
            log.warning("Invalid persisted settings encountered during export; using active runtime defaults")
            settings = defaults
        for key, default in policy.items():
            try:
                settings[key] = json.loads(saved.get(key, json.dumps(default)))
            except (TypeError, ValueError):
                settings[key] = default
        payload = {
            "format": "bot-bypass-config",
            "version": 1,
            "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "settings": settings,
            "excluded": ["discord_bot_token", "dashboard_password", "token_encryption_key"],
        }
        return web.json_response(payload, headers={"Content-Disposition": 'attachment; filename="bot-bypass-config.json"'})

    async def import_config(self, request):
        try:
            data = await request.json()
        except (ValueError, TypeError):
            raise web.HTTPBadRequest(text="Backup must be valid JSON.")
        if (not isinstance(data, dict) or data.get("format") != "bot-bypass-config"
                or type(data.get("version")) is not int or data.get("version") != 1):
            raise web.HTTPBadRequest(text="Unsupported configuration backup format or version.")
        settings = data.get("settings")
        if not isinstance(settings, dict):
            raise web.HTTPBadRequest(text="Backup settings must be a JSON object.")
        allowed = {
            "timeout", "max_redirects", "rate_limit", "rate_window",
            "whitelist_users", "whitelist_guilds", "blacklist_users", "blacklist_guilds",
        }
        if set(settings) - allowed:
            raise web.HTTPBadRequest(text="Backup contains unsupported settings.")
        integer_fields = ("max_redirects", "rate_limit", "rate_window")
        for key in integer_fields:
            if key in settings and type(settings[key]) is not int:
                raise web.HTTPBadRequest(text=f"Backup field {key} must be an integer.")
        if "timeout" in settings:
            timeout_value = settings["timeout"]
            if (isinstance(timeout_value, bool) or not isinstance(timeout_value, (int, float))
                    or not math.isfinite(timeout_value)):
                raise web.HTTPBadRequest(text="Backup field timeout must be a finite number.")
        class ImportRequest:
            def __init__(self, payload, actor):
                self.payload = payload
                self.actor = actor
            async def json(self):
                return self.payload
            def get(self, key, default=None):
                return self.actor if key == "dashboard_actor" else default
        actor = request.get("dashboard_actor", "dashboard-admin")
        response = await self.update_settings(ImportRequest(settings, actor))
        await self._audit(request, "CONFIGURATION_IMPORTED", "resolver-and-access-policy", "Validated configuration backup restored; secrets were not imported.")
        return web.json_response({"ok": True, "message": "Configuration restored successfully."}, status=response.status)

    async def clear_history(self, request):
        await self.store.clear_history()
        await self._audit(request, "RESOLVER_HISTORY_CLEARED", "resolver-history", "Resolver history and usage counters cleared.")
        log.info("Resolver history and usage counters cleared from dashboard")
        return web.json_response({"ok": True, "message": "Resolver history and usage totals cleared."})

    def _save_encrypted_token(self, encrypted: bytes):
        """Atomically replace the token file without following an existing symlink."""
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_path = tempfile.mkstemp(
            prefix="." + self.token_path.name + ".",
            suffix=".tmp",
            dir=str(self.token_path.parent),
        )
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(encrypted)
                handle.flush()
                os.fsync(handle.fileno())
            # mkstemp creates the temporary file with owner-only permissions.
            # Replacing the path atomically also replaces, rather than follows,
            # a pre-existing symlink at token_path.
            os.replace(temporary_path, self.token_path)
        except Exception:
            try:
                os.unlink(temporary_path)
            except OSError:
                pass
            raise

    def _read_saved_token(self):
        if not self.token_path.is_file():
            return None
        try:
            encrypted = self.token_path.read_bytes()
            return self._fernet().decrypt(encrypted).decode("utf-8")
        except (InvalidToken, UnicodeDecodeError, OSError, web.HTTPException):
            log.exception("Saved Discord token could not be loaded; connect again from dashboard")
            return None

    async def run(self):
        app = web.Application(middlewares=[self.auth_middleware], client_max_size=256 * 1024)
        app.router.add_get("/", self.index)
        app.router.add_get("/api/status", self.status)
        app.router.add_post("/api/settings", self.update_settings)
        app.router.add_get("/api/config/export", self.export_config)
        app.router.add_post("/api/config/import", self.import_config)
        app.router.add_post("/api/connect", self.connect)
        app.router.add_post("/api/disconnect", self.disconnect)
        app.router.add_post("/api/token/forget", self.forget_saved_token)
        app.router.add_get("/api/history", self.history)
        app.router.add_get("/api/audit", self.audit_history)
        app.router.add_post("/api/history/clear", self.clear_history)
        runner = web.AppRunner(app, access_log=log)
        try:
            await runner.setup()
            site = web.TCPSite(runner, self.host, self.port)
            await site.start()
            log.info("Dashboard listening on http://%s:%s", self.host, self.port)
            saved_token = self._read_saved_token()
            if saved_token:
                try:
                    ready = await self._start_bot(saved_token)
                    if not ready:
                        log.warning("Saved bot token connection is still pending")
                except (discord.LoginFailure, discord.HTTPException):
                    log.exception("Discord rejected the saved token; reconnect from dashboard")
                except Exception:
                    log.exception("Automatic Discord bot connection failed")
            await asyncio.Event().wait()
        finally:
            try:
                if self.bot_task and not self.bot_task.done():
                    await self.disconnect(None)
            finally:
                await runner.cleanup()
