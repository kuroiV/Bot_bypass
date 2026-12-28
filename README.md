# Bot Bypass • Discord Link Resolver

Discord slash-command bot with an authenticated web control center for connecting one Discord bot, monitoring its gateway, viewing servers, and inspecting resolver history.

## Setup

1. Create a Discord application and Bot in the Discord Developer Portal.
2. Copy `.env.example` to `.env`.
3. Set a strong `DASHBOARD_PASSWORD` with at least 16 characters.
4. Generate an encryption key:
   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
   Put the output in `TOKEN_ENCRYPTION_KEY`.
5. Install dependencies: `python -m pip install -r requirements.txt`.
6. Start the service: `python main.py`.
7. Open `http://127.0.0.1:8080` and sign in (any username; use the dashboard password).
8. Open **Connect Bot**, paste the Discord Bot Token, and press **Save & Connect Bot**.

The token is encrypted on the server and written to `data/discord-token.enc` with owner-only file permissions where supported. It is never returned to the browser. On process startup, the dashboard attempts to reconnect the saved encrypted token automatically. If the token is invalid or the encryption key changed, connect again from the dashboard.

## Dashboard

- **Overview:** connection status, server count, latency, uptime, request totals, seven-day usage, provider success/failure totals, and average resolver duration.
- **Connect Bot:** securely save and connect a Discord bot token; **Disconnect** keeps the encrypted token for reconnecting after restart, while **Forget Saved Token** stops the bot and permanently deletes the saved token file.
- **Monitoring:** runtime status, live in-flight resolver requests (provider, hostname, elapsed time; submitted URLs and query strings are never shown), provider health from real outcomes in the last 24 hours (attempts, success rate, latest result and last attempt), last successful connection, unexpected bot-task errors, and log severity filters (all / error / warning / info). Status and events refresh every five seconds. Active tracking is in-memory and bounded to 100 requests; entries disappear when each request finishes and clear on process restart. discord.py handles transient gateway reconnects; fatal task exits are surfaced for operator action.
- **Configuration backup:** export resolver limits, rate limits, and access-control lists to a versioned JSON file, then restore them through the dashboard. Discord bot tokens, dashboard passwords, and encryption keys are excluded; imports are validated and audited.
- **Bypass Settings:** update request timeout (2–45 seconds), redirect limit (1–20), per-user request quota (1–100), and sliding-window duration (5–3,600 seconds). Changes apply immediately and persist in SQLite across restarts. Manage user/server whitelists and blacklists using Discord IDs; whitelist entries skip rate limits, blacklist entries deny /bypass, and deny rules take priority. Each list accepts up to 500 valid IDs. The page also shows the latest 100 rate-limited requests with user IDs masked. Concurrent request capacity and retry budget remain configured in `.env`.
- **Provider statistics:** the stats command reports total, successful, and unsuccessful resolutions for the most-used providers. The dashboard also shows per-provider average duration and overall average resolver time. Duration metrics are stored with each resolution; existing databases are migrated automatically with a zero value for older records.
- **Abuse control:** /bypass is limited per user and server using a sliding window by default (5 requests per 60 seconds). Direct messages have a separate scope. Defaults come from `BYPASS_RATE_LIMIT` and `BYPASS_RATE_WINDOW`; dashboard changes override and persist those defaults in SQLite. Access policy checks run before the limiter: blacklisted users/servers are denied, whitelisted users/servers skip the limiter, and blacklist rules always win.
- **Commands:** view the registered slash commands.
- **Servers:** view guild names, IDs, and member counts.
- **History & Logs:** search recent resolver history, export it as CSV, and clear it with an explicit confirmation (also resets usage totals).
- **Security:** review security notes and the persistent admin audit log (actor, action, target, and sanitized details). Successful token connect/disconnect/forget, runtime/access settings updates, and history clearing are recorded. The log excludes token values, credentials, and raw access-control IDs; it retains the latest 1,000 events. Search and filter audit entries in the dashboard and export them as a CSV file.
- **System:** review runtime information.

This build manages **one bot instance**. Multi-bot management, editable provider toggles, command editing, and dashboard-triggered process restart are not implemented. After using **Disconnect**, restart `python main.py` in the terminal before connecting a bot again; this avoids attempting to reuse a closed discord.py client instance. The encrypted token remains saved, so it will reconnect automatically after restart.

## Android / Termux

Open `http://127.0.0.1:8080` in the browser on the same device. To access it remotely, use a trusted HTTPS reverse proxy, set `DASHBOARD_HOST=0.0.0.0`, and explicitly set `DASHBOARD_ALLOW_REMOTE=true`. Remote binding is refused by default; the application itself does not terminate TLS. Do not expose the dashboard directly to the public internet.

## Android / Termux installation

Run these commands in Termux from the repository directory:

```bash
pkg update
pkg upgrade
pkg install python rust clang libffi openssl pkg-config git
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and set two independent secrets. Generate them with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Use the first output for `DASHBOARD_PASSWORD` and the second for `TOKEN_ENCRYPTION_KEY`. Keep both private and do not commit `.env`. Then start the service:

```bash
python main.py
```

Open `http://127.0.0.1:8080` in the Android browser on the same device. Keep the Termux session running while the bot is online. To stop it cleanly, press `Ctrl+C`. After a Termux package upgrade, activate the virtual environment and rerun `python -m pip install -r requirements.txt` if imports are missing.

If installation of `cryptography` or `aiohttp` fails, first update Termux packages and ensure the build dependencies above are installed. Do not work around a failed TLS/crypto dependency by disabling certificate verification.

## Deployment configuration

Startup validates environment-driven limits and exits with a clear error if values are outside the supported range:

- `RESOLVE_TIMEOUT`: 2–45 seconds (finite number).
- `MAX_REDIRECTS`: 1–20.
- `MAX_RETRIES`: 0–5.
- `MAX_CONCURRENT_RESOLVES`: 1–32.
- `BYPASS_RATE_LIMIT`: 1–100 requests.
- `BYPASS_RATE_WINDOW`: 5–3,600 seconds.

Keep the dashboard bound to `127.0.0.1` unless it is behind a trusted HTTPS reverse proxy. Non-loopback binding requires the explicit `DASHBOARD_ALLOW_REMOTE=true` opt-in. `DASHBOARD_PORT` must be from 1 to 65535. The application itself does not terminate TLS.

## Discord invite

Invite the application with the `bot` and `applications.commands` scopes. Grant only the permissions it needs. Slash commands: `/bypass`, `/history`, `/providers`, and `/stats`.

## Resolver limits

The resolver follows bounded public HTTP redirects, retries temporary HTTP 429/500/502/503/504 responses up to `MAX_RETRIES` (default 2), honors a capped numeric `Retry-After`, identifies known providers, and classifies Delta Get Key / Create Key pages. It does not automate CAPTCHA, account login, ad completion, or human-verification gates.

## Security

- Keep `.env`, `TOKEN_ENCRYPTION_KEY`, and `DASHBOARD_PASSWORD` private.
- Back up the encryption key securely. Without it, saved tokens cannot be decrypted.
- The dashboard uses HTTP Basic authentication and requires a password of at least 16 characters, with a per-client temporary lockout after five failed attempts (60 seconds). Lockout state is in memory and resets when the process restarts.
- Use HTTPS for remote access. The dashboard is intended to bind to localhost by default; avoid exposing it directly to the public internet.
- Never commit real Discord tokens or `.env`.
