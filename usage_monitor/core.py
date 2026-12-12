"""Common measurements, refresh policy and private local state (no GUI imports)."""
from __future__ import annotations

import json
import math
import os
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

INTERVAL = 60
STALE = 150


class Problem(Exception):
    """Only predefined, non-sensitive messages may reach the UI."""

    def __init__(self, message="Unavailable", retry_after=0):
        self.message = message
        self.retry_after = retry_after
        super().__init__(message)


@dataclass(frozen=True)
class Limit:
    name: str
    percent: float
    reset: float | None = None

    def __post_init__(self):
        if not isinstance(self.name, str) or not 1 <= len(self.name) <= 100:
            raise ValueError
        if type(self.percent) not in (int, float) or not 0 <= self.percent <= 100:
            raise ValueError
        if self.reset is not None and (
            type(self.reset) not in (int, float) or not 0 < self.reset < 10**11
        ):
            raise ValueError


@dataclass(frozen=True)
class Sample:
    at: float
    limits: tuple[Limit, ...]

    def __post_init__(self):
        if type(self.at) not in (int, float) or not 0 < self.at < 10**11 or not self.limits:
            raise ValueError

    def stale(self, now):
        return not -5 <= now - self.at < STALE or any(
            row.reset and row.reset <= now for row in self.limits
        )


def colour(value):
    return "red" if value >= 90 else "amber" if value >= 70 else "green"


def countdown(reset, now):
    if reset is None:
        return "No reset time"
    if reset <= now:
        return "Reset due"
    seconds = math.ceil(reset - now)
    if seconds < 60:
        return f"{seconds}s"
    minutes = math.ceil(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    if hours >= 24:
        return f"{hours // 24}d {hours % 24}h {minutes:02}m"
    return f"{hours}h {minutes:02}m" if hours else f"{minutes}m"


@dataclass
class State:
    sample: Sample | None = None
    error: str = ""
    fails: int = 0
    due: float = 0
    blocked: float = 0
    busy: bool = False
    alerted: dict = field(default_factory=dict)

    def start(self, now, manual=False):
        if self.busy or now < self.blocked or (not manual and now < self.due):
            return False
        self.busy = True
        self.due = now + INTERVAL
        self.blocked = now + 10
        return True

    def finish(self, result, now):
        self.busy = False
        if isinstance(result, Problem):
            self.error = result.message
            self.fails = min(self.fails + 1, 5)
            delay = max(min(900, INTERVAL * 2 ** (self.fails - 1)), result.retry_after)
            self.due = now + delay
            if result.retry_after:
                self.blocked = self.due
            return []
        self.sample, self.error, self.fails = result, "", 0
        if result.stale(now):
            return []
        events = []
        active = {}
        for row in result.limits:
            # Providers may return fractional seconds that shift between reads.
            key = f"{row.name}|{round((row.reset or 0) / 60)}"
            previous = self.alerted.get(key, 0)
            threshold = 95 if row.percent >= 95 else 80 if row.percent >= 80 else 0
            if threshold > previous:
                events.append(f"{row.name} · {row.percent:g}% used")
            active[key] = max(previous, threshold) if row.reset else threshold
        self.alerted = active
        return events

    def status(self, now):
        sample = self.sample
        if self.error:
            return self.error + (" · stale" if sample else "")
        if sample and sample.stale(now):
            return "Stale"
        if self.busy or not sample:
            return "Refreshing…"
        return ""


def location(variable, default):
    root = Path(os.environ.get(variable) or default).expanduser()
    return (root if root.is_absolute() else Path(default).expanduser()) / "ai-usage-monitor"


CACHE = location("XDG_CACHE_HOME", "~/.cache") / "usage.json"
CONFIG = location("XDG_CONFIG_HOME", "~/.config") / "settings.json"


def read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as out:
        try:
            json.dump(data, out, allow_nan=False)
            out.flush()
            os.replace(out.name, path)
        finally:
            Path(out.name).unlink(missing_ok=True)


def dump(states):
    return {name: {"sample": asdict(s.sample) if s.sample else None,
                   "alerted": s.alerted, "blocked": s.blocked, "error": s.error,
                   "due": s.due, "fails": s.fails} for name, s in states.items()}


def restore(data):
    state = State()
    try:
        sample = data.get("sample")
        if sample:
            state.sample = Sample(sample["at"], tuple(Limit(**r) for r in sample["limits"]))
        state.alerted = {k: v for k, v in data.get("alerted", {}).items() if v in (80, 95)}
        now = time.time()
        if 0 < data.get("blocked", 0) - now <= 86400:
            state.blocked = data["blocked"]
        if 0 < data.get("due", 0) - now <= 86400:
            state.due = data["due"]
        if isinstance(data.get("error"), str):
            state.error = data["error"][:30]
        state.fails = max(0, min(5, int(data.get("fails", 0))))
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return State()
    return state
