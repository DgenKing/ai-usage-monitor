"""Per-user installer, independent of Linux package managers."""
import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from usage_monitor import APP_ID, __version__
from usage_monitor.core import CACHE, CONFIG, location

APP = location("XDG_DATA_HOME", "~/.local/share")
BIN = Path.home() / ".local/bin/ai-usage-monitor"
DESKTOP = APP.parent / "applications" / (APP_ID + ".desktop")
STARTUP = CONFIG.parent.parent / "autostart" / DESKTOP.name
MARK = "# Managed by ai-usage-monitor"
FILES = ("__init__.py", "__main__.py", "ui.py", "tray.py", "core.py", "providers.py",
         "style.css", "meter.svg")


def owned(path):
    if path.is_symlink() or (path.exists() and MARK not in path.read_text()):
        sys.exit(f"Refusing to overwrite an unrelated file at {path}")


def stop():
    if shutil.which("gdbus"):
        subprocess.run(["gdbus", "call", "--session", "--dest", APP_ID,
                        "--object-path", "/" + APP_ID.replace(".", "/"),
                        "--method", "org.gtk.Actions.Activate", "quit", "[]", "{}"],
                       capture_output=True, timeout=5, check=False)
    elif shutil.which("gapplication"):
        subprocess.run(["gapplication", "action", APP_ID, "quit"], capture_output=True,
                       timeout=5, check=False)


def install(autostart):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    assert Gtk.get_major_version() == 3
    for target in (BIN, DESKTOP, STARTUP):
        owned(target)
    if APP.is_symlink() or (APP / "usage_monitor").is_symlink() or (
        APP.exists() and (not (APP / ".installed").is_file()
                          or (APP / ".installed").read_text().strip() != MARK)
    ):
        sys.exit(f"Refusing to overwrite an unrelated directory at {APP}")
    stop()
    package = APP / "usage_monitor"
    package.mkdir(parents=True, exist_ok=True)
    (APP / ".installed").write_text(MARK + "\n")
    for item in FILES:
        target = package / item
        if target.is_symlink():
            sys.exit("Unexpected symlink in package")
        shutil.copyfile(ROOT / "usage_monitor" / item, target)
    lines = ["#!/bin/sh", MARK, "set -eu", "cd " + shlex.quote(str(APP))]
    for cli in ("claude", "codex"):
        path = shutil.which(cli)
        key = "AI_USAGE_" + cli.upper()
        if path:
            check = '"${' + key + ':-}"'
            lines.append(f'if [ -z {check} ]; then export {key}={shlex.quote(os.path.abspath(path))}; fi')
        else:
            print(f"{cli} missing. Install the CLI and run this installer again.")
    lines.append("exec " + shlex.quote(sys.executable) + ' -B -m usage_monitor "$@"')
    BIN.parent.mkdir(parents=True, exist_ok=True)
    BIN.write_text("\n".join(lines) + "\n")
    BIN.chmod(0o755)
    command = str(BIN).replace("%", "%%")
    for char in ('\\', '"', '$', chr(96)):
        command = command.replace(char, '\\' + char)
    command = command.replace('\\', '\\\\')
    entry = f"""[Desktop Entry]
{MARK}
Type=Application
Name=AI Usage Monitor
Comment=View subscription limits and reset countdowns
Exec="{command}"
Icon={package / 'meter.svg'}
Terminal=false
StartupNotify=false
Categories=Utility;
StartupWMClass=ai-usage-monitor
Keywords=Codex;Claude;Usage;Limits;
"""
    DESKTOP.parent.mkdir(parents=True, exist_ok=True)
    DESKTOP.write_text(entry)
    if autostart:
        STARTUP.parent.mkdir(parents=True, exist_ok=True)
        STARTUP.write_text(entry)
    else:
        STARTUP.unlink(missing_ok=True)
    print(f"Installed AI Usage Monitor {__version__} at {APP}\nLaunch with {BIN}")


def remove(purge):
    for target in (BIN, DESKTOP, STARTUP):
        owned(target)
    stop()
    for target in (BIN, DESKTOP, STARTUP):
        target.unlink(missing_ok=True)
    if ((APP / ".installed").is_file() and not APP.is_symlink()
            and not (APP / "usage_monitor").is_symlink()
            and (APP / ".installed").read_text().strip() == MARK):
        for item in FILES:
            (APP / "usage_monitor" / item).unlink(missing_ok=True)
        (APP / ".installed").unlink()
        for directory in (APP / "usage_monitor", APP):
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
    for path in ([CACHE, CONFIG] if purge else [CACHE]):
        path.unlink(missing_ok=True)
        if path.parent.is_dir() and not any(path.parent.iterdir()):
            path.parent.rmdir()
    print("Removed AI Usage Monitor")


if __name__ == "__main__":
    if os.getuid() == 0:
        sys.exit("Run as your regular desktop user.")
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install", "uninstall"])
    parser.add_argument("--no-autostart", action="store_true")
    parser.add_argument("--purge", action="store_true")
    args = parser.parse_args()
    if args.action == "install":
        install(not args.no_autostart)
    else:
        remove(args.purge)
