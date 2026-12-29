# CANCER666 — Discord Link Resolver

A Discord slash-command bot with a secure web dashboard for resolving supported public links, managing one bot connection, and monitoring resolver activity.

> **Important:** This project resolves supported redirect chains and identifies known intermediate pages. It does not bypass CAPTCHA, logins, paid gates, advertisements, or human-verification challenges.

<p align="center">
  <strong>Discord bot · Web dashboard · SQLite · Android / Termux</strong>
</p>

---

## Contents

- [Features](#features)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Discord setup](#discord-setup)
- [Dashboard guide](#dashboard-guide)
- [Slash commands](#slash-commands)
- [Supported link detection](#supported-link-detection)
- [Configuration](#configuration)
- [Android and Termux](#android-and-termux)
- [Data and backups](#data-and-backups)
- [Security notes](#security-notes)
- [Troubleshooting](#troubleshooting)
- [Limitations](#limitations)

## Features

### Discord bot
- Four application (slash) commands: `/bypass`, `/history`, `/providers`, and `/stats`.
- Private (ephemeral) command responses.
- Per-user and per-server rate limiting, with a separate direct-message scope.
- User and server allowlists / denylists; deny rules take priority.
- Bounded active and queued resolver work, plus configurable redirect, per-request timeout, and retry limits.

### Web dashboard
- **Overview:** bot status, guild count, latency, uptime, resolver totals, and provider statistics.
- **Connect Bot:** connect, disconnect, or forget the saved Discord bot token.
- **Monitoring:** gateway state, active resolver requests, provider health, and filtered runtime events.
- **Bypass Settings:** adjust resolver and rate-limit settings; manage user and server access lists.
- **Commands / Servers:** inspect registered commands and connected guilds.
- **History & Logs:** search and export the 100 most recent resolution records, or clear history.
- **Security:** inspect the admin audit trail and export audit events.
- **System:** inspect runtime information.
- **Configuration backup:** export and restore supported settings without exporting secrets.

The dashboard is designed for a single bot instance. It is responsive and can be opened in a browser on the same device as the service.

## How it works

1. A user runs `/bypass` with an HTTP or HTTPS URL.
2. The bot checks access policy and rate limits.
3. The resolver validates the destination, follows a bounded chain of public redirects, and identifies known providers where possible.
4. The result and resolution metadata are saved to SQLite.
5. The bot replies privately with the detected status and destination, when available.

The resolver uses public-address checks, revalidates redirect destinations, and enforces a 120-second total deadline per resolution in addition to per-request timeouts. It does not automatically complete a provider's human-facing steps.

## Requirements

- Python **3.12 or 3.14** (the CI test matrix covers these versions).
- A Discord application with a bot user and its token.
- A machine or Android device that can keep the Python process running.
- Git, if installing from this repository.

Dependencies are pinned in [`requirements.txt`](requirements.txt).

## Quick start

### 1. Get the source

```bash
git clone https://github.com/kuroiV/Bot_bypass.git
cd Bot_bypass
```

### 2. Create a virtual environment

Linux, macOS, and Termux:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 3. Configure secrets

```bash
cp .env.example .env
chmod 600 .env
```

Generate a strong dashboard password and a Fernet encryption key:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Put the first output in `DASHBOARD_PASSWORD` and the second in `TOKEN_ENCRYPTION_KEY` in `.env`. These are two different secrets; do not reuse one for both.

### 4. Start the application

```bash
python main.py
```

Open **http://127.0.0.1:8080** in a browser on the same device. Sign in using any username and the `DASHBOARD_PASSWORD` as the password. Open **Connect Bot**, paste your Discord bot token, and select **Save & Connect Bot**.

The application creates its data directory and SQLite database when it starts.

## Discord setup

1. Open the [Discord Developer Portal](https://discord.com/developers/applications).
2. Create an application and open its **Bot** page.
3. Create the bot user if prompted, then copy its token. Treat this token like a password.
4. Under **OAuth2 → URL Generator**, select the `bot` and `applications.commands` scopes.
5. Grant only the permissions the bot needs to respond, such as **View Channels**, **Send Messages**, and **Embed Links**. Avoid granting Administrator.
6. Use the generated URL to invite the bot to your server.
7. Add the token through the dashboard's **Connect Bot** page.

The bot uses Discord's default intents; it does not require the privileged Message Content intent for these slash commands. Application commands are synchronized when the bot starts.

## Dashboard guide

| Page | What it does |
|---|---|
| Overview | At-a-glance gateway and resolver metrics |
| Connect Bot | Save, connect, disconnect, or forget the bot token |
| Monitoring | Active requests, provider outcomes, gateway status, and events |
| Bypass Settings | Resolver limits, rate limits, and access lists |
| Commands | View the bot's registered slash commands |
| Servers | View connected guild names, IDs, and member counts |
| History & Logs | Search/export resolution history and clear it with confirmation |
| Security | Review and export the administrator audit log |
| System | View runtime and platform information |

**Disconnect vs. Forget Saved Token**
- **Disconnect** stops the current bot connection but keeps the encrypted token on disk.
- **Forget Saved Token** stops the bot and deletes the saved encrypted token file.
- After disconnecting, restart the application process before connecting again. The current discord.py client instance is not reused after it has been closed.

Monitoring data such as active requests is held in memory and resets when the process restarts. Resolution history, settings, and audit events are stored in SQLite.

## Slash commands

| Command | Description | Access |
|---|---|---|
| `/bypass <link>` | Resolve a supported HTTP(S) link | Subject to access policy and rate limits |
| `/history` | Show your recent resolutions | Your own history |
| `/providers` | List recognized provider names | Available to bot users |
| `/stats` | Show aggregate resolver statistics | In a server, requires Manage Server |

Responses are private to the command user. The `/stats` command is restricted to members with **Manage Server** in a guild.

## Supported link detection

The resolver includes recognition for services such as:

- Bitly and TinyURL
- Linkvertise, Ouo, Work.ink, Lootlinks, and AdFly
- Cuty, is.gd, and T.LY
- Rebrandly and Short.io
- Delta Get Key / Create Key page patterns

Recognition does not guarantee that every link can be resolved. Providers can change their pages, add challenges, or restrict access. A detected Delta page is reported as an intermediate step; the bot does not complete the key workflow for the user.

## Configuration

Copy `.env.example` to `.env`. The main settings are:

| Variable | Default | Description |
|---|---:|---|
| `DASHBOARD_HOST` | `127.0.0.1` | Dashboard bind address |
| `DASHBOARD_PORT` | `8080` | Dashboard port (1–65535) |
| `DASHBOARD_ALLOW_REMOTE` | `false` | Explicit opt-in for non-loopback binding |
| `DASHBOARD_TRUSTED_PROXY_IPS` | `127.0.0.1,::1` | Proxy peer IPs permitted for remote dashboard requests |
| `DASHBOARD_PASSWORD` | placeholder | Dashboard password; set a unique value of at least 16 characters |
| `TOKEN_ENCRYPTION_KEY` | placeholder | Fernet key used to encrypt the saved bot token |
| `BOT_TOKEN_FILE` | `data/discord-token.enc` | Location of the encrypted bot token |
| `DATABASE_PATH` | `data/cancer666.sqlite3` | SQLite database location |
| `RESOLVE_TIMEOUT` | `12` | Resolver timeout in seconds (2–45) |
| `MAX_REDIRECTS` | `10` | Maximum redirect hops (1–20) |
| `MAX_RETRIES` | `2` | Retry count for selected temporary HTTP errors (0–5) |
| `MAX_CONCURRENT_RESOLVES` | `4` | Maximum concurrent resolutions (1–32) |
| `BYPASS_RATE_LIMIT` | `5` | Requests allowed per user/scope window (1–100) |
| `BYPASS_RATE_WINDOW` | `60` | Sliding-window duration in seconds (5–3,600) |
| `LOG_LEVEL` | `INFO` | Python logging level |

Dashboard changes to supported resolver, rate-limit, and access-control settings are persisted in SQLite and override the corresponding environment defaults at runtime. Concurrent capacity and retry budget remain environment-configured.

Do not put quotes around values unless they are part of the intended value. Keep the real `.env` file out of version control.

## Android and Termux

Install the system packages first:

```bash
pkg update
pkg upgrade
pkg install python rust clang libffi openssl pkg-config git
```

Then clone and install the project:

```bash
git clone https://github.com/kuroiV/Bot_bypass.git
cd Bot_bypass
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r requirements.txt
cp .env.example .env
chmod 600 .env
```

Edit `.env` and set the two secrets described in [Quick start](#3-configure-secrets). Start the service:

```bash
python main.py
```

Open **http://127.0.0.1:8080** in the Android browser on the same device. Keep Termux running while the bot is online; press `Ctrl+C` in the terminal to stop it cleanly.

If a native dependency fails to build, update Termux and confirm the build packages above are installed. `cryptography` may compile from source on Android and requires Rust 1.85 or newer; check with `rustc --version` and update the Termux Rust package if needed. Do not disable TLS certificate verification to work around installation problems.

## Data and backups

- SQLite stores resolution history, dashboard settings, and audit events.
- On POSIX systems, the SQLite database and existing WAL/SHM sidecar files are restricted to owner-only permissions (`0600`).
- The saved Discord token is encrypted separately in `BOT_TOKEN_FILE`.
- Configuration export intentionally excludes the Discord token, dashboard password, and encryption key.
- Use the dashboard's configuration backup feature for supported settings.
- Back up the SQLite database and encrypted token file separately if you need to preserve the full installation.

**Keep a secure copy of `TOKEN_ENCRYPTION_KEY`.** If it is lost or changed, the existing encrypted token cannot be decrypted. Store backups somewhere private and never commit them to Git.

## Security notes

- The dashboard binds to `127.0.0.1` by default.
- A reverse proxy on the same host should connect to `127.0.0.1:8080`; keep the dashboard bound to loopback and leave remote binding disabled.
- Remote binding (for a proxy on another host/container) requires `DASHBOARD_ALLOW_REMOTE=true`, a peer IP listed in `DASHBOARD_TRUSTED_PROXY_IPS`, and `X-Forwarded-Proto: https`. The reverse proxy must overwrite `X-Forwarded-Proto` and `X-Forwarded-For`, preserve the external `Host` header, and connect from its configured peer IP; this application does not terminate TLS itself.
- Do not expose the dashboard directly to the public internet.
- Dashboard authentication uses HTTP Basic authentication, requires a password of at least 16 characters, and temporarily locks out a client after repeated failed attempts.
- State-changing dashboard requests enforce same-origin protections. Security headers are applied to dashboard responses.
- Discord bot tokens are encrypted at rest and are not sent back to the browser.
- The resolver restricts destinations to public IP addresses and validates redirect targets to reduce SSRF risk.
- Never share your Discord token, dashboard password, encryption key, database, or unredacted logs publicly.

## Troubleshooting

| Problem | What to check |
|---|---|
| Dashboard does not open | Confirm the process is running and the address/port match `DASHBOARD_HOST` and `DASHBOARD_PORT`. |
| Login is rejected | Check `DASHBOARD_PASSWORD` in `.env`; use at least 16 characters and restart after changing it. |
| Bot does not connect | Confirm the token is current, the bot was added to the server, and the device has internet access. |
| Slash commands are missing | Check startup logs for command-sync errors; allow Discord a little time to update commands. |
| Saved token cannot be loaded | Confirm `TOKEN_ENCRYPTION_KEY` is unchanged and the encrypted token file is present. |
| Python package installation fails on Termux | Update Termux packages and install the listed compiler and library dependencies before retrying pip. |
| A link stops at an intermediate page | The provider may require login, ads, CAPTCHA, a key, or human verification that this resolver does not automate. |

For a useful bug report, include the operating system, Python version, the relevant error message, and steps to reproduce. **Remove tokens, passwords, private URLs, and personal identifiers first.**

## Limitations

- One Discord bot instance per application process.
- No multi-bot management.
- No automated CAPTCHA solving, account login, advertisement completion, or human-verification bypass.
- No dashboard controls for editing slash-command definitions or restarting the process.
- Provider behavior can change independently of this project; successful detection is not guaranteed for every URL.

---

## Development checks

The GitHub Actions workflow runs the automated test suite on Python 3.12 and 3.14, checks installed dependency consistency with `pip check`, audits installed packages with `pip-audit`, runs Ruff correctness checks and Bandit security analysis against production modules, and compiles the Python source.

Install the pinned development tools and run the same checks locally with:

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
python -m compileall -q .
python -m pip check
pip-audit --strict
ruff check --select E4,E7,E9,F .
bandit -l access_control.py dashboard.py main.py rate_limit.py request_admission.py request_monitor.py resolver.py runtime_config.py storage.py
```

## License

No license file is currently declared. All rights and permissions remain with the repository owner unless a license is added.
