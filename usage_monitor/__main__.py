import os
import signal
import sys

from . import __version__

if "--version" in sys.argv:
    print(__version__)
    sys.exit()

# Prefer XWayland if available for position and pinning. Respect explicit choices.
if os.getenv("DISPLAY") and os.getenv("WAYLAND_DISPLAY"):
    os.environ.setdefault("GDK_BACKEND", "x11,wayland")

from .ui import GLib, Monitor

try:
    from gi.repository import GLibUnix
    signal_add = GLibUnix.signal_add
except ImportError:
    signal_add = GLib.unix_signal_add

GLib.set_prgname("ai-usage-monitor")
app = Monitor()
signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda *_: app.quit())
sys.exit(app.run(sys.argv))
