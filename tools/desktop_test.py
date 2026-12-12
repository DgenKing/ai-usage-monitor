"""Exercise GTK without contacting either CLI. Capture only within a private Xvfb."""
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
workspace = tempfile.TemporaryDirectory()
os.environ.update(XDG_CONFIG_HOME=workspace.name, XDG_CACHE_HOME=workspace.name)
from usage_monitor.ui import Monitor, Gtk, Gio, GLib, Gdk, CONFIG, read
from usage_monitor.core import State, Problem, Limit, Sample

app = Monitor()
app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
app.register(None)
app.build()
app.network = Mock()
app.network.get_network_available.return_value = False
app.window.show_all()
app.window.connect("configure-event", app.moved)
app.place()
app.tick()


def events(duration=0.25):
    end = time.monotonic() + duration
    while time.monotonic() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.01)


def screenshot(name):
    if "--screenshots" not in sys.argv:
        return
    assert app.x11
    # Capture this test's GTK surface only. Both providers are disconnected.
    window = app.window.get_window()
    image = Gdk.pixbuf_get_from_window(window, 0, 0, window.get_width(), window.get_height())
    image.savev(str(ROOT / "docs" / (name + ".png")), "png", [], [])


events()
print(type(app.window.get_display()).__name__, tuple(app.window.get_size()), flush=True)
assert app.window.get_mapped()
assert all(section.status.get_text() == "Offline" for section in app.sections.values())
screenshot("offline")
app.menu_button.clicked()
events()
assert app.pop.get_visible()
screenshot("preferences")
switch = app.pop.get_child().get_children()[0].get_children()[1]
assert switch.get_sensitive() == app.x11
if app.x11:
    switch.set_active(False)
slider = next(child for child in app.pop.get_child().get_children() if isinstance(child, Gtk.Scale))
slider.set_value(73)
app.pop.popdown()
events(0.7)
assert abs(app.window.get_opacity() - 0.73) < 0.01
assert read(CONFIG)["opacity"] == 0.73
if app.x11:
    assert not read(CONFIG)["above"]
    assert "position" in read(CONFIG)
app.network.get_network_available.return_value = True
with patch("usage_monitor.ui.fetch", return_value=Problem("Sign in")) as stub:
    app.network_changed(app.network, True)
    events()
    assert stub.call_count == len(app.states)
    assert all(state.error == "Sign in" for state in app.states.values())
    for state in app.states.values():
        state.blocked = 0
    now = time.time()
    stub.return_value = Sample(now, (Limit("5 hours", 80, now + 60), Limit("Weekly", 95),
                                     Limit("Model · Weekly", 69)))
    with patch.object(app, "send_notification") as sent:
        app.tick()
        app.refresh.clicked()
        events()
        assert sent.call_count == len(app.states)
        assert all(len(section.controls) == 3 for section in app.sections.values())
        assert all(not state.error for state in app.states.values())
        assert all(section.controls[1][2].get_fraction() == 0.95 for section in app.sections.values())
        app.network.get_network_available.return_value = False
        app.tick()
        assert all("stale" in section.status.get_text() for section in app.sections.values())
        app.network.get_network_available.return_value = True
        app.network_changed(app.network, True)
        events()
        assert sent.call_count == len(app.states)
        assert all(not state.error for state in app.states.values())
app.window.destroy()
workspace.cleanup()
print("Desktop checks passed")
