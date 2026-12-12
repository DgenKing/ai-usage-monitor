"""Read subscription limits via provider CLIs. Never pass a user prompt."""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from . import __version__
from .core import Limit, Problem, Sample, read


def executable(name):
    path = shutil.which(os.getenv(f"AI_USAGE_{name.upper()}") or name)
    if not path:
        raise Problem("CLI missing")
    return os.path.abspath(path)


def failure(message):
    text = str(message).lower()
    if re.search(r"\b429\b|too many requests|rate limited|retry-after", text):
        delay = re.search(r"retry-after\D{0,6}(\d{1,6})", text)
        return Problem("Throttled", max(300, int(delay[1]) if delay else 0))
    if re.search(r"\b40[13]\b", text) or any(t in text for t in ("login", "log in", "logged in", "sign in",
                               "loggedin\": false", "loggedin\":false", "not authenticated",
                               "unauthorized", "auth required", "forbidden", "expired",
                               "authentication", "chatgpt account", "api key")):
        return Problem("Sign in")
    if any(t in text for t in ("connect", "offline", "network", "dns", "timed out",
                               "sending request", "enotfound", "eai_again")):
        return Problem("Offline")
    return Problem()


def invoke(args, rpc=False):
    env = dict(os.environ, DISABLE_TELEMETRY="1", DISABLE_ERROR_REPORTING="1",
               DISABLE_AUTOUPDATER="1")
    with subprocess.Popen(args, cwd=Path.home(), env=env, text=True, encoding="utf-8",
                          errors="replace", stdin=subprocess.PIPE if rpc else subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          start_new_session=True) as process:
        def stop():
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

        timer = threading.Timer(25, stop)
        timer.daemon = True
        timer.start()
        try:
            if rpc:
                return rpc_read(process)
            output = process.stdout.read(2_000_000)
            if process.wait() != 0:
                raise failure(output) if process.returncode > 0 else Problem("Timed out")
            return output
        finally:
            if process.stdin:
                process.stdin.close()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                stop()
            timer.cancel()


def rpc_read(proc):
    def send(method, **params):
        print(json.dumps(dict(method=method, **params)), file=proc.stdin, flush=True)

    def receive(number):
        for line in proc.stdout:
            response = json.loads(line)
            if response.get("id") != number or "method" in response:
                continue
            if "error" in response:
                raise failure(response["error"])
            return response["result"]
        raise Problem("CLI stopped")

    send("initialize", id=1, params={"clientInfo": {"name": "ai_usage_monitor",
                                                    "version": __version__}})
    receive(1)
    send("initialized")
    send("account/rateLimits/read", id=2)
    return receive(2)


def codex_limits(data):
    buckets = dict(data.get("rateLimitsByLimitId") or {})
    main = data.get("rateLimits") or {}
    if main:
        buckets.setdefault(main.get("limitId") or "codex", main)
    rows = []
    for key in sorted(buckets, key=lambda x: x != "codex"):
        group = buckets[key] or {}
        for slot in ("primary", "secondary"):
            window = group.get(slot)
            if not window or window.get("usedPercent") is None:
                continue
            minutes = window.get("windowDurationMins")
            label = {300: "5 hours", 10080: "Weekly"}.get(
                minutes, f"{minutes} min" if minutes else slot.title())
            if key != "codex":
                label = f"{group.get('limitName') or key} · {label}"
            rows.append(Limit(label, window["usedPercent"], window.get("resetsAt")))
    if not rows:
        raise Problem("No limits")
    return tuple(rows)


def codex():
    data = invoke([executable("codex"), "app-server", "--stdio"], rpc=True)
    return Sample(time.time(), codex_limits(data))


def claude_cache():
    home = Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home()).expanduser()
    path = home / ".claude.json"
    if not os.getenv("CLAUDE_CONFIG_DIR") and (home / ".claude/.claude.json").exists():
        path = home / ".claude/.claude.json"
    data = read(path)
    cache = data.get("cachedUsageUtilization") or {}
    account = (data.get("oauthAccount") or {}).get("accountUuid")
    if not account or account != cache.get("accountUuid"):
        return None
    return cache


def reset_epoch(value):
    if isinstance(value, str):
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError
        return stamp.timestamp()
    return value


def claude_limits(cache, display):
    # /usage also prints unrelated percentages for activity advice. Ignore those.
    report = display.split("What's contributing")[0]
    if not cache or not cache.get("fetchedAtMs"):
        raise failure(report)
    usage = cache["utilization"]
    rows = []
    for key, label, pattern in (("five_hour", "5 hours", "Current session"),
                                ("seven_day", "Weekly", r"Current week(?: \(all models\))?")):
        value = usage.get(key) or {}
        match = re.search(rf"^{pattern}:\s*(\d+(?:\.\d+)?)%\s+used\b", report, re.M | re.I)
        if not match:
            continue
        if float(match[1]) != value.get("utilization"):
            raise Problem("Data mismatch")
        rows.append(Limit(label, value["utilization"], reset_epoch(value.get("resets_at"))))
    if not rows:
        raise failure(report)
    for match in re.finditer(r"^Current week \(([^()\n]+)\):\s*(\d+(?:\.\d+)?)%\s+used\b",
                             report, re.M | re.I):
        name = match[1].strip()
        if name.lower() == "all models":
            continue
        model = re.sub(r"\s+(?:only|models)$", "", name, flags=re.I)
        value = usage.get("seven_day_" + model.lower().replace(" ", "_")) or {}
        reset = value.get("resets_at") if value.get("utilization") == float(match[2]) else None
        rows.append(Limit(model + " · Weekly", float(match[2]), reset_epoch(reset)))
    return Sample(cache["fetchedAtMs"] / 1000, tuple(rows))


def claude_read(path):
    output = invoke([path, "--safe-mode", "--strict-mcp-config", "--no-session-persistence",
                     "--output-format", "json", "-p", "/usage"])
    try:
        result = json.loads(output)
    except ValueError:
        raise failure(output) from None
    report = result.get("result") or ""
    if result.get("is_error"):
        raise failure(report)
    activity = ("num_turns", "duration_api_ms", "total_cost_usd")
    usage = result.get("usage") or {}
    if any(result.get(k) != 0 for k in activity) or any(
        usage.get(k, 0) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                  "cache_creation_input_tokens")
    ):
        raise Problem("Unexpected activity", 86400)
    sample = claude_limits(claude_cache(), report)
    if sample.at > time.time() + 5:
        raise Problem("Check clock")
    return sample


@lru_cache(maxsize=1)
def check_version(path, modified):
    """Recheck compatibility only when the executable changes."""
    version = re.match(r"(\d+)\.(\d+)\.(\d+)", invoke([path, "--version"]))
    if not version or not ((2, 1, 332) <= tuple(map(int, version.groups())) < (2, 2, 0)):
        raise Problem("Check CLI version")


def claude():
    path = executable("claude")
    check_version(path, os.stat(path).st_mtime_ns)
    try:
        return claude_read(path)
    except Problem as issue:
        # Some CLI releases return neither usage nor a login error when signed out.
        if issue.message == "Unavailable":
            status = json.loads(invoke([path, "auth", "status", "--json"]))
            if not status.get("loggedIn"):
                raise Problem("Sign in") from None
        raise


PROVIDERS = {"OpenAI Codex": codex, "Claude Code": claude}


def fetch(provider):
    try:
        return provider()
    except Problem as issue:
        return issue
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return Problem("Check CLI")
