# CANCER666 Link Resolver

Discord bot with a web control center for securely connecting a bot token, starting/stopping the bot, and monitoring runtime status and resolver usage.

## Setup

1. Create a Discord application and bot in the Discord Developer Portal.
2. Copy `.env.example` to `.env`.
3. Set a strong `DASHBOARD_PASSWORD` and generate `TOKEN_ENCRYPTION_KEY` with:
   `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
4. Install dependencies: `python -m pip install -r requirements.txt`.
5. Start: `python main.py`.
6. Open `http://127.0.0.1:8080` on the same device and sign in using the dashboard password (username can be anything).
7. Paste your Discord bot token in **Connect Discord Bot**. The server encrypts it before saving it to `data/discord-token.enc`; the token is never returned to the browser.

For Android/Termux, open the dashboard in the device browser at `http://127.0.0.1:8080`. To access it from another device, configure a trusted HTTPS reverse proxy and set `DASHBOARD_HOST=0.0.0.0`; do not expose the dashboard directly to the public internet.

## Discord invite

Invite the application with the `bot` and `applications.commands` scopes. Grant only the permissions it needs. Slash commands are `/bypass`, `/history`, `/providers`, and `/stats`.

## Resolver limits

The resolver follows bounded public HTTP redirects, identifies known providers, and classifies Delta Get Key / Create Key pages. It does not automate CAPTCHA, account login, ad completion, or human-verification gates.

## Security

- Keep `.env`, `TOKEN_ENCRYPTION_KEY`, and `DASHBOARD_PASSWORD` private.
- Back up the encryption key securely. Without it, the saved token cannot be decrypted.
- The dashboard uses HTTP Basic authentication. Use HTTPS for remote access.
- Never commit real Discord tokens or `.env`.
