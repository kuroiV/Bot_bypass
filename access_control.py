"""Allow/deny policy for Discord users and guilds."""
from __future__ import annotations

import re


SNOWFLAKE_RE = re.compile(r"^[0-9]{17,20}$")


class AccessPolicy:
    def __init__(self, whitelist_users=None, whitelist_guilds=None,
                 blacklist_users=None, blacklist_guilds=None):
        self.configure(
            whitelist_users or [], whitelist_guilds or [],
            blacklist_users or [], blacklist_guilds or [],
        )

    @staticmethod
    def _normalize(values):
        if values is None:
            return set()
        if isinstance(values, str):
            values = re.split(r"[,\s]+", values)
        result = set()
        for value in values:
            item = str(value).strip()
            if not item:
                continue
            if not SNOWFLAKE_RE.fullmatch(item):
                raise ValueError("Discord IDs must contain 17–20 digits.")
            result.add(item)
        if len(result) > 500:
            raise ValueError("Each access-control list can contain at most 500 IDs.")
        return result

    def configure(self, whitelist_users=None, whitelist_guilds=None,
                   blacklist_users=None, blacklist_guilds=None):
        normalized = {
            "whitelist_users": self._normalize(whitelist_users),
            "whitelist_guilds": self._normalize(whitelist_guilds),
            "blacklist_users": self._normalize(blacklist_users),
            "blacklist_guilds": self._normalize(blacklist_guilds),
        }
        # Publish only after every list validates, so failed updates are atomic.
        self.whitelist_users = normalized["whitelist_users"]
        self.whitelist_guilds = normalized["whitelist_guilds"]
        self.blacklist_users = normalized["blacklist_users"]
        self.blacklist_guilds = normalized["blacklist_guilds"]

    def decision(self, user_id, guild_id=None):
        user = str(user_id)
        guild = str(guild_id) if guild_id is not None else None
        # Deny rules always win over allow rules.
        if user in self.blacklist_users:
            return "DENY_USER"
        if guild is not None and guild in self.blacklist_guilds:
            return "DENY_GUILD"
        if user in self.whitelist_users:
            return "ALLOW_USER"
        if guild is not None and guild in self.whitelist_guilds:
            return "ALLOW_GUILD"
        return "NORMAL"

    def snapshot(self):
        return {
            "whitelist_users": sorted(self.whitelist_users),
            "whitelist_guilds": sorted(self.whitelist_guilds),
            "blacklist_users": sorted(self.blacklist_users),
            "blacklist_guilds": sorted(self.blacklist_guilds),
        }
