# AI Usage Monitor

**See your Claude Code and OpenAI Codex usage limits on your Linux desktop.**

A small always-visible widget that shows how much of your **5-hour** and **weekly** subscription limits you've used, and when each one resets, for Claude Code and Codex side by side.

[![Tests](https://github.com/DgenKing/ai-usage-monitor/actions/workflows/tests.yml/badge.svg)](https://github.com/DgenKing/ai-usage-monitor/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
![Platform: Linux](https://img.shields.io/badge/platform-Linux-blue.svg)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)

![AI Usage Monitor showing Codex and Claude Code 5-hour and weekly limits](docs/screenshot.png)

Most Codex and Claude usage trackers are macOS menu-bar apps. This one is a native GTK 3 app for Linux: Ubuntu, GNOME, KDE Plasma, Xfce and others, on X11 or Wayland.

## Features

- **Both tools in one window.** Claude Code and OpenAI Codex, 5-hour and weekly limits, plus any extra limits the provider reports.
- **Reset countdowns.** "Resets in 4h 06m". Hover for the exact local time.
- **Colour-coded bars.** Green below 70%, amber to 90%, red from 90%.
- **Desktop alerts** at 80% and 95%, so you don't hit the wall mid-task.
- **Uses your existing login.** Reads limits through the official `codex` and `claude` CLIs. No API key, no browser cookies, no third-party service.
- **Doesn't use up your quota.** Sends no prompts and starts no model turns.
- **Fits on your desktop.** Always-on-top, adjustable opacity, system tray, starts at login.
- **Local and private.** No listening ports, no telemetry. Installs per user without root.

## Quick start

You need the [Codex CLI](https://developers.openai.com/codex/cli/) and/or [Claude Code](https://code.claude.com/docs/en/setup) installed and signed in with the subscription you want to watch (ChatGPT plan for Codex, Claude Pro or Max for Claude Code). Sign in through the CLI itself: a browser login alone may not be enough.

**1. Install the desktop packages** (Python 3.10+, GTK 3 bindings):

```sh
# Debian / Ubuntu
sudo apt install python3 python3-gi gir1.2-gtk-3.0 librsvg2-common adwaita-icon-theme
# Fedora
sudo dnf install python3 python3-gobject gtk3 librsvg2 adwaita-icon-theme
# Arch Linux
sudo pacman -S python python-gobject gtk3 librsvg adwaita-icon-theme
```

**2. Check the CLIs are signed in:**

```sh
codex login status
claude auth status
```

**3. Install and run** as your normal desktop user:

```sh
git clone https://github.com/DgenKing/ai-usage-monitor.git
cd ai-usage-monitor
./install.sh
~/.local/bin/ai-usage-monitor
```

It now appears as **AI Usage Monitor** in your application menu and starts at login. To skip login startup, install with `./install.sh --no-autostart`. To update, `git pull` and run `./install.sh` again, then relaunch.

<details>
<summary>Installer details and environment variables</summary>

The installer needs no root access and does not run pip or your package manager. It copies a self-contained application directory and creates a small launcher that remembers the Python and CLI paths found at install time. If your CLIs move, rerun the installer. Launching a second time brings the existing window forward on desktops with a session bus.

- `PYTHON`: install with a specific interpreter that has PyGObject.
- `AI_USAGE_CODEX` / `AI_USAGE_CLAUDE`: absolute path to a CLI, to override it for one launch.

For other distributions, install the equivalent GTK **3** bindings. See the [PyGObject installation guide](https://pygobject.gnome.org/getting_started.html). Tray support is optional and needs a StatusNotifier watcher plus a GTK 3 Ayatana AppIndicator or AppIndicator library. GNOME may need an AppIndicator extension. Desktop alerts need a notification service.

</details>

## Tested on

| Desktop | Status |
| --- | --- |
| Ubuntu 26.04, GNOME, native Wayland | ✅ Tested |
| Ubuntu 26.04, GNOME, XWayland | ✅ Tested |
| X11 (Xvfb, in CI) | ✅ Automated tests |
| KDE Plasma, Xfce, Cinnamon, MATE, Fedora, Arch… | ❔ Expected to work, not yet confirmed |

**Running it somewhere else?** Please [report your desktop](https://github.com/DgenKing/ai-usage-monitor/issues/new?template=desktop_report.yml), whether it works or not. It helps fill in this table.

## FAQ

**Does it need an API key or cost anything extra?**
No. It reads the limits of the subscription you're already signed into through the official CLIs. No paid API plan is needed.

**Does checking my usage use up my usage?**
No. It sends no prompts and starts no Codex turns. Claude Code's built-in `/usage` command runs in safe mode, and the response is checked for zero turns, model activity and cost.

**Why does Codex `/status` show a different number?**
Codex's `/status` can show the percentage *remaining*. This widget shows the percentage *used*. Subtract one from 100 to compare.

**Is my login or data sent anywhere?**
No. Only the official CLIs talk to their own services. The monitor doesn't read credential stores or browser profiles, and it saves only the readings and alert state locally.

**Can I use it with only one of the two tools?**
Yes. A provider whose CLI is missing or signed out shows a status instead of numbers.

## Controls

![Always-on-top and opacity controls](docs/preferences.png)

- Drag the title or logo to move the window. Open the three-dot menu to pin it, set opacity from 45% to 100%, or quit.
- Click the circular arrow to refresh. Each provider has an independent ten-second minimum between starts. Refresh cannot override a provider cooldown.
- The minus button hides the window in the tray when available, otherwise it minimizes. Use the tray menu to show or hide, refresh or quit.
- Hover over a reset countdown to see the absolute local reset time. Countdown minutes round up. The last minute shows seconds. A passed deadline displays **Reset due** until the provider confirms a new window.
- Hover over the provider timestamp for the full date and retry time. The time belongs to the last successful measurement. The widget keeps it when a check fails.
- Desktop alerts fire at 80% and 95%. A jump across both thresholds gives one alert at the higher level. Alert state survives restarts and resets with the usage window.

## Where the numbers come from

**OpenAI Codex** uses the local [Codex App Server](https://developers.openai.com/codex/app-server/) over standard input and output. The client sends `initialize`, `initialized` and `account/rateLimits/read`. It reads `usedPercent`, `windowDurationMins` and `resetsAt`, including additional buckets from `rateLimitsByLimitId`.

**Claude Code** runs the built-in [`/usage` command](https://code.claude.com/docs/en/commands) in safe mode with session persistence and external MCP configuration disabled. The wrapper checks the JSON response for zero turns, model activity and cost. It accepts explicit subscription rows and cross-checks the base percentages with the matching account's `cachedUsageUtilization` in Claude Code's global state. The cache supplies measurement times and precise reset timestamps. Model-specific rows require an explicit percentage in the CLI display. A missing model reset stays unavailable. Activity suggestions, estimates and token totals are ignored.

The [Claude status line](https://code.claude.com/docs/en/statusline) can supply rate limits after an API response in a session. This monitor leaves existing status lines alone and can check limits when you have no interactive session open. The official CLIs handle their own sign-in, normal provider traffic and local state.

The monitor checks each provider every 60 seconds. Claude Code can reuse an earlier reading. Checks older than 150 seconds, expired windows and failed checks show stale indicators. Transient errors back off exponentially from one minute to 15 minutes. Recognized throttling imposes at least five minutes of cooldown, extended for numeric Retry-After values. The CLIs do not always expose HTTP status codes. The widget never interprets missing data as zero.

## Desktop compatibility

| Environment | Behaviour |
| --- | --- |
| X11 | Draggable with position restore and an always-on-top request. Opacity depends on compositing. |
| Wayland with XWayland | Prefers XWayland when both displays are available to retain positioning and pinning. |
| Native Wayland | GTK drag and opacity controls. The compositor controls placement and stacking. Pinning is disabled. |

Set `GDK_BACKEND=wayland` or `GDK_BACKEND=x11` before launch to choose a backend explicitly. Quit the existing instance first. Tray visibility, notifications and startup depend on desktop services.

## Troubleshooting and limitations

![Widget with no readings yet](docs/offline.png)

A dash means no measurement is available yet. Hover over a status for details.

| Indicator | What to check |
| --- | --- |
| Sign in | Run `codex login` or `claude auth login`, then refresh. |
| CLI missing | Check `command -v codex` and `command -v claude`, then reinstall the widget from that shell. |
| Offline / Timed out | Check network connectivity. The monitor retries automatically. |
| Throttled | Wait for the retry time shown on hover. |
| Unavailable / Stale | Check the official CLI display. A cached figure may belong to a prior window or account. |
| Data mismatch | Claude's report differs from its cache. Wait for a new measurement. |
| Check CLI version | The release accepts Claude Code 2.1.332 through the rest of the 2.1 series. Other releases require compatibility review before running the local command. |
| Unexpected activity | Quit the app and check CLI compatibility. The response failed the local-operation check and automatic retries are blocked for 24 hours. |

The initial verification used Codex CLI 0.177.3 and Claude Code 2.1.332. Claude's English text format, noninteractive command behaviour and local cache schema are implementation details that may change. The post-run activity check cannot guarantee the behaviour of future CLI releases. Provider accounts and plans can have different windows. A single subscription profile per CLI is monitored. Extra model limits depend on what the official interfaces expose.

Found a problem? [Open a bug report](https://github.com/DgenKing/ai-usage-monitor/issues/new?template=bug_report.yml).

## Files and privacy

The application runs locally. Only the installed provider CLIs need to reach their services. It opens no listening network port. It does not read credential stores or browser profiles. The Claude global state file may contain unrelated account information. The monitor parses it in memory, compares account identifiers locally and saves only measurements, alert thresholds and retry state. Raw CLI output and error text are never written to the monitor's cache or logs. Desktop notifications can disclose usage percentages on a lock screen.

| Default location | Purpose |
| --- | --- |
| `~/.local/share/ai-usage-monitor/` | Installed code and assets |
| `~/.local/bin/ai-usage-monitor` | User launcher |
| `~/.local/share/applications/org.desktopai.UsageMonitor.desktop` | Application menu entry |
| `~/.config/autostart/org.desktopai.UsageMonitor.desktop` | Login startup |
| `~/.config/ai-usage-monitor/settings.json` | Window preferences |
| `~/.cache/ai-usage-monitor/usage.json` | Last readings and notification state |

The data, configuration and cache locations respect `XDG_DATA_HOME`, `XDG_CONFIG_HOME` and `XDG_CACHE_HOME`. Preferences and cache files use private permissions. Clear the cache after quitting if you switch accounts and want to discard previous readings immediately.

## Uninstall

Run `./uninstall.sh` from the cloned directory. This removes the program, launcher, startup entry and usage cache. Run `./uninstall.sh --purge` to remove window preferences as well. The provider CLIs and their configuration are left in place.

## Development

Run `python3 -B -m usage_monitor` from the source directory with a GTK-capable interpreter to use the real providers. The following automated checks use isolated data and require no provider accounts.

```sh
python3 -B -m unittest discover -s tests -v
sh tools/install_test.sh
dbus-run-session -- xvfb-run -a python3 -B tools/desktop_test.py
GDK_BACKEND=wayland python3 -B tools/desktop_test.py
```

The installer test requires `desktop-file-validate`. The desktop tests require GTK, a session bus and either Xvfb with xauth or a working Wayland session. For screenshots, append `--screenshots` to the Xvfb test. It captures only the widget's disconnected test window. The CI workflow runs the unit, installation and virtual X11 checks.

**Adding a provider** (Gemini CLI, Cursor, …): implement a reader in [providers.py](usage_monitor/providers.py) that returns a [Sample](usage_monitor/core.py) of named limits and a measurement timestamp. Raise a sanitized `Problem` on failure and register the reader in `PROVIDERS`. Add parser tests, check the desktop layout and include any new modules in the installer and source archive manifests. Keep authentication in the official client. Pull requests are welcome.

Run `python3 -B tools/release.py` to create a local source archive and SHA-256 checksum under `dist/`. The script includes only the named release files and never publishes them. Review artifacts for account data before sharing.

## License

[MIT](LICENSE). If this saves you from hitting a limit mid-task, a ⭐ helps other Linux users find it.

Independent community software. Not affiliated with or endorsed by OpenAI or Anthropic. Claude and Claude Code are trademarks of Anthropic; Codex and ChatGPT are trademarks of OpenAI.
