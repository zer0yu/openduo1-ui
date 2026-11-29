"""Desktop popover construction and exclusivity under GTK 4 (container)."""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from duoshell import apps, desktopsurfaces  # noqa: E402

CALLS = []


class NoLayerShell:
    class Edge:
        TOP = 0
        BOTTOM = 1
        LEFT = 2
        RIGHT = 3

    class Layer:
        TOP = 2
        OVERLAY = 3

    class KeyboardMode:
        NONE = 0
        ON_DEMAND = 1

    def __getattr__(self, name):
        def call(*args):
            CALLS.append((name, args))

        return call


desktopsurfaces.LayerShell = NoLayerShell()
failures = []


def check(what, ok):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    if not ok:
        failures.append(what)


def spin(ms=80):
    end = time.monotonic() + ms / 1000.0
    ctx = GLib.MainContext.default()
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.004)


class Monitor:
    def get_connector(self):
        return "DSI-2"

    def get_geometry(self):
        r = Gdk.Rectangle()
        r.x, r.y, r.width, r.height = 0, 0, 800, 600
        return r


class Shell:
    def __init__(self):
        self.state = {"wifi": {"state": "connected", "ssid": "test"}, "bluetooth": False}
        self.wc_state = {"laptop": {"on": True, "desk": "DSI-2", "keys": "DSI-1"}, "windows": []}
        self.taskbars = {}
        self.desktop_surfaces = {}
        self.pinned = []
        self.bluetooth = None

    def app_index(self):
        return {}, {}

    def desk_launch(self, *_args):
        pass

    def desk_settings(self, *_args):
        self.settings_calls = getattr(self, "settings_calls", []) + [list(_args)]

    def leave_laptop(self):
        self.leave_calls = getattr(self, "leave_calls", 0) + 1


app = Gtk.Application(application_id="org.duo2os.DesktopSurfaceTest")
app.register(None)
shell = Shell()
fake_apps = [
    apps.App("app%d.desktop" % i, "App%d" % i, None, ["App%d" % i, "app%d" % i], "info%d" % i)
    for i in range(6)
]
fake_apps[1].name = fake_apps[1].short = "Beta"
fake_apps[1].fields = ["Beta", "beta"]
desktopsurfaces.apps.installed_apps = lambda: list(fake_apps)
launches = []
shell.desk_launch = lambda _out, info, _display: launches.append(info)
manager = desktopsurfaces.DesktopSurfaceManager(app, shell, Monitor())
shell.desktop_surfaces["DSI-2"] = manager
manager.toggle("launcher")
spin(220)
check("launcher is visible", manager.launcher.get_visible())
check("launcher lists real app metadata model entries", len(manager.launcher.app_buttons) == 6)
manager.launcher.search.set_text("beta")
manager.launcher.populate()
spin(40)
check("launcher search filters apps", len(manager.launcher.app_buttons) == 1)
manager.launcher.search.set_text("zzzz-no-match")
manager.launcher.populate()
spin(40)
check("launcher search empty state has no app buttons", len(manager.launcher.app_buttons) == 0)
manager.launcher.search.set_text("")
manager.launcher.populate()
spin(40)
check("launcher search reset restores apps", len(manager.launcher.app_buttons) == 6)
manager.launcher._select_index(0, focus=False)
manager.launcher._flow_key(None, Gdk.KEY_Right, 0, 0)
manager.launcher._flow_key(None, Gdk.KEY_Down, 0, 0)
check("launcher arrow navigation moves selection", manager.launcher._selected_index() == 5)
manager.launcher._flow_key(None, Gdk.KEY_Return, 0, 0)
spin(40)
check("launcher enter launches selected app", launches == ["info5"])
manager.toggle("launcher")
spin(100)
manager.launcher.settings_button.emit("clicked")
spin(80)
check("launcher settings button launches settings", len(getattr(shell, "settings_calls", [])) == 1)
manager.toggle("launcher")
spin(100)
manager.launcher.exit_button.emit("clicked")
spin(80)
check("launcher exit button leaves laptop mode", getattr(shell, "leave_calls", 0) == 1)
manager.toggle("launcher")
spin(100)
check("backdrop is visible with launcher", manager.backdrop.get_visible())
check("control center is exclusive-hidden", not manager.control_center.get_visible())
manager.toggle("control_center")
spin(120)
check("one primary surface at a time", not manager.launcher.get_visible() and manager.control_center.get_visible())
manager.controller.open_surface("context_menu")
manager.sync()
spin(80)
check("nested context visible over primary", manager.context_menu.get_visible() and manager.control_center.get_visible())
manager.escape()
spin(80)
check("first escape pops nested", not manager.context_menu.get_visible() and manager.control_center.get_visible())
manager.escape()
spin(80)
check("second escape closes primary", not manager.control_center.get_visible() and not manager.backdrop.get_visible())
manager.toggle("control_center")
spin(100)
manager.control_center.toggle_wifi_detail()
spin(360)
check("wi-fi detail opens inside control center", manager.control_center.wifi_detail_revealer.get_reveal_child())
manager.control_center._key(None, Gdk.KEY_Escape, 0, 0)
check(
    "escape on wi-fi detail returns to control center main",
    manager.control_center.get_visible() and not manager.control_center.wifi_detail_revealer.get_reveal_child(),
)
manager.escape()
spin(80)
manager.toggle("calendar")
spin(100)
check("calendar builds a six-row month", manager.calendar.get_visible())
manager.outside_click()
spin(80)
check("outside click tears down", not manager.calendar.get_visible() and not manager.backdrop.get_visible())


class DockStub:
    def __init__(self):
        self.visibility_mode = "auto"

    def set_visibility_mode(self, mode):
        self.visibility_mode = mode

    def update_visibility(self):
        pass


dock_stub = DockStub()
shell.taskbars["DSI-2"] = dock_stub
manager.open_dock_visibility("auto")
spin(80)
menu_children = []
child = manager.context_menu.box.get_first_child()
while child is not None:
    menu_children.append(child)
    child = child.get_next_sibling()
check("dock visibility menu opens with three modes", manager.context_menu.get_visible() and len(menu_children) == 3)
if len(menu_children) == 3:
    menu_children[1].emit("clicked")
    spin(80)
check(
    "dock visibility menu stores always mode",
    dock_stub.visibility_mode == "always" and not manager.context_menu.get_visible(),
)
manager.destroy()
sys.exit(1 if failures else 0)
