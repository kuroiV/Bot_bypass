# CANCER666 Link Resolver

Discord bot for resolving public HTTP redirects and identifying supported link providers. Delta Get Key / Create Key pages are classified and their visible workflow status is reported; account, ad, CAPTCHA, and human-verification gates remain in the provider's official flow.

## Runtime

- Python 3.12+
- discord.py 2.6.4
- aiohttp 3.13.2
- SQLite (stdlib)

## Setup

1. Create a Discord application and bot, then invite it with `applications.commands` and `bot` scopes.
2. Copy `.env.example` to `.env` and set `DISCORD_TOKEN`.
3. Install dependencies with `python -m pip install -r requirements.txt`.
4. Start with `python main.py`.

## Command

`/bypass link:<URL>`

The resolver follows bounded HTTP redirects, records the redirect chain, identifies known providers, and returns a compact embed. It does not automate ad completion, CAPTCHA solving, account login, or key-gate completion.

## Configuration

- `DISCORD_TOKEN`: Discord bot token.
- `DATABASE_PATH`: SQLite path (default `data/cancer666.sqlite3`).
- `RESOLVE_TIMEOUT`: per-request timeout in seconds (default `12`).
- `MAX_REDIRECTS`: maximum redirect hops (default `10`).
- `MAX_CONCURRENT_RESOLVES`: simultaneous resolutions (default `4`).

Never commit `.env` or bot tokens.