"""Config validation tests (Plan §2 D3, D4, D9, D11). Stdlib unittest only."""

import unittest

from hiremeorelse.config import (
    ConfigError,
    Preferences,
    freshness_ring,
)


def valid_kwargs(**overrides):
    kwargs = {"roles": ["Software Engineer"], "locations": ["Remote", "Lagos"]}
    kwargs.update(overrides)
    return kwargs


class TestPreferences(unittest.TestCase):
    def test_valid_defaults(self):
        prefs = Preferences(**valid_kwargs())
        self.assertEqual(prefs.daily_cap, 100)
        self.assertEqual(prefs.seniority, "mid")
        self.assertEqual((prefs.weekly_measure_low, prefs.weekly_measure_high), (20, 50))
        self.assertEqual(prefs.heartbeat_per_day, 5)
        self.assertEqual(prefs.autonomy_level, "L1")

    def test_heartbeat_times_default_is_five(self):
        prefs = Preferences(**valid_kwargs())
        self.assertEqual(
            prefs.heartbeat_times, ["07:00", "10:00", "13:00", "16:00", "19:00"])

    def test_heartbeat_times_custom_ok(self):
        prefs = Preferences(**valid_kwargs(heartbeat_times=["08:00", "20:00"]))
        self.assertEqual(prefs.heartbeat_times, ["08:00", "20:00"])
        self.assertIn("heartbeat_times", prefs.to_dict())

    def test_heartbeat_times_bad_format_rejected(self):
        for bad in (["7am"], ["25:00"], ["07:60"], ["07:00", "not-a-time"]):
            with self.assertRaises(ConfigError, msg=str(bad)):
                Preferences(**valid_kwargs(heartbeat_times=bad))

    def test_heartbeat_times_count_rejected(self):
        with self.assertRaises(ConfigError):
            Preferences(**valid_kwargs(heartbeat_times=[]))
        with self.assertRaises(ConfigError):
            Preferences(**valid_kwargs(heartbeat_times=["07:00"] * 6))

    def test_daily_cap_100_allowed(self):
        self.assertEqual(Preferences(**valid_kwargs(daily_cap=100)).daily_cap, 100)

    def test_daily_cap_over_100_rejected(self):
        with self.assertRaises(ConfigError):
            Preferences(**valid_kwargs(daily_cap=101))

    def test_daily_cap_zero_rejected(self):
        with self.assertRaises(ConfigError):
            Preferences(**valid_kwargs(daily_cap=0))

    def test_seniority_values(self):
        for level in ("entry", "junior", "mid", "senior"):
            self.assertEqual(Preferences(**valid_kwargs(seniority=level)).seniority, level)

    def test_seniority_invalid_rejected(self):
        for bad in ("lead", "principal", "Senior", "", "intern"):
            with self.assertRaises(ConfigError, msg=bad):
                Preferences(**valid_kwargs(seniority=bad))

    def test_empty_roles_rejected(self):
        with self.assertRaises(ConfigError):
            Preferences(**valid_kwargs(roles=[]))

    def test_empty_locations_rejected(self):
        with self.assertRaises(ConfigError):
            Preferences(**valid_kwargs(locations=[]))

    def test_negative_salary_rejected(self):
        with self.assertRaises(ConfigError):
            Preferences(**valid_kwargs(salary_min=-1))

    def test_weekly_band_must_be_ordered(self):
        with self.assertRaises(ConfigError):
            Preferences(**valid_kwargs(weekly_measure_low=50, weekly_measure_high=20))

    def test_heartbeat_bounds(self):
        self.assertEqual(Preferences(**valid_kwargs(heartbeat_per_day=1)).heartbeat_per_day, 1)
        with self.assertRaises(ConfigError):
            Preferences(**valid_kwargs(heartbeat_per_day=0))
        with self.assertRaises(ConfigError):
            Preferences(**valid_kwargs(heartbeat_per_day=6))

    def test_provider_without_model_rejected(self):
        with self.assertRaises(ConfigError):
            Preferences(**valid_kwargs(llm_provider="openai", llm_model=""))

    def test_unknown_keys_rejected(self):
        with self.assertRaises(ConfigError):
            Preferences.from_dict({**valid_kwargs(), "surprise": True})

    def test_round_trip_dict(self):
        prefs = Preferences(**valid_kwargs(seniority="junior", daily_cap=50))
        self.assertEqual(Preferences.from_dict(prefs.to_dict()), prefs)


class TestFreshnessRing(unittest.TestCase):
    def test_rings(self):
        self.assertEqual(freshness_ring(0), "<24h")
        self.assertEqual(freshness_ring(24), "<24h")
        self.assertEqual(freshness_ring(25), "1-7d")
        self.assertEqual(freshness_ring(7 * 24), "1-7d")
        self.assertEqual(freshness_ring(8 * 24), "8-30d")
        self.assertEqual(freshness_ring(30 * 24), "8-30d")
        self.assertEqual(freshness_ring(31 * 24), "stale")

    def test_negative_age_rejected(self):
        with self.assertRaises(ConfigError):
            freshness_ring(-1)


if __name__ == "__main__":
    unittest.main()
