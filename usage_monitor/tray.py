"""Optional status notifier via the desktop's installed AppIndicator library."""
import ctypes as c
from ctypes.util import find_library

from gi.repository import Gtk


class Tray:
    def __init__(self, icon, show, refresh, quit_app):
        self.menu = Gtk.Menu()
        for title, action in (("Show / hide", show), ("Refresh", refresh), ("Quit", quit_app)):
            item = Gtk.MenuItem.new_with_label(title)
            item.connect("activate", lambda _, callback=action: callback())
            self.menu.append(item)
        self.menu.show_all()
        try:
            import gi
            gi.require_version("AyatanaAppIndicator3", "0.1")
            from gi.repository import AyatanaAppIndicator3 as Api
        except (ImportError, ValueError):
            self._native(icon)
        else:
            self.indicator = Api.Indicator.new("ai-usage-monitor", icon,
                                               Api.IndicatorCategory.APPLICATION_STATUS)
            self.indicator.set_menu(self.menu)
            self.indicator.set_status(Api.IndicatorStatus.ACTIVE)

    def _native(self, icon):
        # Some systems ship the GTK3 shared library without introspection metadata.
        library = find_library("ayatana-appindicator3") or find_library("appindicator3")
        if not library:
            raise OSError("No AppIndicator")
        lib = self.library = c.CDLL(library)
        lib.app_indicator_new.argtypes = [c.c_char_p, c.c_char_p, c.c_int]
        lib.app_indicator_new.restype = c.c_void_p
        lib.app_indicator_set_menu.argtypes = [c.c_void_p, c.c_void_p]
        lib.app_indicator_set_menu.restype = None
        lib.app_indicator_set_status.argtypes = [c.c_void_p, c.c_int]
        lib.app_indicator_set_status.restype = None
        pointer = c.pythonapi.PyCapsule_GetPointer
        pointer.argtypes = [c.py_object, c.c_char_p]
        pointer.restype = c.c_void_p
        self.indicator = lib.app_indicator_new(b"ai-usage-monitor", icon.encode(), 0)
        if not self.indicator:
            raise OSError("Indicator unavailable")
        lib.app_indicator_set_menu(self.indicator, pointer(self.menu.__gpointer__, None))
        lib.app_indicator_set_status(self.indicator, 1)
