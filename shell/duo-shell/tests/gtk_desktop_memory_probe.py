"""Diagnostic surface-cycle memory probe (not part of the acceptance matrix)."""

import gc
import os
import resource
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from duoshell import apps, desktopsurfaces  # noqa: E402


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
        return lambda *args: None


desktopsurfaces.LayerShell = NoLayerShell()


def spin(ms=10):
    end = time.monotonic() + ms / 1000.0
    ctx = GLib.MainContext.default()
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.001)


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
        pass

    def leave_laptop(self):
        pass


def rss_kib():
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except OSError:
        pass
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


def counts():
    return len(gc.get_objects()), len(Gtk.Window.list_toplevels())


def sample(label):
    objs, toplevels = counts()
    print("%s rss_kib=%d gc_objects=%d toplevels=%d" % (label, rss_kib(), objs, toplevels), flush=True)


app = Gtk.Application(application_id="org.duo2os.DesktopMemoryProbe")
app.register(None)
shell = Shell()
fake_apps = [
    apps.App("app%d.desktop" % i, "App%d" % i, None, ["App%d" % i], "info%d" % i)
    for i in range(30)
]
desktopsurfaces.apps.installed_apps = lambda: list(fake_apps)
manager = desktopsurfaces.DesktopSurfaceManager(app, shell, Monitor())
spin(100)
sample("constructed")


def cycle(kind, rounds):
    for _ in range(rounds):
        manager.open(kind)
        spin(4)
        manager.outside_click()
        spin(4)


for kind in ("launcher", "control_center"):
    base = rss_kib()
    for round_index in range(5):
        cycle(kind, 20)
        gc.collect()
        spin(20)
        sample("%s-%d" % (kind, (round_index + 1) * 20))
    print("%s-delta rss_kib=%d" % (kind, rss_kib() - base), flush=True)

base = rss_kib()
for round_index in range(5):
    for _ in range(10):
        manager.open("launcher")
        spin(3)
        manager.outside_click()
        spin(3)
        manager.open("control_center")
        spin(3)
        manager.outside_click()
        spin(3)
    gc.collect()
    spin(20)
    sample("mixed-%d" % ((round_index + 1) * 20))
print("mixed-delta rss_kib=%d" % (rss_kib() - base), flush=True)
manager.destroy()
spin(80)
sample("destroyed")
