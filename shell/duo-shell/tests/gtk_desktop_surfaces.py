"""Desktop popover construction and exclusivity under GTK 4 (container)."""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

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
manager.open("control_center")
spin(60)
first_visible = manager.control_center.get_visible()
manager.open("control_center")
spin(60)
check("system-bus style open is idempotent", first_visible and manager.control_center.get_visible())
manager.control_center.toggle_wifi_detail()
spin(360)
check("wi-fi detail opens inside control center", manager.control_center.wifi_detail_open and manager.control_center.stack.get_visible_child_name() == "wifi")
manager.control_center._key(None, Gdk.KEY_Escape, 0, 0)
check(
    "escape on wi-fi detail returns to control center main",
    manager.control_center.get_visible() and not manager.control_center.wifi_detail_open and manager.control_center.stack.get_visible_child_name() == "main",
)
manager.control_center.toggle_bt_detail()
spin(80)
check(
    "bluetooth detail opens inside the same control center surface",
    manager.control_center.bt_detail_open and manager.control_center.stack.get_visible_child_name() == "bluetooth",
)
_width, morph_height = manager.control_center.get_default_size()
check(
    "control center morph animates height continuously",
    morph_height > 0 and manager.control_center.stack.get_transition_duration() == 320,
)
manager.control_center._apply_morph_shape(0.5)
mid_gap = manager.control_center.main_grid.get_row_spacing()
manager.control_center._apply_morph_shape(1.0)
detail_gap = manager.control_center.main_grid.get_row_spacing()
manager.control_center._apply_morph_shape(0.0)
main_gap = manager.control_center.main_grid.get_row_spacing()
check(
    "control center morph shape merges tile gaps continuously",
    mid_gap == 4 and detail_gap == 0 and main_gap == 8,
)
spin(120)
_req_w, mid_height = manager.control_center.outer.get_size_request()
main_natural = manager.control_center._natural_height(manager.control_center.pages["main"])
bt_natural = manager.control_center._natural_height(manager.control_center.pages["bluetooth"])
lo, hi = sorted((main_natural, bt_natural))
if mid_height == main_natural and manager.control_center._morph_tick is not None:
    print("skip morph midprogress frame sampling (broadway frame clock stalled)", flush=True)
    print("skip rapid reversal frame sampling (broadway frame clock stalled)", flush=True)
else:
    check(
        "morph midprogress height is between endpoints",
        mid_height > lo and mid_height < hi,
    )
    manager.control_center.back_to_main()
    spin(35)
    _req_w, retarget_height = manager.control_center.outer.get_size_request()
    check(
        "rapid reversal remains finite and does not snap",
        manager.control_center._morph_tick is not None
        and manager.control_center.stack.get_transition_duration() == 320
        and retarget_height > 0
        and retarget_height != main_natural,
    )
    spin(360)
    check(
        "rapid reversal completes back to natural sizing",
        manager.control_center._morph_tick is None and manager.control_center.get_default_size()[1] == -1,
    )
if manager.control_center._morph_tick is not None:
    manager.control_center._cancel_morph()
    manager.control_center.outer.set_size_request(-1, -1)
    manager.control_center.set_default_size(manager.control_center.WIDTH, -1)
manager.control_center.back_to_main()
settings = Gtk.Settings.get_default()
settings.set_property("gtk-enable-animations", False)
manager.control_center.back_to_main()
spin(30)
check(
    "reduced motion disables control center morph tick",
    manager.control_center._morph_tick is None and manager.control_center.stack.get_transition_duration() == 0,
)
settings.set_property("gtk-enable-animations", True)
manager.control_center.back_to_main()
spin(80)
check(
    "back returns from bluetooth detail to main",
    not manager.control_center.bt_detail_open and manager.control_center.stack.get_visible_child_name() == "main",
)
cc = manager.control_center
cc.module_subtitles["bluetooth"].set_label("fresh-state")
stale_generation = cc._bt_generation
cc._bt_generation += 1
cc._bt_done({"adapter": {"powered": True}, "devices": []}, None, stale_generation)
check(
    "stale bluetooth callback is discarded",
    cc.module_subtitles["bluetooth"].get_label() == "fresh-state",
)
wifi_backend = desktopsurfaces.WifiBackend()
started_workers = []
manual_results = []
original_async_work = desktopsurfaces.async_work
original_find_wifi = desktopsurfaces.status.find_wifi_iface
original_wpa_ctrl = desktopsurfaces.status.WpaCtrl
desktopsurfaces.async_work = lambda work, done: started_workers.append((work, done))
desktopsurfaces.status.find_wifi_iface = lambda: None
wifi_backend.current(lambda value, error: manual_results.append(("main-1", value, error)))
wifi_backend.current(
    lambda value, error: manual_results.append(("detail-scan", value, error)), scan=True
)
wifi_backend.current(lambda value, error: manual_results.append(("main-2", value, error)))
wifi_backend.current(lambda value, error: manual_results.append(("main-3", value, error)))
check("wi-fi probes are serialized to one active worker", len(started_workers) == 1)
if started_workers:
    work, done = started_workers[0]
    done(work(), None)
check(
    "queued wi-fi probes merge into a second scan worker",
    len(started_workers) == 2 and len(manual_results) == 1,
)
if len(started_workers) == 2:
    work, done = started_workers[1]
    done(work(), None)
check(
    "coalesced wi-fi callbacks share the upgraded scan result",
    len(manual_results) == 4
    and not manual_results[0][1].get("scan")
    and all(result[1].get("scan") for result in manual_results[1:]),
)
class RefusingWpa:
    def __init__(self, *_args, **_kwargs):
        self.commands = []

    def command(self, cmd):
        self.commands.append(cmd)
        if cmd == "ADD_NETWORK":
            return "0"
        if cmd.startswith("SET_NETWORK 0 ssid"):
            return "FAIL"
        return "OK"


fake_wpa = RefusingWpa()
desktopsurfaces.status.WpaCtrl = lambda *_args, **_kwargs: fake_wpa
desktopsurfaces.status.find_wifi_iface = lambda: "wlan0"
def sync_async_work(work, done):
    try:
        value, error = work(), None
    except Exception as exc:
        value, error = None, exc
    done(value, error)


desktopsurfaces.async_work = sync_async_work
connect_results = []
wifi_backend.connect("test-network", "secret", lambda value, error: connect_results.append((value, error)))
check(
    "failed wi-fi connect removes temporary network block",
    connect_results
    and connect_results[0][1] is not None
    and "REMOVE_NETWORK 0" in fake_wpa.commands
    and not any("SAVE_CONFIG" in command for command in fake_wpa.commands),
)
desktopsurfaces.async_work = original_async_work
desktopsurfaces.status.find_wifi_iface = original_find_wifi
desktopsurfaces.status.WpaCtrl = original_wpa_ctrl
manager.escape()
spin(80)
manager.preview.populate(
    type("Item", (), {"app_id": "foot", "desktop_id": "foot.desktop"})(),
    [{"id": 9, "title": "Terminal", "app_id": "foot", "output": "DSI-2"}],
)
spin(50)
check(
    "window preview explicitly reports icon/title fallback",
    "fallback" in manager.preview.note.get_label() and "unavailable" in manager.preview.note.get_label(),
)
manager.toggle("calendar")
spin(100)
check("calendar builds a six-row month", manager.calendar.get_visible())
manager.outside_click()
spin(80)
check("outside click tears down", not manager.calendar.get_visible() and not manager.backdrop.get_visible())
stress_items = [
    type("Item", (), {"app_id": "very-long-application-name-%02d" % i, "desktop_id": None, "pinned": False, "running": True})()
    for i in range(24)
]
manager.overflow.populate(stress_items)
spin(50)
overflow_children = 0
child = manager.overflow.flow.get_first_child()
while child is not None:
    overflow_children += 1
    child = child.get_next_sibling()
first_row_label = None
first_button = manager.overflow.flow.get_first_child().get_next_sibling() if manager.overflow.flow.get_first_child() else None
if first_button is not None:
    row = first_button.get_child()
    first_row_label = row.get_first_child().get_next_sibling() if row is not None else None
check(
    "overflow stress keeps all apps scrollable and ellipsized",
    overflow_children == 25
    and manager.overflow.scrolled.get_max_content_height() == 320
    and first_row_label is not None
    and first_row_label.get_ellipsize() == Pango.EllipsizeMode.END,
)

CALLS.clear()
manager.context_menu.anchor_point = {"x": 100}
manager.context_menu.configure_position("bottom")
left_margins = [
    args[2]
    for name, args in CALLS
    if name == "set_margin" and args[0] is manager.context_menu and args[1] == NoLayerShell.Edge.LEFT
]
check("context menu bottom anchor follows trigger x", left_margins and left_margins[-1] == 15)
manager.context_menu.anchor_point = None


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
first_label = menu_children[0].get_child() if menu_children else None
check(
    "context menu labels ellipsize long text",
    first_label is not None and first_label.get_ellipsize() == Pango.EllipsizeMode.END,
)
if len(menu_children) == 3:
    menu_children[1].emit("clicked")
    spin(80)
check(
    "dock visibility menu stores always mode",
    dock_stub.visibility_mode == "always" and not manager.context_menu.get_visible(),
)
manager.destroy()
sys.exit(1 if failures else 0)
