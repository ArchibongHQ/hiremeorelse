"""User preferences and validation (Plan v2.0 §2 D3, D4, D9, D11; §10 Settings).

Rules enforced here, at the boundary, so no later stage can silently
accept a bad preference:
- seniority is one of entry / junior / mid / senior
- daily application ceiling is at most 100 and is a ceiling, never a quota
- success is measured at 20-50 submitted/week (a measurement band, not a cap)
- heartbeat is 1-5 digests/day
- freshness rings: <24h first, 1-7 days auto-queue, 8-30 days manual browse
- no model IDs are hardcoded anywhere (D9); the model is always supplied
  in config at build/run time.
"""

from __future__ import annotations

from dataclasses import dataclass, field

SENIORITIES = ("entry", "junior", "mid", "senior")

MAX_DAILY_CAP = 100
WEEKLY_MEASURE_LOW = 20
WEEKLY_MEASURE_HIGH = 50
HEARTBEAT_MIN_PER_DAY = 1
HEARTBEAT_MAX_PER_DAY = 5

# Default heartbeat times (D11). Duplicated from
# heartbeat.DEFAULT_HEARTBEAT_TIMES, which is canonical — config must
# not import the heartbeat package (it pulls in the MCP store), so the
# five values live here too and must match.
DEFAULT_HEARTBEAT_TIMES = ("07:00", "10:00", "13:00", "16:00", "19:00")

# Freshness rings (D4, as refined: <24h first, then 1-7d, then 8-30d manual).
AUTO_QUEUE_MAX_AGE_DAYS = 7
MANUAL_BROWSE_MAX_AGE_DAYS = 30
FIRST_RING_MAX_AGE_HOURS = 24


class ConfigError(ValueError):
    """Raised when a preference value fails validation."""


@dataclass
class Preferences:
    """The user's job-search preferences (Settings screen)."""

    roles: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    seniority: str = "mid"
    salary_min: float | None = None
    salary_currency: str = "USD"
    # D3: 100/day is a gated ceiling, not a quota.
    daily_cap: int = 100
    # D3: success is measured at 20-50 submitted/week.
    weekly_measure_low: int = WEEKLY_MEASURE_LOW
    weekly_measure_high: int = WEEKLY_MEASURE_HIGH
    # D11: heartbeat digests per day, configurable 1-5.
    heartbeat_per_day: int = 5
    # D11: the local times the digests go out (1-5 HH:MM values). The
    # times list IS the schedule — the scheduler sends at these times.
    # Written through to heartbeat.json by the sidecar so the
    # scheduler actually uses them (before this, nothing wrote the
    # times anywhere: heartbeat.json was read-only). The sidecar keeps
    # heartbeat_per_day in sync with len(heartbeat_times) on save, so
    # the count and the schedule cannot drift apart.
    heartbeat_times: list[str] = field(
        default_factory=lambda: list(DEFAULT_HEARTBEAT_TIMES))
    # D9: LLM budget cap in USD; reaching it is a hard stop (see llm.py).
    llm_budget_usd_per_day: float = 5.0
    # D9: provider + model are supplied, never hardcoded.
    llm_provider: str = ""
    llm_model: str = ""
    # D6: L1 approve-each is the default autonomy level.
    autonomy_level: str = "L1"
    # Native desktop notifications (opt-in, like email): master switch,
    # one toggle per reminder type, quiet-hours window. Everything
    # defaults OFF — the app never notifies unless the user asks.
    notifications_enabled: bool = False
    notify_approvals: bool = False
    notify_digest: bool = False
    notify_submitted: bool = False
    notify_new_roles: bool = False
    notify_quiet_start: str = "22:00"
    notify_quiet_end: str = "07:00"

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if not self.roles or not all(isinstance(r, str) and r.strip() for r in self.roles):
            raise ConfigError("roles must be a non-empty list of non-empty strings")
        if not self.locations or not all(isinstance(l, str) and l.strip() for l in self.locations):
            raise ConfigError("locations must be a non-empty list of non-empty strings")
        if self.seniority not in SENIORITIES:
            raise ConfigError(
                f"seniority must be one of {', '.join(SENIORITIES)}, got {self.seniority!r}"
            )
        if self.salary_min is not None and self.salary_min < 0:
            raise ConfigError("salary_min must be >= 0")
        if not isinstance(self.daily_cap, int) or isinstance(self.daily_cap, bool):
            raise ConfigError("daily_cap must be an integer")
        if self.daily_cap < 1 or self.daily_cap > MAX_DAILY_CAP:
            raise ConfigError(f"daily_cap must be between 1 and {MAX_DAILY_CAP}")
        if not (1 <= self.weekly_measure_low <= self.weekly_measure_high <= 100):
            raise ConfigError(
                "weekly measure band must satisfy 1 <= low <= high <= 100 "
                f"(got {self.weekly_measure_low}-{self.weekly_measure_high})"
            )
        if not (HEARTBEAT_MIN_PER_DAY <= self.heartbeat_per_day <= HEARTBEAT_MAX_PER_DAY):
            raise ConfigError(
                f"heartbeat_per_day must be between {HEARTBEAT_MIN_PER_DAY} "
                f"and {HEARTBEAT_MAX_PER_DAY}"
            )
        if not isinstance(self.heartbeat_times, list) or not all(
            isinstance(t, str) for t in self.heartbeat_times
        ):
            raise ConfigError("heartbeat_times must be a list of HH:MM strings")
        if not (HEARTBEAT_MIN_PER_DAY <= len(self.heartbeat_times) <= HEARTBEAT_MAX_PER_DAY):
            raise ConfigError(
                f"heartbeat_times must hold {HEARTBEAT_MIN_PER_DAY}-"
                f"{HEARTBEAT_MAX_PER_DAY} times, got {len(self.heartbeat_times)}"
            )
        for time_text in self.heartbeat_times:
            try:
                hour, minute = time_text.split(":")
                hour_i, minute_i = int(hour), int(minute)
            except ValueError:
                raise ConfigError(
                    f"bad heartbeat time {time_text!r}; use HH:MM") from None
            if not (0 <= hour_i <= 23 and 0 <= minute_i <= 59):
                raise ConfigError(
                    f"bad heartbeat time {time_text!r}; use HH:MM")
        if self.llm_budget_usd_per_day < 0:
            raise ConfigError("llm_budget_usd_per_day must be >= 0")
        if self.autonomy_level not in ("L1", "L2", "L3"):
            raise ConfigError("autonomy_level must be L1, L2 or L3")
        if self.llm_provider and not self.llm_model:
            raise ConfigError("llm_model must be set whenever llm_provider is set")
        # Native notifications: toggles are booleans, quiet hours HH:MM.
        for name in ("notifications_enabled", "notify_approvals",
                     "notify_digest", "notify_submitted", "notify_new_roles"):
            if not isinstance(getattr(self, name), bool):
                raise ConfigError(f"{name} must be true or false")
        for name in ("notify_quiet_start", "notify_quiet_end"):
            value = getattr(self, name)
            try:
                hour, minute = value.split(":")
                hour_i, minute_i = int(hour), int(minute)
            except (ValueError, AttributeError):
                raise ConfigError(
                    f"{name} must be HH:MM, got {value!r}") from None
            if not (0 <= hour_i <= 23 and 0 <= minute_i <= 59):
                raise ConfigError(f"{name} must be HH:MM, got {value!r}")

    @classmethod
    def from_dict(cls, data: dict) -> "Preferences":
        """Build from a plain dict (e.g. loaded JSON); unknown keys are rejected."""
        known = set(cls.__dataclass_fields__)
        unknown = set(data) - known
        if unknown:
            raise ConfigError(f"unknown preference keys: {sorted(unknown)}")
        return cls(**data)

    def to_dict(self) -> dict:
        return {
            "roles": list(self.roles),
            "locations": list(self.locations),
            "seniority": self.seniority,
            "salary_min": self.salary_min,
            "salary_currency": self.salary_currency,
            "daily_cap": self.daily_cap,
            "weekly_measure_low": self.weekly_measure_low,
            "weekly_measure_high": self.weekly_measure_high,
            "heartbeat_per_day": self.heartbeat_per_day,
            "heartbeat_times": list(self.heartbeat_times),
            "llm_budget_usd_per_day": self.llm_budget_usd_per_day,
            "llm_provider": self.llm_provider,
            "llm_model": self.llm_model,
            "autonomy_level": self.autonomy_level,
            "notifications_enabled": self.notifications_enabled,
            "notify_approvals": self.notify_approvals,
            "notify_digest": self.notify_digest,
            "notify_submitted": self.notify_submitted,
            "notify_new_roles": self.notify_new_roles,
            "notify_quiet_start": self.notify_quiet_start,
            "notify_quiet_end": self.notify_quiet_end,
        }


def freshness_ring(age_hours: float) -> str:
    """Return the D4 freshness ring for a posting age in hours.

    "<24h" (top of the auto-queue), "1-7d" (auto-queue), "8-30d"
    (manual browse only), or "stale" (older than 30 days: never queued).
    Feeds that only give a day (not an hour) are treated as "today",
    i.e. age 0 hours, so they land in the first ring.
    """
    if age_hours < 0:
        raise ConfigError("age_hours must be >= 0")
    if age_hours <= FIRST_RING_MAX_AGE_HOURS:
        return "<24h"
    if age_hours <= AUTO_QUEUE_MAX_AGE_DAYS * 24:
        return "1-7d"
    if age_hours <= MANUAL_BROWSE_MAX_AGE_DAYS * 24:
        return "8-30d"
    return "stale"
