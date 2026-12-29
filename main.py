"""Discord entry point for the CANCER666 link resolver."""
from __future__ import annotations

import asyncio
import logging
import os
import json
import time
from urllib.parse import urlparse

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

from resolver import LinkResolver, ResolverError, PROVIDERS
from storage import Store
from rate_limit import SlidingWindowRateLimiter
from request_monitor import RequestMonitor
from request_admission import RequestAdmission
from access_control import AccessPolicy
from runtime_config import parse_env_float, parse_env_int, validate_runtime_config

load_dotenv()
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("cancer666")

DATABASE_PATH = os.getenv("DATABASE_PATH", "data/cancer666.sqlite3")
TIMEOUT = parse_env_float("RESOLVE_TIMEOUT", 12.0)
MAX_REDIRECTS = parse_env_int("MAX_REDIRECTS", 10)
MAX_RETRIES = parse_env_int("MAX_RETRIES", 2)
MAX_CONCURRENT = parse_env_int("MAX_CONCURRENT_RESOLVES", 4)
BYPASS_RATE_LIMIT = parse_env_int("BYPASS_RATE_LIMIT", 5)
BYPASS_RATE_WINDOW = parse_env_int("BYPASS_RATE_WINDOW", 60)

try:
    validate_runtime_config(
        timeout=TIMEOUT,
        max_redirects=MAX_REDIRECTS,
        max_retries=MAX_RETRIES,
        max_concurrent=MAX_CONCURRENT,
        rate_limit=BYPASS_RATE_LIMIT,
        rate_window=BYPASS_RATE_WINDOW,
    )
except ValueError as exc:
    raise SystemExit(f"Invalid runtime configuration: {exc}") from exc

resolver = LinkResolver(timeout=TIMEOUT, max_redirects=MAX_REDIRECTS, max_retries=MAX_RETRIES)
store = Store(DATABASE_PATH)
MAX_QUEUED_RESOLVES = MAX_CONCURRENT
resolve_slots = asyncio.Semaphore(MAX_CONCURRENT)
# Bound admitted work (running plus waiting) so bursts cannot create unlimited tasks.
resolve_admission = RequestAdmission(MAX_CONCURRENT + MAX_QUEUED_RESOLVES)
bypass_limiter = SlidingWindowRateLimiter(BYPASS_RATE_LIMIT, BYPASS_RATE_WINDOW)
request_monitor = RequestMonitor()
access_policy = AccessPolicy()


class CancerBot(commands.Bot):
    async def setup_hook(self):
        await store.initialize()
        synced = await self.tree.sync()
        log.info("Synced %d application commands", len(synced))


bot = CancerBot(command_prefix="!", intents=discord.Intents.default())


def clip(value: str, limit: int = 900) -> str:
    return value if len(value) <= limit else value[:limit - 3] + "..."


def make_embed(result):
    successful = result.status == "RESOLVED"
    embed = discord.Embed(
        title="CANCER666",
        description=(
            "Link processed successfully."
            if successful else "Resolution stopped at an intermediate page."
        ),
        color=discord.Color.green() if successful else discord.Color.orange(),
    )
    embed.add_field(name="Destination", value=clip(result.destination_url), inline=False)
    embed.add_field(name="Provider", value=result.provider, inline=True)
    embed.add_field(
        name="Redirects", value=str(max(0, len(result.chain) - 1)), inline=True
    )
    embed.add_field(name="Status", value=result.status, inline=True)

    if result.delta_flow:
        delta_labels = {
            "GET_KEY": "Delta Get Key page detected",
            "CREATE_KEY": "Delta Create Key page detected",
            "KEY_SYSTEM_DETECTED": "Delta key system detected",
        }
        embed.add_field(
            name="Delta workflow",
            value=delta_labels[result.delta_flow],
            inline=False,
        )
        embed.add_field(
            name="Next stage",
            value=(
                "Complete any account, advertisement, CAPTCHA, or human "
                "verification steps on Delta's official page."
            ),
            inline=False,
        )

    embed.set_footer(text="CANCER666 • Universal Link Resolver")
    return embed


@bot.event
async def on_ready():
    log.info("Connected as %s", bot.user)


@bot.tree.command(name="bypass", description="Resolve a supported public URL")
@app_commands.describe(link="HTTP or HTTPS link")
async def bypass(interaction: discord.Interaction, link: str):
    scope = str(interaction.guild_id) if interaction.guild_id is not None else "dm"
    policy = access_policy.decision(interaction.user.id, interaction.guild_id)
    if policy.startswith("DENY"):
        await interaction.response.send_message(
            "Access denied by this server's bot access policy.", ephemeral=True
        )
        return
    if not policy.startswith("ALLOW"):
        allowed, retry_after = bypass_limiter.check((scope, str(interaction.user.id)))
        if not allowed:
            bypass_limiter.record_block((scope, str(interaction.user.id)), retry_after)
            await interaction.response.send_message(
                f"Rate limit reached. Try again in about {retry_after} seconds.",
                ephemeral=True,
            )
            return
    await interaction.response.defer(ephemeral=True, thinking=True)
    if not await resolve_admission.try_acquire():
        await interaction.followup.send(
            "Resolver capacity is full. Please try again in a moment.",
            ephemeral=True,
        )
        return
    request_id = None
    try:
        request_id = request_monitor.start(link)
        started = time.perf_counter()
        async with resolve_slots:
            result = await resolver.resolve(link)
        duration_ms = round((time.perf_counter() - started) * 1000)

        await store.add_resolution(
            interaction.user.id,
            interaction.guild_id,
            result.original_url,
            result.destination_url,
            result.provider,
            result.status,
            max(0, len(result.chain) - 1),
            duration_ms,
        )

        view = discord.ui.View(timeout=180)
        parsed = urlparse(result.destination_url)
        if parsed.scheme in {"http", "https"} and parsed.hostname:
            view.add_item(discord.ui.Button(
                label="OPEN DESTINATION",
                style=discord.ButtonStyle.link,
                url=result.destination_url,
            ))

        await interaction.followup.send(
            embed=make_embed(result), view=view, ephemeral=True
        )
    except (ResolverError, ValueError) as exc:
        await interaction.followup.send(
            embed=discord.Embed(
                title="CANCER666 • Resolution Failed",
                description=str(exc)[:1000],
                color=discord.Color.red(),
            ),
            ephemeral=True,
        )
    except Exception:
        log.exception("Unexpected /bypass failure")
        await interaction.followup.send(
            "Internal resolver error. The incident was logged.",
            ephemeral=True,
        )
    finally:
        if request_id is not None:
            request_monitor.finish(request_id)
        resolve_admission.release()


@bot.tree.command(name="history", description="Show your recent resolutions")
async def history(interaction: discord.Interaction):
    rows = await store.history(interaction.user.id)
    if not rows:
        await interaction.response.send_message(
            "No resolution history yet.", ephemeral=True
        )
        return

    embed = discord.Embed(
        title="CANCER666 • Your History", color=discord.Color.blurple()
    )
    for index, row in enumerate(rows, start=1):
        value = (
            "Source: " + clip(row["original_url"], 160) + "\n"
            + "Destination: " + clip(row["destination_url"], 160) + "\n"
            + "Redirects: " + str(row["redirect_count"])
            + " • " + row["created_at"]
        )
        embed.add_field(
            name=str(index) + ". " + row["provider"] + " • " + row["status"],
            value=value,
            inline=False,
        )
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="providers", description="List recognized providers")
async def providers(interaction: discord.Interaction):
    names = sorted(set(PROVIDERS.values()) | {"Delta", "Unknown"})
    embed = discord.Embed(
        title="CANCER666 • Provider Detection",
        description="\n".join("• " + name for name in names),
        color=discord.Color.blurple(),
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="stats", description="Show resolver usage statistics")
async def stats(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message(
            "Usage statistics are available inside a server only.", ephemeral=True
        )
        return
    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message(
            "Manage Server permission is required.", ephemeral=True
        )
        return

    # Never expose another Discord server's usage data to this server's admins.
    data = await store.stats(guild_id=interaction.guild_id)
    lines = [
        "• " + row["provider"] + ": " + str(row["amount"]) + " total (" + str(row["successful"]) + " ok / " + str(row["failed"]) + " failed)"
        for row in data["providers"]
    ]
    embed = discord.Embed(
        title="CANCER666 • Resolver Statistics",
        color=discord.Color.blurple(),
    )
    embed.add_field(name="Total resolutions", value=str(data["total"]))
    embed.add_field(
        name="Top providers", value="\n".join(lines) or "No data yet",
        inline=False,
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)


async def run_services():
    from dashboard import Dashboard
    await store.initialize()
    saved = await store.get_settings()
    try:
        saved_timeout = float(saved.get("timeout", TIMEOUT))
        saved_redirects = int(saved.get("max_redirects", MAX_REDIRECTS))
        saved_rate_limit = int(saved.get("rate_limit", BYPASS_RATE_LIMIT))
        saved_rate_window = int(saved.get("rate_window", BYPASS_RATE_WINDOW))
        policy_values = {
            key: json.loads(saved.get(key, "[]"))
            for key in (
                "whitelist_users", "whitelist_guilds",
                "blacklist_users", "blacklist_guilds",
            )
        }
        if any(
            not isinstance(value, list) or any(not isinstance(item, str) for item in value)
            for value in policy_values.values()
        ):
            raise ValueError("Persisted access-control lists must be arrays of strings")
        validate_runtime_config(
            timeout=saved_timeout,
            max_redirects=saved_redirects,
            max_retries=MAX_RETRIES,
            max_concurrent=MAX_CONCURRENT,
            rate_limit=saved_rate_limit,
            rate_window=saved_rate_window,
        )
        candidate_policy = AccessPolicy(**policy_values)
        candidate_limiter = SlidingWindowRateLimiter(saved_rate_limit, saved_rate_window)
    except (TypeError, ValueError, OverflowError, json.JSONDecodeError):
        log.warning("Invalid persisted runtime settings; using environment defaults")
        saved_timeout = TIMEOUT
        saved_redirects = MAX_REDIRECTS
        candidate_policy = AccessPolicy()
        candidate_limiter = SlidingWindowRateLimiter(
            BYPASS_RATE_LIMIT, BYPASS_RATE_WINDOW
        )

    # Apply only after every persisted value has passed validation.
    resolver.timeout = saved_timeout
    resolver.max_redirects = saved_redirects
    bypass_limiter.configure(
        candidate_limiter.limit, candidate_limiter.window_seconds
    )
    access_policy.configure(**candidate_policy.snapshot())
    dashboard = Dashboard(bot, store, resolver, request_monitor, bypass_limiter, access_policy)
    await dashboard.run()


if __name__ == "__main__":
    try:
        asyncio.run(run_services())
    except KeyboardInterrupt:
        pass
