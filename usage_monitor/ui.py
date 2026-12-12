"""GTK desktop window. Only the GTK main loop touches state or widgets."""
import threading
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

from . import APP_ID, __version__
from .core import CACHE, CONFIG, Problem, colour, countdown, dump, read, restore, write
from .providers import PROVIDERS, fetch
from .tray import Tray

HERE = Path(__file__).parent.resolve()
ICON = str(HERE / "meter.svg")


def box(vertical=False, space=0):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                   spacing=space)


def label(text="", *styles):
    widget = Gtk.Label(label=text, xalign=0)
    for style in styles:
        widget.get_style_context().add_class(style)
    return widget


def button(icon, hint, action):
    widget = Gtk.Button.new_from_icon_name(icon + "-symbolic", Gtk.IconSize.MENU)
    widget.set_tooltip_text(hint)
    widget.get_accessible().set_name(hint)
    widget.connect("clicked", lambda _: action())
    return widget


def timestamp(at, fmt="%H:%M:%S"):
    return time.strftime(fmt, time.localtime(at))


class Section:
    def __init__(self, parent, name):
        self.name = name
        top = box(space=6)
        top.pack_start(label(name, "provider"), True, True, 0)
        self.status = label("", "meta")
        top.add(self.status)
        parent.add(top)
        self.rows = box(True, 11)
        self.rows.set_margin_top(1)
        parent.add(self.rows)
        self.signature = None
        self.rendered = None

    def rebuild(self, names):
        for child in self.rows.get_children():
            child.destroy()
        self.controls = []
        self.signature = names
        for name in names:
            group = box(True, 5)
            line = box(space=6)
            title = label(name)
            title.set_ellipsize(Pango.EllipsizeMode.END)
            title.set_max_width_chars(21)
            title.set_tooltip_text(name)
            line.pack_start(title, True, True, 0)
            remaining = label("", "meta")
            value = label("—", "percent")
            value.set_width_chars(5)
            value.set_xalign(1)
            line.add(remaining)
            line.add(value)
            bar = Gtk.ProgressBar()
            bar.get_accessible().set_name(self.name + " " + name)
            group.add(line)
            group.add(bar)
            self.rows.add(group)
            self.controls.append((remaining, value, bar))
        self.rows.show_all()

    def update(self, state, now):
        sample = state.sample
        rows = list(sample.limits) if sample else []
        names = [r.name for r in rows]
        for i, name in enumerate(("5 hours", "Weekly")):
            if name not in names:
                names.insert(i, name)
                rows.insert(i, None)
        if names != self.signature:
            self.rebuild(names)
        status = state.status(now)
        current = (sample, status, state.due, tuple(countdown(r.reset, now) for r in rows if r))
        if current == self.rendered:
            return
        self.rendered = current
        warning = state.error or (sample and sample.stale(now))
        context = self.status.get_style_context()
        (context.add_class if warning else context.remove_class)("warning")
        stamp = timestamp(sample.at, "%d %b %H:%M:%S" if now - sample.at > 86400 else "%H:%M:%S") if sample else ""
        self.status.set_text("  ·  ".join(filter(None, (status, stamp))))
        hint = "Updated " + timestamp(sample.at, "%c") if sample else "No successful reading yet"
        if state.error:
            hint += "\nRetry at " + timestamp(state.due)
            if state.error == "Sign in":
                hint += "\nRun " + ("codex login" if self.name == "OpenAI Codex" else "claude auth login")
        self.status.set_tooltip_text(hint)
        for row, (remaining, value, bar) in zip(rows, self.controls):
            active = colour(row.percent) if row else None
            for widget in (bar, value):
                ctx = widget.get_style_context()
                for key in ("green", "amber", "red"):
                    (ctx.add_class if key == active else ctx.remove_class)(key)
            bar.set_fraction(row.percent / 100 if row else 0)
            bar.set_opacity(0.52 if warning else 1)
            value.set_text(f"{row.percent:g}%" if row else "—")
            if row:
                text = countdown(row.reset, now)
                remaining.set_text("Resets in " + text if row.reset and row.reset > now else text)
                remaining.set_tooltip_text(timestamp(row.reset, "%c %Z") if row.reset else None)
            else:
                remaining.set_text("Unavailable" if sample or state.error else "")
                remaining.set_tooltip_text(None)


class Monitor(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.window = self.tray = None
        self.has_watcher = False
        self.save_timer = None
        self.settings = read(CONFIG)
        cache = read(CACHE)
        self.states = {name: restore(cache.get(name, {})) for name in PROVIDERS}

    def do_startup(self):
        Gtk.Application.do_startup(self)
        action = Gio.SimpleAction.new("quit", None)
        action.connect("activate", lambda *_: self.quit())
        self.add_action(action)

    def do_activate(self):
        if self.window:
            self.window.present()
            return
        GLib.set_application_name("AI Usage Monitor")
        self.build()
        self.window.show_all()
        self.place()
        self.window.connect("configure-event", self.moved)
        self.window.connect("delete-event", self.close)
        Gio.bus_watch_name(Gio.BusType.SESSION, "org.kde.StatusNotifierWatcher",
                           Gio.BusNameWatcherFlags.NONE, self.watcher_up, self.watcher_down)
        self.network = Gio.NetworkMonitor.get_default()
        self.network.connect("network-changed", self.network_changed)
        self.tick()
        GLib.timeout_add_seconds(1, self.tick)

    def build(self):
        win = self.window = Gtk.ApplicationWindow(application=self, title="AI Usage Monitor")
        win.set_name("monitor")
        win.set_icon_from_file(ICON)
        win.set_resizable(False)
        win.set_decorated(False)
        win.set_default_size(344, -1)
        screen = win.get_screen()
        self.x11 = "X11" in type(win.get_display()).__name__
        if screen.get_rgba_visual() and screen.is_composited():
            win.set_visual(screen.get_rgba_visual())
        css = Gtk.CssProvider()
        css.load_from_path(str(HERE / "style.css"))
        Gtk.StyleContext.add_provider_for_screen(screen, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        panel = box(True, 11)
        panel.set_name("panel")
        win.add(panel)
        header = box(space=3)
        panel.add(header)
        drag = Gtk.EventBox()
        drag.set_visible_window(False)
        drag.connect("button-press-event", self.drag)
        title = box(space=8)
        logo = GdkPixbuf.Pixbuf.new_from_file_at_scale(ICON, 25, 25, True)
        title.add(Gtk.Image.new_from_pixbuf(logo))
        title.add(label("AI Usage", "title"))
        drag.add(title)
        header.pack_start(drag, True, True, 0)
        self.refresh = button("view-refresh", "Refresh usage", lambda: self.tick(True))
        header.add(self.refresh)
        self.menu_button = button("view-more-horizontal", "Preferences", self.preferences)
        header.add(self.menu_button)
        header.add(button("window-minimize", "Minimize", self.minimize))
        self.sections = {}
        for name, state in self.states.items():
            panel.add(Gtk.Separator())
            section = self.sections[name] = Section(panel, name)
            section.update(state, time.time())
        win.set_keep_above(self.x11 and bool(self.settings.get("above", True)))
        opacity = self.settings.get("opacity", 1)
        win.set_opacity(max(0.45, min(1, opacity)) if type(opacity) in (float, int) else 1)

    def preferences(self):
        pop = self.pop = Gtk.Popover.new(self.menu_button)
        pop.set_name("preferences")
        pop.set_position(Gtk.PositionType.BOTTOM)
        content = box(True, 8)
        content.set_size_request(210, -1)
        pop.add(content)
        line = box(space=8)
        line.pack_start(label("Always on top"), True, True, 0)
        switch = Gtk.Switch()
        switch.set_active(self.x11 and bool(self.settings.get("above", True)))
        switch.set_sensitive(self.x11)
        switch.connect("notify::active", self.pin)
        line.add(switch)
        content.add(line)
        if not self.x11:
            content.add(label("Managed by your compositor", "meta"))
        content.add(label("Opacity"))
        slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 45, 100, 1)
        slider.set_value(self.window.get_opacity() * 100)
        slider.set_value_pos(Gtk.PositionType.RIGHT)
        slider.connect("value-changed", self.opacity)
        content.add(slider)
        content.add(Gtk.Separator())
        footer = box()
        footer.pack_start(label("Version " + __version__, "meta"), True, True, 0)
        leave = Gtk.Button(label="Quit")
        leave.connect("clicked", lambda _: self.quit())
        footer.add(leave)
        content.add(footer)
        pop.connect("closed", lambda p: p.destroy())
        pop.show_all()
        pop.popup()

    def pin(self, widget, _):
        self.settings["above"] = widget.get_active()
        self.window.set_keep_above(widget.get_active())
        self.schedule_save()

    def opacity(self, slider):
        self.settings["opacity"] = slider.get_value() / 100
        self.window.set_opacity(self.settings["opacity"])
        self.schedule_save()

    def drag(self, _, event):
        if event.button == 1:
            self.window.begin_move_drag(1, int(event.x_root), int(event.y_root), event.time)
            return True
        return False

    def place(self):
        if not self.x11:
            return
        display = self.window.get_display()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        position = self.settings.get("position")
        if isinstance(position, list) and len(position) == 2 and all(type(v) is int and abs(v) < 100000 for v in position):
            x, y = position
            monitor = display.get_monitor_at_point(x, y) or monitor
        else:
            area = monitor.get_workarea()
            x, y = area.x + area.width - self.window.get_size()[0] - 25, area.y + 25
        area = monitor.get_workarea()
        w, h = self.window.get_size()
        self.window.move(max(area.x, min(x, area.x + area.width - w)),
                         max(area.y, min(y, area.y + area.height - h)))

    def moved(self, win, _):
        if self.x11 and win.get_visible():
            self.settings["position"] = list(win.get_position())
            self.schedule_save()
        return False

    def schedule_save(self):
        if self.save_timer:
            GLib.source_remove(self.save_timer)
        self.save_timer = GLib.timeout_add(450, self.save)

    def save(self):
        self.save_timer = None
        self.persist(CONFIG, self.settings)
        return False

    def persist(self, path, value):
        try:
            write(path, value)
        except OSError:
            self.refresh.set_tooltip_text("Cannot save local settings or usage cache")

    def do_shutdown(self):
        if self.save_timer:
            self.save()
        Gtk.Application.do_shutdown(self)

    def watcher_up(self, *_):
        if not self.tray:
            try:
                self.tray = Tray(ICON, self.toggle, lambda: self.tick(True), self.quit)
            except (OSError, AttributeError, ValueError, ImportError):
                return
        self.has_watcher = True

    def watcher_down(self, *_):
        self.has_watcher = False
        if not self.window.get_visible():
            self.window.present()

    def minimize(self):
        if self.has_watcher:
            self.window.hide()
        else:
            self.window.iconify()

    def toggle(self):
        if self.window.get_visible():
            self.window.hide()
        else:
            self.window.present()

    def close(self, *_):
        if self.has_watcher:
            self.window.hide()
            return True
        self.quit()
        return False

    def network_changed(self, _, available):
        if available:
            for state in self.states.values():
                if state.error == "Offline":
                    state.due = state.blocked = 0
        self.tick()

    def tick(self, manual=False):
        now = time.time()
        online = self.network.get_network_available()
        for name, state in self.states.items():
            if not online and not state.busy:
                if state.error not in ("Throttled", "Unexpected activity"):
                    state.error = "Offline"
            elif online and state.start(now, manual):
                threading.Thread(target=self.worker, args=(name,), daemon=True).start()
            self.sections[name].update(state, now)
        self.refresh.set_sensitive(online and any(not s.busy and now >= s.blocked for s in self.states.values()))
        return True

    def worker(self, name):
        try:
            result = fetch(PROVIDERS[name])
        except Exception:
            result = Problem("Check CLI")
        GLib.idle_add(self.completed, name, result)

    def completed(self, name, result):
        state = self.states[name]
        now = time.time()
        events = state.finish(result, now)
        if events:
            message = Gio.Notification.new(name + " usage")
            message.set_body("\n".join(events))
            self.send_notification(name, message)
        self.persist(CACHE, dump(self.states))
        self.sections[name].update(state, now)
        return False
