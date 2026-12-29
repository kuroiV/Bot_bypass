import unittest

from access_control import AccessPolicy


class AccessPolicyTests(unittest.TestCase):
    def test_normal_user_is_rate_limited_by_default(self):
        policy = AccessPolicy()
        self.assertEqual(policy.decision("12345678901234567", "22345678901234567"), "NORMAL")

    def test_user_and_guild_whitelists_allow(self):
        policy = AccessPolicy(
            whitelist_users=["12345678901234567"],
            whitelist_guilds=["22345678901234567"],
        )
        self.assertEqual(policy.decision("12345678901234567", "33333333333333333"), "ALLOW_USER")
        self.assertEqual(policy.decision("33333333333333333", "22345678901234567"), "ALLOW_GUILD")

    def test_blacklist_takes_priority_over_whitelist(self):
        policy = AccessPolicy(
            whitelist_users=["12345678901234567"],
            blacklist_users=["12345678901234567"],
            whitelist_guilds=["22345678901234567"],
            blacklist_guilds=["22345678901234567"],
        )
        self.assertEqual(policy.decision("12345678901234567", "22345678901234567"), "DENY_USER")
        self.assertEqual(policy.decision("33333333333333333", "22345678901234567"), "DENY_GUILD")

    def test_dm_does_not_match_guild_rules(self):
        policy = AccessPolicy(whitelist_guilds=["22345678901234567"])
        self.assertEqual(policy.decision("12345678901234567", None), "NORMAL")

    def test_invalid_ids_and_oversized_lists_are_rejected(self):
        with self.assertRaises(ValueError):
            AccessPolicy(blacklist_users=["not-a-discord-id"])
        with self.assertRaises(ValueError):
            AccessPolicy(whitelist_users=[str(10**16 + n) for n in range(501)])

    def test_failed_reconfiguration_preserves_previous_policy(self):
        policy = AccessPolicy(whitelist_users=["12345678901234567"])
        before = policy.snapshot()
        with self.assertRaises(ValueError):
            policy.configure(
                whitelist_users=["22345678901234567"],
                blacklist_users=["invalid-id"],
            )
        self.assertEqual(policy.snapshot(), before)

    def test_comma_and_newline_separated_ids(self):
        policy = AccessPolicy(whitelist_users="12345678901234567,\n22345678901234567")
        self.assertEqual(len(policy.whitelist_users), 2)


if __name__ == "__main__":
    unittest.main()
