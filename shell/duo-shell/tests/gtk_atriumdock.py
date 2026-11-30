"""The floating desktop Dock under GTK 4 (tests/run-gtk.sh).

The layer-shell client is stubbed, as in gtk_desk.py: layout, models, hit
allocations and drawing are real; compositor placement is not. Pictures go to
$OUT. Exit code 0 when every check holds.
"""

import os
import sys
import time

import cairo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gsk, Gtk  # noqa: E402

from duoshell import atriumdock, atriumlayout  # noqa: E402

CALLS = []


class NoLayerShell:
    class Edge:
        BOTTOM = 1
        LEFT = 2

    class Layer:
        TOP = 2
        OVERLAY = 3

    class KeyboardMode:
        NONE = 0

    def __getattr__(self, name):
        def call(*args):
            CALLS.append((name, args))

        return call


atriumdock.LayerShell = NoLayerShell()
OUT = os.environ.get("OUT", "/tmp")
failures = []


class Monitor:
    def __init__(self, name, w, h):
        self.name, self.w, self.h = name, w, h

    def get_connector(self):
        return self.name

    def get_geometry(self):
        r = Gdk.Rectangle()
        r.x, r.y, r.width, r.height = 0, 0, self.w, self.h
        return r


class Info:
    def __init__(self, desktop_id, name, icon):
        self.desktop_id = desktop_id
        self.name = name
        self.icon = Gio.ThemedIcon.new(icon)

    def get_id(self):
        return self.desktop_id

    def get_icon(self):
        return self.icon

    def get_display_name(self):
        return self.name


class Shell:
    DEFAULT_PINS = [
        "foot.desktop",
        "editor.desktop",
        "browser.desktop",
        "files.desktop",
        "photos.desktop",
        "music.desktop",
        "video.desktop",
    ]

    def __init__(self, pins=None):
        self.pinned = pins or list(self.DEFAULT_PINS)
        self.wc_state = {
            "laptop": {"on": True, "desk": "DSI-2", "keys": "DSI-1"},
            "windows": [
                {"id": 1, "app_id": "foot", "minimized": False, "placement": {"output": "DSI-2"}},
                {
                    "id": 2,
                    "app_id": "browser",
                    "minimized": False,
                    "placement": {"output": "DSI-2"},
                },
            ],
        }
        icons = {
            "foot.desktop": ("Foot", "utilities-terminal-symbolic"),
            "editor.desktop": ("Editor", "accessories-text-editor-symbolic"),
            "browser.desktop": ("Browser", "web-browser-symbolic"),
            "files.desktop": ("Files", "system-file-manager-symbolic"),
            "photos.desktop": ("Photos", "camera-photo-symbolic"),
            "music.desktop": ("Music", "audio-headphones-symbolic"),
            "video.desktop": ("Video", "camera-video-symbolic"),
        }
        self.infos = {}
        for desktop_id in self.DEFAULT_PINS:
            name, icon = icons[desktop_id]
            self.infos[desktop_id] = Info(desktop_id, name, icon)

    def app_index(self):
        index = {}
        for desktop_id in self.DEFAULT_PINS:
            app_id = desktop_id[: -len(".desktop")]
            index[desktop_id] = (app_id, app_id)
        index["foot.desktop"] = ("foot", "foot")
        index["browser.desktop"] = ("browser", "browser")
        return index, self.infos

    def toggle_pin(self, desktop_id):
        if desktop_id in self.pinned:
            self.pinned.remove(desktop_id)
            return False
        self.pinned.append(desktop_id)
        return True

    def desk_launch(self, name, info, display):
        self.launched = getattr(self, "launched", []) + [(name, info)]

    def toggle_desktop_surface(self, name, kind):
        self.desktop_toggled = getattr(self, "desktop_toggled", []) + [(name, kind)]

    def desktop_surface_manager_for(self, name):
        return None



def check(what, ok):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    if not ok:
        failures.append(what)


def spin(ms=100):
    end = time.monotonic() + ms / 1000.0
    ctx = GLib.MainContext.default()
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.005)


def iter_children(widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        child = child.get_next_sibling()


def render(widget, path):
    Gtk.WidgetPaintable.new(widget).snapshot(
        Gtk.Snapshot(), widget.get_width(), widget.get_height()
    )
    spin(180)
    w, h = widget.get_width(), widget.get_height()
    snap = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(widget).snapshot(snap, w, h)
    node = snap.to_node()
    if node is not None:
        renderer = Gsk.CairoRenderer()
        renderer.realize_for_display(Gdk.Display.get_default())
        texture = renderer.render_texture(node, None)
        texture.save_to_png(path)
        renderer.unrealize()
    if not os.path.exists(path):
        # Broadway can drop the first texture of a redraw; never turn that
        # renderer race into a product failure. Snapshot the same widget again.
        spin(120)
        snap = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(widget).snapshot(snap, w, h)
        node = snap.to_node()
        if node is not None:
            renderer = Gsk.CairoRenderer()
            renderer.realize_for_display(Gdk.Display.get_default())
            renderer.render_texture(node, None).save_to_png(path)
            renderer.unrealize()


def composite_800x600(dock_png, output, variant):
    surface = cairo.ImageSurface(cairo.Format.ARGB32, 800, 600)
    ctx = cairo.Context(surface)
    if variant == "light":
        stops = (
            (0.0, 0xEA / 255, 0xD0 / 255, 0xDC / 255),
            (0.48, 0xF5 / 255, 0xE6 / 255, 0xED / 255),
            (1.0, 0xD9 / 255, 0xBE / 255, 0xD0 / 255),
        )
    else:
        stops = (
            (0.0, 0x20 / 255, 0x23 / 255, 0x2A / 255),
            (0.52, 0x2D / 255, 0x32 / 255, 0x3C / 255),
            (1.0, 0x18 / 255, 0x1B / 255, 0x21 / 255),
        )
    gradient = cairo.LinearGradient(0, 0, 800, 600)
    for pos, red, green, blue in stops:
        gradient.add_color_stop_rgb(pos, red, green, blue)
    ctx.set_source(gradient)
    ctx.paint()
    ctx.set_source_rgba(22 / 255, 24 / 255, 30 / 255, 0.95)
    ctx.rectangle(80, 90, 640, 390)
    ctx.fill()
    dock = cairo.ImageSurface.create_from_png(dock_png)
    margin = atriumlayout.bottom_margin(600) - 8
    x = (800 - dock.get_width()) // 2
    y = 600 - margin - dock.get_height()
    ctx.set_source_surface(dock, x, y)
    ctx.paint()
    surface.write_to_png(output)


class ManualClock:
    """A frame-clock stand-in for broadway, which does not tick continuously."""

    def __init__(self, frame_us):
        self.frame_us = frame_us

    def get_frame_time(self):
        return self.frame_us


def pump_frames(dock, frames=40, start_us=None):
    if start_us is None:
        start_us = int((dock.last_frame_ms or 1000.0) * 1000.0) + 16666
    for frame in range(frames):
        if not dock._tick(dock.row, ManualClock(start_us + frame * 16666)):
            break


def run():
    css = Gtk.CssProvider()
    css.load_from_path(os.path.join(os.path.dirname(HERE), "duoshell", "style.css"))
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    app = Gtk.Application(application_id="org.duo2os.AtriumDockTest")
    app.register(None)
    shell = Shell()
    mon = Monitor("DSI-2", 800, 600)
    dock = atriumdock.AtriumDock(app, shell, mon)
    dock.update({"battery": (57, "Discharging"), "wifi": {"state": "connected", "rssi": -50}})
    dock.present()
    spin(500)

    check("surface is inside 800 px", dock.surface_width <= 800)
    check("surface height has headroom", dock.surface_height == 68)
    check(
        "bottom layer margin preserves the close 8 px visual margin",
        any(call == "set_margin" and args[2] == 0 for call, args in CALLS if len(args) >= 3),
    )
    check(
        "exclusive zone is zero",
        any(
            call == "set_exclusive_zone" and len(args) >= 2 and args[1] == 0 for call, args in CALLS
        ),
    )
    buttons = [c for c in iter_children(dock.row) if isinstance(c, Gtk.Button)]
    check("the row has seven app buttons plus launcher, status and clock", len(buttons) == 10)
    tasks = [c for c in buttons if c.has_css_class("task")]
    check("seven app hit plates", len(tasks) == 7)
    before = [(b.get_width(), b.get_height()) for b in tasks]
    check("launcher control is present", dock.launcher in buttons)
    check("tray control is present", dock.tray in buttons)
    dock.launcher.emit("clicked")
    dock.tray.emit("clicked")
    dock.clock_button.emit("clicked")
    check("launcher opens the desktop launcher", ("DSI-2", "launcher") in getattr(shell, "desktop_toggled", []))
    check("status opens the control center", ("DSI-2", "control_center") in getattr(shell, "desktop_toggled", []))
    check("clock opens the calendar", ("DSI-2", "calendar") in getattr(shell, "desktop_toggled", []))
    check("tray shows date and time", bool(dock.clock.get_label()) and bool(dock.date.get_label()))
    check("app hit targets meet the 40 DIP minimum", all(w >= 40 for w, _h in before))
    dock._pointer_motion(None, dock.row.get_width() / 2, 30)
    pump_frames(dock)
    after = [(b.get_width(), b.get_height()) for b in tasks]
    check("hover wave does not change base hit allocations", before == after)
    check("hover wave reached the icons", any(v.scale > 1.01 for _b, v in dock.app_visuals))
    dock._pointer_leave(None)
    pump_frames(dock)
    check("hover wave settles back", all(abs(v.scale - 1.0) < 0.01 for _b, v in dock.app_visuals))
    dock.set_material_variant("light")
    spin(120)
    dock.set_material_variant("dark")
    spin(600)
    dark_png = os.path.join(OUT, "atrium-dock-dark.png")
    render(dock, dark_png)
    composite_800x600(dark_png, os.path.join(OUT, "atrium-dock-dark-800x600.png"), "dark")
    dock.set_material_variant("light")
    spin(600)
    light_png = os.path.join(OUT, "atrium-dock-light.png")
    render(dock, light_png)
    composite_800x600(light_png, os.path.join(OUT, "atrium-dock-light-800x600.png"), "light")
    shell.wc_state["windows"][1].update({"x": 0, "y": 0, "w": 800, "h": 600})
    dock.populate()
    check("auto-hide targets hidden over a maximized desk window", dock.slide_target == 1.0)
    pump_frames(dock)
    check(
        "hide animation settles off screen",
        dock.slide == 1.0 and dock.body.shift_y >= dock.surface_height,
    )
    check(
        "edge sensor is present while hidden",
        dock.edge_sensor is not None and dock.edge_sensor.get_visible(),
    )
    sensor_size = dock.edge_sensor.get_default_size()
    check(
        "edge sensor is a narrow bottom strip",
        sensor_size.width <= 800 and 1 <= sensor_size.height <= 12,
    )
    dock.reveal_edge()
    pump_frames(dock)
    check("edge reveal restores the dock", dock.slide == 0.0 and dock.slide_target == 0.0)
    check("edge sensor hides with the dock revealed", not dock.edge_sensor.get_visible())
    shell.wc_state["windows"][1].update({"x": 80, "y": 90, "w": 640, "h": 390})
    dock.revealed = False
    dock.populate()
    pump_frames(dock)
    check(
        "floating windows leave auto-hide visible", dock.slide == 0.0 and dock.slide_target == 0.0
    )


    shell.wc_state["windows"][1].update({"fullscreen": True})
    dock.populate()
    pump_frames(dock)
    dock.reveal_edge()
    pump_frames(dock)
    check("fullscreen windows block edge reveal", dock.slide_target == 1.0)
    shell.wc_state["windows"][1].update({"fullscreen": False})
    dock.reveal_edge()
    pump_frames(dock)

    requests = []
    real_request = atriumdock.wc.request
    atriumdock.wc.request = lambda name, **args: requests.append((name, args)) or {}
    try:
        by_desktop = {item.desktop_id: item for item in dock.entries}
        dock.tap(by_desktop["foot.desktop"], shell.infos["foot.desktop"])
        dock.tap(by_desktop["browser.desktop"], shell.infos["browser.desktop"])
        dock.tap(by_desktop["editor.desktop"], shell.infos["editor.desktop"])
    finally:
        atriumdock.wc.request = real_request
    check(
        "tap activates a running non-front app",
        ("activate_window", {"window": 1}) in requests,
    )
    check(
        "tap minimizes the front app",
        ("minimize_window", {"window": 2}) in requests,
    )
    check(
        "tap launches an app with no window",
        getattr(shell, "launched", [])[-1][0] == "DSI-2",
    )
    before_pins = list(shell.pinned)
    dock.pin(by_desktop["foot.desktop"])
    check(
        "pin toggle uses the shared shell pin store",
        "foot.desktop" in before_pins and "foot.desktop" not in shell.pinned,
    )

    settings = Gtk.Settings.get_default()
    settings.set_property("gtk-enable-animations", False)
    dock.set_material_variant("dark")
    spin(20)
    check(
        "reduced motion makes dock material switch immediate",
        dock.material_variant == "dark" and abs(dock.background.mix) < 0.001,
    )
    settings.set_property("gtk-enable-animations", True)
    dock.close()

    many = Shell(["app%02d.desktop" % i for i in range(30)])
    crowded = atriumdock.AtriumDock(app, many, mon)
    crowded.present()
    spin(300)
    check("many pins use explicit overflow", crowded.has_overflow)
    check("overflow keeps the surface inside the output", crowded.surface_width <= 800)
    overflow = [
        c
        for c in iter_children(crowded.row)
        if isinstance(c, Gtk.Button) and c.has_css_class("dock-overflow")
    ]
    check("overflow affordance is visible", len(overflow) == 1)
    crowded.close()

    real_load_edge = atriumdock.dockmodel.load_edge
    atriumdock.dockmodel.load_edge = lambda _path: "left"
    try:
        left_shell = Shell(["foot.desktop", "browser.desktop", "editor.desktop"])
        left = atriumdock.AtriumDock(app, left_shell, mon)
        left.present()
        spin(300)
        left.populate(force=True)
        spin(500)
        pump_frames(left, frames=2)
        spin(120)
        check("left dock uses a narrow vertical surface", left.surface_width <= 90 and left.surface_height <= 600)
        check("left dock row is vertical", left.row.get_orientation() == Gtk.Orientation.VERTICAL)
        sizes = [b.measure(Gtk.Orientation.VERTICAL, -1)[0] for b, _v in left.app_visuals]
        check("left dock app hit targets meet the 40 DIP minimum", bool(sizes) and all(h >= 40 for h in sizes))
        left_shell.wc_state["windows"][1].update({"x": 0, "y": 0, "w": 800, "h": 600})
        left.populate()
        pump_frames(left)
        check("left auto-hide slides off the left edge", left.slide == 1.0 and left.body.shift_x <= -left.surface_width)
        sensor_size = left.edge_sensor.get_default_size()
        check(
            "left edge sensor is a narrow vertical strip",
            sensor_size.height <= 600 and 1 <= sensor_size.width <= 12,
        )
        left.close()
    finally:
        atriumdock.dockmodel.load_edge = real_load_edge



run()
sys.exit(1 if failures else 0)
