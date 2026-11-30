"""Laptop-mode desktop surfaces.

These GTK surfaces replace the legacy mobile desk menu/quick menu routes for
Desktop Mode only. They are layer-shell popovers owned by one per-output
DesktopSurfaceManager: one primary surface at a time, explicit nested
surfaces, a backdrop for outside clicks and two-stage Escape behaviour.
"""

import datetime
import gc
import os
import threading
import time

import cairo
import gi

gi.require_foreign("cairo")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

from . import apps, atriummath, desktopbackends, desktopmodel, dockmodel, status, system, volume, wc  # noqa: E402
from .i18n import _  # noqa: E402


def animations_enabled():
    settings = Gtk.Settings.get_default()
    if settings is None:
        return True
    return bool(settings.get_property("gtk-enable-animations"))


def frame_metrics_enabled():
    return os.path.isfile("/run/duo-shell-frame-metrics")


POPOVER_GAP = 12
DOCK_EDGE_MARGIN = 8
DOCK_THICKNESS = 52
POPOVER_MARGIN = POPOVER_GAP + DOCK_EDGE_MARGIN + DOCK_THICKNESS


def log(*args):
    print("duo-shell:", *args, flush=True)


def async_work(work, done):
    """Run a small blocking backend probe off GTK's main loop."""

    def run():
        try:
            value = work()
            error = None
        except Exception as e:  # backend adapters must report, never raise into GTK
            value, error = None, e
        GLib.idle_add(done, value, error)

    threading.Thread(target=run, daemon=True).start()


class WifiBackend:
    """wpa_supplicant backend used by Control Center. It never blocks GTK;
    all socket I/O is performed in one coalesced worker at a time."""

    def __init__(self):
        self._current_pending = []
        self._current_active = None

    def current(self, done, scan=False):
        self._current_pending.append((done, scan))
        self._pump_current()

    def _pump_current(self):
        if self._current_active is not None or not self._current_pending:
            return
        self._current_active = self._current_pending
        self._current_pending = []
        scan = any(request_scan for _done, request_scan in self._current_active)

        def work():
            iface = status.find_wifi_iface()
            if not iface:
                return {"state": "absent", "networks": [], "scan": scan}
            ctrl = status.WpaCtrl(iface, timeout=1.2)
            networks = []
            if scan:
                reply = ctrl.command("SCAN")
                if reply is not None and reply.startswith("OK"):
                    time.sleep(0.7)  # this is the worker thread, never GTK
                results = ctrl.command("SCAN_RESULTS")
                networks = desktopbackends.parse_scan_results(results or "")
            current = status.read_wifi(iface)
            return {
                "state": current.get("state"),
                "ssid": current.get("ssid"),
                "networks": networks,
                "scan": scan,
            }

        async_work(work, self._current_finished)

    def _current_finished(self, value, error):
        callbacks = self._current_active or []
        self._current_active = None
        for done, _scan in callbacks:
            done(value, error)
        self._pump_current()
        return False

    def disconnect(self, done):
        def work():
            iface = status.find_wifi_iface()
            if not iface:
                raise RuntimeError("no Wi-Fi device")
            ctrl = status.WpaCtrl(iface, timeout=1.2)
            reply = ctrl.command("DISCONNECT")
            return reply is not None and reply.startswith("OK")

        async_work(work, done)

    def connect(self, ssid, password, done):
        def work():
            iface = status.find_wifi_iface()
            if not iface:
                raise RuntimeError("no Wi-Fi device")
            ctrl = status.WpaCtrl(iface, timeout=2.0)
            reply = ctrl.command("ADD_NETWORK")
            try:
                net = int((reply or "").strip())
            except ValueError as e:
                raise RuntimeError("cannot create a Wi-Fi network") from e
            for cmd in desktopbackends.wifi_connect_commands(ssid, password)[1:]:
                args = [str(net) if a == "{NET}" else a for a in cmd[1:]]
                answer = ctrl.command(" ".join([cmd[0]] + args))
                if answer is not None and answer.startswith("FAIL"):
                    # The network block was created only for this attempt. Do
                    # not accumulate credential-bearing stale runtime entries
                    # after a refused/incomplete connect.
                    ctrl.command("REMOVE_NETWORK %d" % net)
                    raise RuntimeError("wpa_supplicant refused the network")
            return True

        async_work(work, done)


class BluetoothBackend:
    """Small asynchronous BlueZ object reader for the details section."""

    def __init__(self):
        self._read_pending = []
        self._read_active = None

    def read(self, done):
        self._read_pending.append(done)
        self._pump_read()

    def _pump_read(self):
        if self._read_active is not None or not self._read_pending:
            return
        self._read_active = self._read_pending
        self._read_pending = []
        self._read_uncoalesced(self._read_finished)

    def _read_finished(self, value, error):
        callbacks = self._read_active or []
        self._read_active = None
        for done in callbacks:
            done(value, error)
        self._pump_read()
        return False

    def _read_uncoalesced(self, done):
        def got_bus(bus, error):
            if bus is None:
                done(None, error)
                return
            bus.call(
                "org.bluez",
                "/",
                "org.freedesktop.DBus.ObjectManager",
                "GetManagedObjects",
                None,
                GLib.VariantType("(a{oa{sa{sv}}})"),
                Gio.DBusCallFlags.NONE,
                3000,
                None,
                self._objects_done(done),
            )

        Gio.bus_get(Gio.BusType.SYSTEM, None, lambda _o, r: self._bus_finish(r, got_bus))

    def _bus_finish(self, result, done):
        try:
            done(Gio.bus_get_finish(result), None)
        except GLib.Error as e:
            done(None, e)

    def _objects_done(self, done):
        def finish(bus, result):
            try:
                (objects,) = bus.call_finish(result).unpack()
                adapter = None
                devices = []
                for path, ifaces in sorted(objects.items()):
                    if "org.bluez.Adapter1" in ifaces:
                        a = ifaces["org.bluez.Adapter1"]
                        adapter = {
                            "path": path,
                            "powered": bool(a.get("Powered", False)),
                            "discovering": bool(a.get("Discovering", False)),
                        }
                    dev = ifaces.get("org.bluez.Device1")
                    if dev:
                        devices.append(
                            {
                                "path": path,
                                "name": str(
                                    dev.get("Name") or dev.get("Alias") or _("Bluetooth device")
                                ),
                                "connected": bool(dev.get("Connected", False)),
                                "paired": bool(dev.get("Paired", False)),
                                "trusted": bool(dev.get("Trusted", False)),
                            }
                        )
                done({"adapter": adapter, "devices": devices}, None)
            except GLib.Error as e:
                done(None, e)

        return finish

    def device_call(self, path, method, done, trusted=None):
        """One asynchronous BlueZ device method or Trusted property write."""

        def got_bus(bus, error):
            if bus is None:
                done(False, error)
                return
            if trusted is None:
                bus.call(
                    "org.bluez",
                    path,
                    "org.bluez.Device1",
                    method,
                    None,
                    None,
                    Gio.DBusCallFlags.NONE,
                    5000,
                    None,
                    self._device_done(done),
                )
            else:
                bus.call(
                    "org.bluez",
                    path,
                    "org.freedesktop.DBus.Properties",
                    "Set",
                    GLib.Variant(
                        "(ssv)", ("org.bluez.Device1", "Trusted", GLib.Variant("b", trusted))
                    ),
                    None,
                    Gio.DBusCallFlags.NONE,
                    5000,
                    None,
                    self._device_done(done),
                )

        Gio.bus_get(Gio.BusType.SYSTEM, None, lambda _o, r: self._bus_finish(r, got_bus))

    def _device_done(self, done):
        def finish(bus, result):
            try:
                bus.call_finish(result)
                done(True, None)
            except GLib.Error as e:
                done(False, e)

        return finish


class VolumeBackend:
    def __init__(self):
        self._read_pending = []
        self._read_active = None

    def read(self, done):
        self._read_pending.append(done)
        self._pump_read()

    def _pump_read(self):
        if self._read_active is not None or not self._read_pending:
            return
        self._read_active = self._read_pending
        self._read_pending = []
        self._read_uncoalesced(self._read_finished)

    def _read_finished(self, value, error):
        callbacks = self._read_active or []
        self._read_active = None
        for done in callbacks:
            done(value, error)
        self._pump_read()
        return False

    def _read_uncoalesced(self, done):
        try:
            proc = Gio.Subprocess.new(
                ["wpctl", "get-volume", volume.SINK],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE,
            )
        except GLib.Error as e:
            self._read_finished(None, e)
            return
        proc.communicate_utf8_async(None, None, lambda p, r: self._read_done(p, r, done))

    def _read_done(self, proc, result, done):
        try:
            _ok, out, _err = proc.communicate_utf8_finish(result)
            done(volume.parse_get_volume(out), None)
        except GLib.Error as e:
            done(None, e)

    def set_level(self, value, muted=False):
        value = max(0.0, min(1.0, float(value)))
        commands = [["wpctl", "set-volume", "-l", "%.1f" % volume.MAX, volume.SINK, "%.2f" % value]]
        if muted:
            commands.append(["wpctl", "set-mute", volume.SINK, "1"])
        for argv in commands:
            try:
                Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_SILENCE)
            except GLib.Error as e:
                log("control center: volume:", e.message)


class Backdrop(Gtk.Window):
    """Input-only full-output surface below the popover; clicks mean outside."""

    def __init__(self, app, monitor, on_outside):
        super().__init__(application=app)
        self.set_decorated(False)
        self.add_css_class("desktop-backdrop")
        LayerShell.init_for_window(self)
        LayerShell.set_namespace(self, "duo-desktop-backdrop")
        LayerShell.set_layer(self, LayerShell.Layer.TOP)
        LayerShell.set_monitor(self, monitor)
        for edge in (
            LayerShell.Edge.TOP,
            LayerShell.Edge.BOTTOM,
            LayerShell.Edge.LEFT,
            LayerShell.Edge.RIGHT,
        ):
            LayerShell.set_anchor(self, edge, True)
        LayerShell.set_keyboard_mode(self, LayerShell.KeyboardMode.NONE)
        LayerShell.set_exclusive_zone(self, 0)
        click = Gtk.GestureClick()
        click.connect("pressed", lambda *_a: on_outside())
        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._key)
        self.add_controller(click)
        self.add_controller(key)
        self.on_outside = on_outside

    def _key(self, _c, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape:
            self.on_outside(escape=True)
            return True
        return False


class DesktopSurface(Gtk.Window):
    def __init__(self, app, monitor, manager, name, width, height=-1, align="center"):
        super().__init__(application=app)
        self.monitor = monitor
        self.manager = manager
        self.surface_name = name
        self.set_decorated(False)
        self.add_css_class("desktop-popover")
        self.add_css_class("desktop-" + name.replace("_", "-"))
        LayerShell.init_for_window(self)
        LayerShell.set_namespace(self, "duo-desktop-" + name.replace("_", "-"))
        LayerShell.set_layer(self, LayerShell.Layer.OVERLAY)
        LayerShell.set_monitor(self, monitor)
        LayerShell.set_keyboard_mode(self, LayerShell.KeyboardMode.ON_DEMAND)
        LayerShell.set_exclusive_zone(self, 0)
        self.align = align
        self.default_width = width
        self.default_height = height
        self.set_default_size(width, height)
        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._key)
        self.add_controller(key)
        self.connect("notify::has-focus", self._focus)

    def configure_position(self, edge):
        for e in (
            LayerShell.Edge.TOP,
            LayerShell.Edge.BOTTOM,
            LayerShell.Edge.LEFT,
            LayerShell.Edge.RIGHT,
        ):
            LayerShell.set_anchor(self, e, False)
            LayerShell.set_margin(self, e, 0)
        if edge == "left":
            LayerShell.set_anchor(self, LayerShell.Edge.LEFT, True)
            LayerShell.set_margin(self, LayerShell.Edge.LEFT, POPOVER_MARGIN)
            if self.align == "end":
                LayerShell.set_anchor(self, LayerShell.Edge.BOTTOM, True)
                LayerShell.set_margin(self, LayerShell.Edge.BOTTOM, 12)
        else:
            LayerShell.set_anchor(self, LayerShell.Edge.BOTTOM, True)
            LayerShell.set_margin(self, LayerShell.Edge.BOTTOM, POPOVER_MARGIN)
            if self.align == "end":
                LayerShell.set_anchor(self, LayerShell.Edge.RIGHT, True)
                LayerShell.set_margin(self, LayerShell.Edge.RIGHT, 12)
            elif self.align == "start":
                LayerShell.set_anchor(self, LayerShell.Edge.LEFT, True)
                LayerShell.set_margin(self, LayerShell.Edge.LEFT, 12)

    def _key(self, _c, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape:
            self.manager.escape()
            return True
        return False

    def _focus(self, *_args):
        # Layer-shell focus can move transiently while a surface maps. Outside
        # dismissal is explicit through the backdrop; never guess focus loss.
        return

    def present_surface(self):
        self.configure_position(self.manager.edge())
        self.present()


class LauncherSurface(DesktopSurface):
    def __init__(self, app, monitor, manager):
        super().__init__(app, monitor, manager, "launcher", 440, 448, "center")
        self.manager = manager
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        outer.add_css_class("popover-content")
        outer.add_css_class("launcher-content")
        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text(_("Search apps"))
        self.search.connect("search-changed", lambda *_a: self.populate())
        outer.append(self.search)
        self.caption = Gtk.Label()
        self.caption.add_css_class("launcher-caption")
        self.caption.set_halign(Gtk.Align.START)
        self.caption.set_ellipsize(Pango.EllipsizeMode.END)
        outer.append(self.caption)
        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.set_vexpand(True)
        self.scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.flow = Gtk.FlowBox()
        self.flow.set_max_children_per_line(5)
        self.flow.set_min_children_per_line(5)
        self.flow.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.flow.set_can_focus(True)
        self.flow.set_row_spacing(5)
        self.flow.set_column_spacing(5)
        self.scrolled.set_child(self.flow)
        outer.append(self.scrolled)
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("launcher-footer")
        keys_hint = Gtk.Label(label=_("↑↓←→ navigate · Enter launch · Esc close"))
        keys_hint.add_css_class("launcher-keys-hint")
        keys_hint.set_hexpand(True)
        keys_hint.set_halign(Gtk.Align.START)
        keys_hint.set_ellipsize(Pango.EllipsizeMode.END)
        footer.append(keys_hint)
        settings = Gtk.Button(label=_("Settings"))
        settings.add_css_class("launcher-footer-button")
        settings.connect("clicked", lambda *_a: self.manager.launch_settings())
        self.settings_button = settings
        leave = Gtk.Button(label=_("Exit Laptop Mode"))
        leave.add_css_class("launcher-footer-button")
        leave.add_css_class("launcher-exit")
        leave.connect("clicked", lambda *_a: self.manager.leave_laptop())
        self.exit_button = leave
        footer.append(settings)
        footer.append(leave)
        outer.append(footer)
        self.set_child(outer)
        self.apps = []
        self.app_buttons = []
        self._populate_key = None
        self._populated_at = 0.0
        search_keys = Gtk.EventControllerKey()
        search_keys.connect("key-pressed", self._search_key)
        self.search.add_controller(search_keys)
        flow_keys = Gtk.EventControllerKey()
        flow_keys.connect("key-pressed", self._flow_key)
        self.flow.add_controller(flow_keys)

    def present_surface(self):
        self.populate()
        super().present_surface()
        GLib.idle_add(lambda: self.search.grab_focus() and False)

    def populate(self):
        self.apps = apps.installed_apps()
        query = self.search.get_text()
        key = (
            query,
            tuple(app.app_id for app in self.apps),
            tuple(self.manager.shell.pinned or []),
            getattr(self.manager.shell, "apps_version", 0),
        )
        # Opening and closing the Launcher must not rebuild thirty-plus GTK
        # widgets every time. The key still changes for real app/pin/query
        # changes; the shell's AppInfoMonitor increments apps_version when
        # desktop entries change in place.
        if key == self._populate_key and self.app_buttons:
            self.caption.set_label(
                _("%(count)d applications · right-click or long-press to pin")
                % {"count": len(self.apps)}
            )
            self._select_index(0, focus=False)
            return
        self._populate_key = key
        self._populated_at = time.monotonic()
        child = self.flow.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.flow.remove(child)
            child = nxt
        self.app_buttons = []
        shown = 0
        for app in self.apps:
            if not apps.matches(query, app.fields):
                continue
            shown += 1
            button = Gtk.Button()
            button.add_css_class("launcher-app")
            button.set_size_request(76, 72)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            image = Gtk.Image()
            if app.icon is not None:
                image.set_from_gicon(app.icon)
            else:
                image.set_from_icon_name("application-x-executable-symbolic")
            image.set_pixel_size(26)
            label = Gtk.Label(label=app.short)
            label.add_css_class("app-name")
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_max_width_chars(10)
            box.append(image)
            box.append(label)
            overlay = Gtk.Overlay()
            overlay.set_child(box)
            pin = Gtk.Image.new_from_icon_name("starred-symbolic")
            pin.set_pixel_size(9)
            pin.add_css_class("launcher-pin")
            pin.set_halign(Gtk.Align.END)
            pin.set_valign(Gtk.Align.START)
            pin.set_visible(app.app_id in (self.manager.shell.pinned or []))
            overlay.add_overlay(pin)
            button.set_child(overlay)
            button.set_tooltip_text(app.name)
            button.connect("clicked", lambda _b, a=app: self.manager.launch_app(a))
            gesture = Gtk.GestureClick()
            gesture.set_button(3)
            gesture.connect("pressed", lambda _g, _n, x, y, a=app: self.manager.open_app_context(a))
            button.add_controller(gesture)
            long_press = Gtk.GestureLongPress()
            long_press.connect("pressed", lambda _g, x, y, a=app: self.manager.open_app_context(a))
            button.add_controller(long_press)
            self.flow.append(button)
            flow_child = button.get_parent()
            self.app_buttons.append((flow_child, button, app))
        total = len(self.apps)
        self.caption.set_label(
            _("%(count)d applications · right-click or long-press to pin") % {"count": total}
        )
        if not shown:
            empty = Gtk.Label(label=_("No applications found"))
            empty.add_css_class("dim-label")
            empty.set_size_request(330, 80)
            empty.set_halign(Gtk.Align.CENTER)
            empty.set_valign(Gtk.Align.CENTER)
            self.flow.append(empty)
        self._select_index(0, focus=False)

    def _select_index(self, index, focus=True):
        if not self.app_buttons:
            return False
        index = max(0, min(len(self.app_buttons) - 1, index))
        child, _button, _app = self.app_buttons[index]
        self.flow.select_child(child)
        if focus:
            self.flow.grab_focus()
        return True

    def _selected_index(self):
        selected = self.flow.get_selected_children()
        if not selected:
            return -1
        child = selected[0]
        for i, (candidate, _button, _app) in enumerate(self.app_buttons):
            if candidate is child:
                return i
        return -1

    def _activate_index(self, index):
        if 0 <= index < len(self.app_buttons):
            self.manager.launch_app(self.app_buttons[index][2])
            return True
        return False

    def _search_key(self, _c, keyval, _code, _state):
        if keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down):
            return self._select_index(max(0, self._selected_index()))
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            return self._activate_index(max(0, self._selected_index()))
        return False

    def _flow_key(self, _c, keyval, _code, _state):
        index = self._selected_index()
        if index < 0:
            index = 0
        columns = 5
        delta = {
            Gdk.KEY_Left: -1,
            Gdk.KEY_Right: 1,
            Gdk.KEY_Up: -columns,
            Gdk.KEY_Down: columns,
            Gdk.KEY_KP_Left: -1,
            Gdk.KEY_KP_Right: 1,
            Gdk.KEY_KP_Up: -columns,
            Gdk.KEY_KP_Down: columns,
        }.get(keyval)
        if delta is not None:
            return self._select_index(index + delta)
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            return self._activate_index(index)
        if keyval == Gdk.KEY_Escape:
            self.manager.escape()
            return True
        return False


class ControlCenterSurface(DesktopSurface):
    """Contract-shaped Control Center with same-surface detail pages."""

    WIDTH = 340
    MORPH_MS = 320

    def __init__(self, app, monitor, manager):
        super().__init__(app, monitor, manager, "control-center", self.WIDTH, -1, "end")
        self.wifi_backend = WifiBackend()
        self.bt_backend = BluetoothBackend()
        self.volume_backend = VolumeBackend()
        self.wifi_networks = []
        self.bt_devices = []
        self.bt_powered = False
        self.wifi_detail_open = False
        self.bt_detail_open = False
        self.selected_network = None
        self.current_ssid = None
        self._quiet = False
        self._morph_tick = None
        self._wifi_generation = 0
        self._bt_generation = 0
        self._scanning = False
        self._morph_frame_times = None

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.add_css_class("popover-content")
        outer.add_css_class("cc-content")
        self.error = Gtk.Label()
        self.error.add_css_class("error")
        self.error.set_halign(Gtk.Align.START)
        self.error.set_visible(False)
        outer.append(self.error)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(self.MORPH_MS)
        self.stack.set_hhomogeneous(False)
        self.stack.set_vhomogeneous(False)
        outer.append(self.stack)
        self._morph_shape_value = 0.0
        self._morph_radius_class = None

        self.pages = {
            "main": self._build_main_page(),
            "wifi": self._build_wifi_page(),
            "bluetooth": self._build_bt_page(),
        }
        for name, page in self.pages.items():
            self.stack.add_named(page, name)
        self.stack.set_visible_child_name("main")
        self.outer = outer
        self.outer.set_valign(Gtk.Align.END)
        shell_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        shell_box.set_valign(Gtk.Align.FILL)
        shell_box.append(outer)
        self.set_child(shell_box)
        self.connect("realize", lambda *_a: self._queue_input_sync())
        self.connect("notify::visible", self._visible_changed)

    # ---------- construction ----------

    def _build_main_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.add_css_class("cc-main-page")
        self.main_page = page
        grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        self.main_grid = grid
        grid.set_column_homogeneous(True)
        self.toggles = {}
        self.module_subtitles = {}
        for column, (key, label, icon) in enumerate(
            [
                ("wifi", _("Wi-Fi"), "network-wireless-symbolic"),
                ("bluetooth", _("Bluetooth"), "bluetooth-active-symbolic"),
            ]
        ):
            module = self._split_module(key, label, icon)
            grid.attach(module, column, 0, 1, 1)
        page.append(grid)

        sliders = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        sliders.add_css_class("cc-card")
        self.brightness_scale = self._slider_row(
            sliders, _("Brightness"), self._brightness_changed, "brightness"
        )
        self.volume_scale = self._slider_row(sliders, _("Volume"), self._volume_changed, "volume")
        page.append(sliders)

        status_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        status_card.add_css_class("cc-card")
        self.battery_label = Gtk.Label()
        self.battery_label.set_halign(Gtk.Align.START)
        self.posture_label = Gtk.Label()
        self.posture_label.set_halign(Gtk.Align.START)
        self.posture_label.add_css_class("dim-label")
        status_card.append(self.battery_label)
        status_card.append(self.posture_label)
        page.append(status_card)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("cc-footer")
        settings = Gtk.Button(label=_("Settings"))
        settings.add_css_class("cc-footer-button")
        settings.set_hexpand(True)
        settings.connect("clicked", lambda *_a: self.manager.launch_settings())
        leave = Gtk.Button(label=_("Exit Laptop Mode"))
        leave.add_css_class("cc-footer-button")
        leave.add_css_class("cc-exit")
        leave.set_hexpand(True)
        leave.connect("clicked", lambda *_a: self.manager.leave_laptop())
        footer.append(settings)
        footer.append(leave)
        page.append(footer)
        return page

    def _split_module(self, key, label, icon_name):
        module = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        module.add_css_class("cc-module")
        toggle = Gtk.ToggleButton()
        toggle.add_css_class("cc-module-toggle")
        image = Gtk.Image.new_from_icon_name(icon_name)
        image.set_pixel_size(20)
        toggle.set_child(image)
        toggle.connect("toggled", self._module_toggled, key)
        detail = Gtk.Button()
        detail.add_css_class("cc-module-detail")
        detail.set_hexpand(True)
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text.set_hexpand(True)
        title = Gtk.Label(label=label)
        title.add_css_class("cc-module-title")
        title.set_halign(Gtk.Align.START)
        subtitle = Gtk.Label(label=_("loading…"))
        subtitle.add_css_class("cc-module-subtitle")
        subtitle.set_halign(Gtk.Align.START)
        subtitle.set_ellipsize(Pango.EllipsizeMode.END)
        text.append(title)
        text.append(subtitle)
        chevron = Gtk.Image.new_from_icon_name("go-next-symbolic")
        chevron.set_pixel_size(12)
        box.append(text)
        box.append(chevron)
        detail.set_child(box)
        detail.connect("clicked", lambda *_a, k=key: self.open_detail(k))
        setattr(self, key + "_detail_trigger", detail)
        module.append(toggle)
        module.append(detail)
        self.toggles[key] = toggle
        self.module_subtitles[key] = subtitle
        return module

    def _slider_row(self, outer, label, callback, key):
        row = Gtk.Box(spacing=8)
        name = Gtk.Label(label=label)
        name.add_css_class("cc-slider-name")
        row.append(name)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        scale.set_hexpand(True)
        scale.set_draw_value(False)
        scale.connect("value-changed", callback)
        row.append(scale)
        value = Gtk.Label(label="—")
        value.add_css_class("cc-slider-value")
        row.append(value)
        scale.connect("value-changed", lambda sc: value.set_label("%d%%" % round(sc.get_value())))
        setattr(self, key + "_value_label", value)
        outer.append(row)
        return scale

    def _detail_header(self, key, title):
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        header.add_css_class("cc-detail-header")
        back = Gtk.Button(label="‹ " + _("Back"))
        back.add_css_class("cc-header-button")
        back.connect("clicked", lambda *_a: self.back_to_main())
        title_label = Gtk.Label(label=title)
        title_label.add_css_class("cc-detail-title")
        title_label.set_hexpand(True)
        switch = Gtk.Switch()
        switch.set_valign(Gtk.Align.CENTER)
        switch.connect("state-set", self._detail_switch, key)
        close = Gtk.Button(label=_("Close"))
        close.add_css_class("cc-header-button")
        close.connect("clicked", lambda *_a: self.close_surface())
        header.append(back)
        header.append(title_label)
        header.append(switch)
        header.append(close)
        setattr(self, key + "_back_button", back)
        setattr(self, key + "_switch", switch)
        return header

    def _build_wifi_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.add_css_class("cc-detail-page")
        page.append(self._detail_header("wifi", _("Wi-Fi Networks")))
        self.wifi_scan_label = Gtk.Label(label=_("Scanning…"))
        self.wifi_scan_label.add_css_class("dim-label")
        self.wifi_scan_label.set_halign(Gtk.Align.START)
        self.wifi_scan_label.set_visible(False)
        page.append(self.wifi_scan_label)
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_min_content_height(150)
        scrolled.set_max_content_height(238)
        self.wifi_networks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        scrolled.set_child(self.wifi_networks_box)
        page.append(scrolled)

        self.wifi_form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.wifi_form.add_css_class("cc-card")
        self.wifi_password = Gtk.Entry()
        self.wifi_password.set_visibility(False)
        self.wifi_password.set_placeholder_text(_("Wi-Fi password"))
        self.wifi_form.append(self.wifi_password)
        actions = Gtk.Box(spacing=6)
        cancel = Gtk.Button(label=_("Cancel"))
        cancel.add_css_class("cc-small-button")
        cancel.connect("clicked", lambda *_a: self._clear_wifi_selection())
        self.wifi_connect = Gtk.Button(label=_("Connect"))
        self.wifi_connect.add_css_class("cc-small-button")
        self.wifi_connect.add_css_class("suggested-action")
        self.wifi_connect.connect("clicked", self._connect_wifi)
        actions.append(cancel)
        actions.append(self.wifi_connect)
        self.wifi_form.append(actions)
        self.wifi_form.set_visible(False)
        page.append(self.wifi_form)

        footer = Gtk.Box(spacing=6)
        refresh = Gtk.Button(label=_("Refresh scan"))
        refresh.add_css_class("cc-small-button")
        refresh.connect("clicked", lambda *_a: self.refresh_wifi(scan=True))
        full = Gtk.Button(label=_("Network settings"))
        full.add_css_class("cc-small-button")
        full.connect("clicked", lambda *_a: self.open_settings_page("wifi"))
        footer.append(refresh)
        full.set_hexpand(True)
        footer.append(full)
        page.append(footer)
        return page

    def _build_bt_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.add_css_class("cc-detail-page")
        page.append(self._detail_header("bluetooth", _("Bluetooth Devices")))
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_min_content_height(150)
        scrolled.set_max_content_height(238)
        self.bt_detail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        scrolled.set_child(self.bt_detail)
        page.append(scrolled)
        footer = Gtk.Box(spacing=6)
        hint = Gtk.Label(label=_("Paired devices connect here · pair in Settings"))
        hint.add_css_class("dim-label")
        hint.set_ellipsize(Pango.EllipsizeMode.END)
        hint.set_max_width_chars(24)
        hint.set_hexpand(True)
        hint.set_halign(Gtk.Align.START)
        settings = Gtk.Button(label=_("Settings"))
        settings.add_css_class("cc-small-button")
        settings.connect("clicked", lambda *_a: self.open_settings_page("bluetooth"))
        footer.append(hint)
        footer.append(settings)
        page.append(footer)
        return page

    def _visible_changed(self, *_args):
        if not self.get_visible():
            self._wifi_generation += 1
            self._bt_generation += 1
            self._scanning = False

    # ---------- page state and morph ----------

    def _apply_morph_shape(self, detailness):
        """Merge main-page modules visually as detailness goes 0→1.

        The outer popover radius stays at the locked 20-DIP token. The main
        tiles' shared/outer corner grows from the token inner 12 toward that
        outer 20 while their gaps close, so the transition reads as tiles
        merging rather than independent cards merely fading.
        """
        detailness = max(0.0, min(1.0, float(detailness)))
        self._morph_shape_value = detailness
        gap = round(8 * (1.0 - detailness))
        if hasattr(self, "main_grid"):
            if self.main_grid.get_row_spacing() != gap:
                self.main_grid.set_column_spacing(gap)
                self.main_grid.set_row_spacing(gap)
        if hasattr(self, "main_page"):
            if self.main_page.get_spacing() != gap:
                self.main_page.set_spacing(gap)
        # Radius uses pre-compiled style.css classes: re-parsing a provider
        # every frame would invalidate style for the whole widget tree.
        inner_radius = round(12 + 8 * detailness)
        cls = None if inner_radius <= 12 else "cc-radius-%d" % inner_radius
        if cls != self._morph_radius_class and hasattr(self, "main_page"):
            if self._morph_radius_class is not None:
                self.main_page.remove_css_class(self._morph_radius_class)
            if cls is not None:
                self.main_page.add_css_class(cls)
            self._morph_radius_class = cls

    def _sync_input_region(self):
        """Limit input to the visible card while the transparent morph shell
        is temporarily taller; otherwise the empty top area would swallow an
        outside click that belongs to the backdrop."""
        surface = self.get_surface()
        if surface is None or not hasattr(self, "outer"):
            return
        width = max(1, self.get_width())
        surface_height = max(1, self.get_height())
        visible_height = self.outer.get_allocated_height()
        if visible_height <= 1:
            visible_height = surface_height
        visible_height = min(surface_height, max(1, visible_height))
        top = max(0, surface_height - visible_height)
        region = cairo.Region(cairo.RectangleInt(0, top, width, visible_height))
        surface.set_input_region(region)

    def _queue_input_sync(self):
        # No persistent timer: one layout pass now and one after the layer
        # surface's configure/resize has had a chance to settle.
        GLib.idle_add(lambda: self._sync_input_region() or False)
        GLib.timeout_add(80, lambda: self._sync_input_region() or False)

    def _natural_height(self, page):
        # The main page's spacing is part of the merge morph. Endpoint height
        # must nevertheless be measured at its normal token spacing, otherwise
        # a reversal back to main targets the compressed intermediate height
        # and can finish visually early/stall before restoring natural sizing.
        restore = None
        if page is getattr(self, "main_page", None) and hasattr(self, "main_grid"):
            restore = (
                self.main_page.get_spacing(),
                self.main_grid.get_row_spacing(),
                self.main_grid.get_column_spacing(),
            )
            self.main_page.set_spacing(8)
            self.main_grid.set_row_spacing(8)
            self.main_grid.set_column_spacing(8)
        try:
            _minimum, natural, _mb, _nb = page.measure(Gtk.Orientation.VERTICAL, self.WIDTH)
            return max(160, natural + 32)
        except (AttributeError, TypeError):
            return 260
        finally:
            if restore is not None:
                self.main_page.set_spacing(restore[0])
                self.main_grid.set_row_spacing(restore[1])
                self.main_grid.set_column_spacing(restore[2])

    def _cancel_morph(self):
        if self._morph_tick is not None:
            self.remove_tick_callback(self._morph_tick)
            self._morph_tick = None

    def _morph_to(self, name):
        current = self.outer.get_allocated_height()
        target = self._natural_height(self.pages[name])
        if current <= 1:
            current = target
        start_time = [None]
        self._cancel_morph()
        if not animations_enabled():
            self.stack.set_transition_duration(0)
            self.outer.set_size_request(-1, -1)
            self.set_default_size(self.WIDTH, -1)
            self.stack.set_visible_child_name(name)
            self._apply_morph_shape(0.0 if name == "main" else 1.0)
            return
        self.stack.set_transition_duration(self.MORPH_MS)
        self.stack.set_visible_child_name(name)
        self._morph_frame_times = [] if frame_metrics_enabled() else None
        # Never resize the layer-shell surface frame by frame: every such
        # resize is a compositor configure roundtrip. During the short morph
        # the transparent window is fixed to the larger endpoint while the
        # visible card grows inside it, bottom-aligned. One surface resize at
        # the end restores exact input geometry.
        self.set_default_size(self.WIDTH, max(current, target))
        self.outer.set_size_request(self.WIDTH, current)

        def tick(_widget, clock):
            now = clock.get_frame_time()
            if self._morph_frame_times is not None:
                self._morph_frame_times.append(now)
            if start_time[0] is None:
                start_time[0] = now
            elapsed = max(0, now - start_time[0]) / 1000000.0
            t = min(1.0, elapsed / (self.MORPH_MS / 1000.0))
            # Raised-cosine finite-duration ease; interruption starts from the
            # currently allocated height rather than snapping back.
            eased = atriummath.raised_cosine_ease(t)
            self.outer.set_size_request(
                self.WIDTH, round(current + (target - current) * eased)
            )
            detailness = eased if name != "main" else 1.0 - eased
            self._apply_morph_shape(detailness)
            self._sync_input_region()
            # t=0 produces no geometry change. Without explicit damage the
            # frame clock can go idle before eased motion becomes visible,
            # especially on backends/compositors with no unrelated damage.
            self.outer.queue_draw()
            if t >= 1.0:
                self.outer.set_size_request(-1, -1)
                self.set_default_size(self.WIDTH, -1)
                self._apply_morph_shape(0.0 if name == "main" else 1.0)
                self._sync_input_region()
                self._queue_input_sync()
                if self._morph_frame_times is not None:
                    stats = atriummath.frame_interval_stats(self._morph_frame_times)
                    log(
                        "control center morph %s frames=%d mean_ms=%.2f p95_ms=%.2f max_ms=%.2f"
                        % (
                            name,
                            stats["frames"],
                            stats["mean_ms"],
                            stats["p95_ms"],
                            stats["max_ms"],
                        )
                    )
                self._morph_frame_times = None
                self._morph_tick = None
                return False
            return True

        self._morph_tick = self.add_tick_callback(tick)

    def open_detail(self, key):
        self._last_detail_key = key
        self.wifi_detail_open = key == "wifi"
        self.bt_detail_open = key == "bluetooth"
        if key == "wifi":
            self.refresh_wifi(scan=True)
        else:
            self.read_bluetooth()
        self._morph_to(key)
        button = getattr(self, key + "_back_button", None)
        if button is not None:
            GLib.idle_add(lambda: button.grab_focus() and False)

    def toggle_wifi_detail(self):
        self.back_to_main() if self.wifi_detail_open else self.open_detail("wifi")

    def toggle_bt_detail(self):
        self.back_to_main() if self.bt_detail_open else self.open_detail("bluetooth")

    def back_to_main(self):
        self.wifi_detail_open = False
        self.bt_detail_open = False
        self.selected_network = None
        if hasattr(self, "wifi_form"):
            self.wifi_form.set_visible(False)
        self._morph_to("main")
        trigger = getattr(self, getattr(self, "_last_detail_key", "wifi") + "_detail_trigger", None)
        if trigger is not None:
            GLib.idle_add(lambda: trigger.grab_focus() and False)

    def close_surface(self):
        self._wifi_generation += 1
        self._scanning = False
        self.back_to_main()
        self.manager.controller.close_all()
        self.manager.sync()

    def _key(self, _c, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape and (self.wifi_detail_open or self.bt_detail_open):
            self.back_to_main()
            return True
        return super()._key(_c, keyval, _code, _state)

    def present_surface(self):
        self.back_to_main()
        self.refresh()
        super().present_surface()

    # ---------- real backend state ----------

    def refresh(self):
        st = self.manager.shell.state or {}
        wifi = st.get("wifi") or {}
        self.current_ssid = wifi.get("ssid")
        self._quiet = True
        wifi_on = not bool(system.rfkill_blocked("wlan"))
        bt_on = bool(st.get("bluetooth"))
        self.toggles["wifi"].set_active(wifi_on)
        self.toggles["bluetooth"].set_active(bt_on)
        if hasattr(self, "wifi_switch"):
            self.wifi_switch.set_active(wifi_on)
        if hasattr(self, "bluetooth_switch"):
            self.bluetooth_switch.set_active(bt_on)
        percent = system.backlight_percent()
        if percent is not None:
            self.brightness_scale.set_value(percent)
        self._quiet = False

        battery = st.get("battery") or (None, None)
        battery_percent = battery[0] if isinstance(battery, (list, tuple)) else None
        charging = bool(battery[1]) if isinstance(battery, (list, tuple)) and len(battery) > 1 else False
        battery_text = (
            _("Battery: unknown")
            if battery_percent is None
            else _("Battery · %(percent)d%%") % {"percent": battery_percent}
        )
        if charging:
            battery_text += " · " + _("charging")
        self.battery_label.set_label(battery_text)
        self.module_subtitles["wifi"].set_label(wifi.get("ssid") or wifi.get("state") or _("unknown"))
        self.module_subtitles["bluetooth"].set_label(_("on") if bt_on else _("off"))
        laptop = (self.manager.shell.wc_state or {}).get("laptop") or {}
        keyboard = laptop.get("keyboard")
        input_text = _("physical keyboard") if keyboard == "present" else _("virtual keyboard")
        self.posture_label.set_label(
            "%s · %s · %s" % (_("Laptop Mode"), input_text, laptop.get("keys") or _("Input Deck"))
        )
        if not self._scanning:
            self._wifi_generation += 1
            generation = self._wifi_generation
            self.wifi_backend.current(
                lambda value, error: self._wifi_done(value, error, generation), scan=False
            )
        self.read_bluetooth()
        self.volume_backend.read(self._volume_done)

    def _brightness_changed(self, scale):
        if not self._quiet:
            system.helper("brightness", int(scale.get_value()))

    def _volume_changed(self, scale):
        if not self._quiet:
            self.volume_backend.set_level(scale.get_value() / 100.0)

    def _update_target_button(self):
        return

    def _module_toggled(self, button, key):
        if self._quiet:
            return
        self._set_radio(key, button.get_active())

    def _detail_switch(self, switch, state, key):
        if not self._quiet:
            self._set_radio(key, state)
        return False

    def _set_radio(self, key, on):
        if key == "wifi":
            system.helper("wifi", "on" if on else "off", done=lambda _ok: self.refresh())
        elif key == "bluetooth":
            if self.manager.shell.bluetooth is not None:
                self.manager.shell.bluetooth.set_powered(on)
            if system.rfkill_blocked("bluetooth") and on:
                system.helper("bluetooth", "on")

    def open_settings_page(self, page):
        self.manager.controller.close_all()
        self.manager.sync()
        try:
            wc.request("expect_window", output=self.manager.output())
        except (OSError, RuntimeError, ValueError) as e:
            log("control center: expect_window:", e)
        try:
            Gio.Subprocess.new(["duo-settings", page], Gio.SubprocessFlags.STDOUT_SILENCE)
        except GLib.Error as e:
            log("control center: settings page:", e.message)

    # ---------- Wi-Fi detail ----------

    def refresh_wifi(self, scan=False):
        self._scanning = True
        self.wifi_scan_label.set_visible(True)
        self._wifi_generation += 1
        generation = self._wifi_generation
        self.wifi_backend.current(
            lambda value, error: self._wifi_done(value, error, generation), scan=True
        )

    def _clear_box(self, box):
        child = box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            box.remove(child)
            child = nxt

    def _populate_wifi_detail(self):
        self._queue_input_sync()
        self._clear_box(self.wifi_networks_box)
        if not self.wifi_networks:
            if not self.toggles["wifi"].get_active():
                text = _("Wi-Fi is off")
            elif self._scanning:
                text = _("Scanning…")
            else:
                text = _("No Wi-Fi networks found")
            lab = Gtk.Label(label=text)
            lab.add_css_class("dim-label")
            lab.set_halign(Gtk.Align.START)
            self.wifi_networks_box.append(lab)
            return
        for network in self.wifi_networks[:8]:
            button = Gtk.Button()
            button.add_css_class("cc-network-row")
            row = Gtk.Box(spacing=7)
            row.set_hexpand(True)
            name = Gtk.Label(label=network.get("ssid") or _("Hidden network"))
            name.set_halign(Gtk.Align.START)
            name.set_hexpand(True)
            name.set_ellipsize(Pango.EllipsizeMode.END)
            row.append(name)
            if network.get("secure"):
                lock = Gtk.Image.new_from_icon_name("channel-secure-symbolic")
                lock.set_pixel_size(11)
                row.append(lock)
            if network.get("ssid") == self.current_ssid:
                state = Gtk.Label(label=_("Connected"))
            else:
                signal = network.get("signal")
                pct = 0 if signal is None else max(0, min(100, round(2 * (signal + 100))))
                state = Gtk.Label(label="%d%%" % pct)
            state.add_css_class("cc-row-state")
            row.append(state)
            button.set_child(row)
            if network.get("ssid") == self.selected_network:
                button.add_css_class("selected")
            if network.get("ssid") == self.current_ssid:
                button.connect("clicked", lambda *_a: self._disconnect_wifi())
            elif network.get("enterprise"):
                button.connect("clicked", lambda *_a: self.open_settings_page("wifi"))
            else:
                button.connect("clicked", lambda _b, n=network: self._select_network(n))
            self.wifi_networks_box.append(button)

    def _select_network(self, network):
        self.selected_network = network.get("ssid")
        self.wifi_password.set_text("")
        self.wifi_password.set_visible(bool(network.get("secure")))
        self.wifi_form.set_visible(bool(self.selected_network))
        self._populate_wifi_detail()
        GLib.idle_add(lambda: self.wifi_password.grab_focus() and False)

    def _clear_wifi_selection(self):
        self.selected_network = None
        self.wifi_password.set_text("")
        self.wifi_form.set_visible(False)
        self._populate_wifi_detail()

    def _connect_wifi(self, *_args):
        ssid = self.selected_network
        if not ssid:
            return
        password = self.wifi_password.get_text() or None
        self.wifi_connect.set_sensitive(False)
        self.error.set_visible(False)
        self.wifi_backend.connect(ssid, password, self._wifi_connect_done)

    def _disconnect_wifi(self):
        self.error.set_visible(False)
        self.wifi_backend.disconnect(lambda _v, _e: self.refresh())

    def _wifi_connect_done(self, value, error):
        self.wifi_connect.set_sensitive(True)
        if error is not None:
            self.error.set_label(_("Wi-Fi connection failed"))
            self.error.set_visible(True)
        else:
            self.error.set_visible(False)
            self.wifi_password.set_text("")
            self.wifi_form.set_visible(False)
        self.refresh_wifi(scan=True)
        return False

    def _wifi_done(self, value, error, generation=None):
        if generation is not None and generation != self._wifi_generation:
            return False
        self._scanning = False
        if hasattr(self, "wifi_scan_label"):
            self.wifi_scan_label.set_visible(False)
        if error is not None or not value:
            self.module_subtitles["wifi"].set_label(_("unavailable"))
            if self.wifi_detail_open:
                self.error.set_label(_("Wi-Fi details unavailable"))
                self.error.set_visible(True)
            return False
        state = value.get("state") or "unknown"
        self.current_ssid = value.get("ssid")
        # Nearby scan results stay inside this detail page; the main module
        # receives only the current connection or state.
        self.module_subtitles["wifi"].set_label(self.current_ssid or state)
        if value.get("scan"):
            self.wifi_networks = value.get("networks") or []
        if self.wifi_detail_open:
            self._populate_wifi_detail()
        return False

    # ---------- Bluetooth detail ----------

    def _populate_bt_detail(self):
        self._queue_input_sync()
        self._clear_box(self.bt_detail)
        if not self.bt_devices:
            lab = Gtk.Label(
                label=_("No Bluetooth devices found") if self.bt_powered else _("Bluetooth is off")
            )
            lab.add_css_class("dim-label")
            lab.set_halign(Gtk.Align.START)
            self.bt_detail.append(lab)
            return
        for device in self.bt_devices[:8]:
            row_button = Gtk.Button()
            row_button.add_css_class("cc-network-row")
            row = Gtk.Box(spacing=7)
            name = Gtk.Label(label=device.get("name") or _("Bluetooth device"))
            name.set_halign(Gtk.Align.START)
            name.set_hexpand(True)
            name.set_ellipsize(Pango.EllipsizeMode.END)
            row.append(name)
            state = (
                _("Connected")
                if device.get("connected")
                else _("Paired")
                if device.get("paired")
                else _("Available")
            )
            state_label = Gtk.Label(label=state)
            state_label.add_css_class("cc-row-state")
            row.append(state_label)
            row_button.set_child(row)
            row_button.connect(
                "clicked",
                lambda _b, d=device: self._bluetooth_device_action(
                    d,
                    "Disconnect"
                    if d.get("connected")
                    else "Connect"
                    if d.get("paired")
                    else "Settings",
                ),
            )
            self.bt_detail.append(row_button)

    def _bluetooth_device_action(self, device, method):
        if method == "Settings":
            self.open_settings_page("bluetooth")
            return
        if not device.get("path"):
            return
        self.error.set_visible(False)
        self.bt_backend.device_call(device["path"], method, self._bluetooth_action_done)

    def _bluetooth_trust(self, device, trusted):
        if not device.get("path"):
            return
        self.bt_backend.device_call(device["path"], "", self._bluetooth_action_done, trusted=trusted)

    def _bluetooth_action_done(self, ok, error):
        if not self.get_visible():
            return False
        if not ok or error is not None:
            self.error.set_label(_("Bluetooth operation failed"))
            self.error.set_visible(True)
        else:
            self.error.set_visible(False)
        self.read_bluetooth()
        return False

    def read_bluetooth(self):
        self._bt_generation += 1
        generation = self._bt_generation
        self.bt_backend.read(lambda value, error: self._bt_done(value, error, generation))

    def _bt_done(self, value, error, generation=None):
        if generation is not None and generation != self._bt_generation:
            return False
        if error is not None or not value or not value.get("adapter"):
            self.module_subtitles["bluetooth"].set_label(_("unavailable"))
            return False
        adapter = value["adapter"]
        self.bt_devices = value.get("devices", [])
        connected = [d["name"] for d in self.bt_devices if d.get("connected")]
        powered = bool(adapter.get("powered"))
        self.bt_powered = powered
        self.module_subtitles["bluetooth"].set_label(
            ", ".join(connected[:1]) if connected else (_("on") if powered else _("off"))
        )
        self._quiet = True
        self.toggles["bluetooth"].set_active(powered)
        if hasattr(self, "bluetooth_switch"):
            self.bluetooth_switch.set_active(powered)
        self._quiet = False
        if self.bt_detail_open:
            self._populate_bt_detail()
        return False

    def _volume_done(self, value, error):
        if value is not None:
            self._quiet = True
            self.volume_scale.set_value(volume.percent(value[0]))
            self._quiet = False
        return False


class CalendarSurface(DesktopSurface):
    def __init__(self, app, monitor, manager):
        super().__init__(app, monitor, manager, "calendar", 316, -1, "end")
        now = GLib.DateTime.new_now_local()
        self.year = now.get_year()
        self.month = now.get_month()
        self.firstweekday = desktopmodel.locale_firstweekday(
            os.environ.get("LC_TIME") or os.environ.get("LANG")
        )
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.add_css_class("popover-content")
        head = Gtk.CenterBox()
        self.title = Gtk.Label()
        self.title.add_css_class("surface-title")
        self.title.set_halign(Gtk.Align.CENTER)
        prev = Gtk.Button(label="‹")
        nxt = Gtk.Button(label="›")
        prev.add_css_class("calendar-nav")
        nxt.add_css_class("calendar-nav")
        prev.connect("clicked", lambda *_a: self.step(-1))
        nxt.connect("clicked", lambda *_a: self.step(1))
        head.set_start_widget(prev)
        head.set_center_widget(self.title)
        head.set_end_widget(nxt)
        outer.append(head)
        self.stack = Gtk.Stack()
        self.stack.set_transition_duration(260)
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        outer.append(self.stack)
        self.grid = None
        self._calendar_page = 0
        footer = Gtk.Box(spacing=8)
        footer.add_css_class("calendar-footer")
        self.events = Gtk.Label(label=_("No calendar service connected"))
        self.events.add_css_class("dim-label")
        self.events.set_halign(Gtk.Align.START)
        self.events.set_hexpand(True)
        self.events.set_ellipsize(Pango.EllipsizeMode.END)
        self.date_label = Gtk.Label()
        self.date_label.add_css_class("dim-label")
        self.date_label.set_halign(Gtk.Align.END)
        footer.append(self.events)
        footer.append(self.date_label)
        outer.append(footer)
        self.set_child(outer)
        self.populate()
        self._midnight_timeout = GLib.timeout_add_seconds(
            desktopmodel.seconds_until_next_local_day(), self._midnight_refresh
        )

    def step(self, delta):
        self.year, self.month = desktopmodel.month_step(self.year, self.month, delta)
        self.populate(delta)

    def populate(self, delta=0):
        first = datetime.date(self.year, self.month, 1)
        self.title.set_label(first.strftime("%B %Y"))
        self.date_label.set_label(datetime.date.today().isoformat())
        grid = Gtk.Grid(column_spacing=2, row_spacing=2)
        grid.set_column_homogeneous(True)
        names = [_("Mon"), _("Tue"), _("Wed"), _("Thu"), _("Fri"), _("Sat"), _("Sun")]
        names = names[self.firstweekday :] + names[: self.firstweekday]
        for col, day in enumerate(names):
            lab = Gtk.Label(label=day)
            lab.add_css_class("calendar-weekday")
            grid.attach(lab, col, 0, 1, 1)
        for row, week in enumerate(
            desktopmodel.calendar_month(self.year, self.month, firstweekday=self.firstweekday),
            start=1,
        ):
            for col, day in enumerate(week):
                lab = Gtk.Label(label=str(day["day"]))
                lab.add_css_class("calendar-day")
                if not day["in_month"]:
                    lab.add_css_class("outside")
                if day["today"]:
                    lab.add_css_class("today")
                lab.set_size_request(40, 40)
                lab.set_halign(Gtk.Align.CENTER)
                lab.set_valign(Gtk.Align.CENTER)
                grid.attach(lab, col, row, 1, 1)
        old = self.grid
        self.grid = grid
        self._calendar_page += 1
        self.stack.add_named(grid, "month-%d" % self._calendar_page)
        if old is None:
            self.stack.set_visible_child(grid)
            return
        self.stack.set_transition_duration(260 if delta and animations_enabled() else 0)
        self.stack.set_transition_type(
            Gtk.StackTransitionType.SLIDE_LEFT if delta > 0 else Gtk.StackTransitionType.SLIDE_RIGHT
        )
        self.stack.set_visible_child(grid)

        def remove_old():
            if old.get_parent() is self.stack:
                self.stack.remove(old)
            return False

        GLib.timeout_add(270, remove_old)

    def _midnight_refresh(self):
        self.populate(0)
        self._midnight_timeout = GLib.timeout_add_seconds(
            desktopmodel.seconds_until_next_local_day(), self._midnight_refresh
        )
        return False


class ContextMenuSurface(DesktopSurface):
    def __init__(self, app, monitor, manager):
        super().__init__(app, monitor, manager, "context-menu", 170, -1, "center")
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.box.add_css_class("popover-content")
        self.box.add_css_class("context-menu-content")
        self.set_child(self.box)
        self.anchor_point = None

    def _natural_height(self):
        try:
            _minimum, natural, _mb, _nb = self.box.measure(
                Gtk.Orientation.VERTICAL, self.default_width
            )
            return max(32, natural)
        except (AttributeError, TypeError):
            return 160

    def configure_position(self, edge):
        if not self.anchor_point:
            super().configure_position(edge)
            return
        for e in (
            LayerShell.Edge.TOP,
            LayerShell.Edge.BOTTOM,
            LayerShell.Edge.LEFT,
            LayerShell.Edge.RIGHT,
        ):
            LayerShell.set_anchor(self, e, False)
            LayerShell.set_margin(self, e, 0)
        geometry = self.monitor.get_geometry()
        if edge == "left":
            LayerShell.set_anchor(self, LayerShell.Edge.LEFT, True)
            LayerShell.set_margin(self, LayerShell.Edge.LEFT, POPOVER_MARGIN)
            LayerShell.set_anchor(self, LayerShell.Edge.TOP, True)
            margin = desktopmodel.centered_margin(
                self.anchor_point.get("y"), self._natural_height(), geometry.height
            )
            LayerShell.set_margin(self, LayerShell.Edge.TOP, margin)
        else:
            LayerShell.set_anchor(self, LayerShell.Edge.BOTTOM, True)
            LayerShell.set_margin(self, LayerShell.Edge.BOTTOM, POPOVER_MARGIN)
            LayerShell.set_anchor(self, LayerShell.Edge.LEFT, True)
            margin = desktopmodel.centered_margin(
                self.anchor_point.get("x"), self.default_width, geometry.width
            )
            LayerShell.set_margin(self, LayerShell.Edge.LEFT, margin)

    def _item_button(self, text):
        button = Gtk.Button()
        button.add_css_class("flat")
        button.add_css_class("context-menu-item")
        label = Gtk.Label(label=text)
        label.set_halign(Gtk.Align.START)
        label.set_hexpand(True)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_max_width_chars(24)
        button.set_child(label)
        button.set_tooltip_text(text)
        return button

    def populate(self, item, app_info=None, anchor=None):
        self.anchor_point = anchor
        child = self.box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.box.remove(child)
            child = nxt
        windows = (
            desktopmodel.windows_for_app(
                self.manager.windows(), item, self.manager.shell.app_index()[0]
            )
            if item
            else []
        )
        actions = desktopmodel.app_actions(
            app_info, item.desktop_id if item else None, bool(windows), bool(item and item.pinned)
        )
        for action in actions:
            b = self._item_button(_(action["label"]))
            b.set_sensitive(bool(action["enabled"]))
            b.connect(
                "clicked",
                lambda _b, a=action, i=item, info=app_info: self.manager.context_action(a, i, info),
            )
            self.box.append(b)
        for desktop_action, label in desktopmodel.desktop_file_actions(app_info):
            b = self._item_button(_(label))
            b.connect(
                "clicked",
                lambda _b, a={"id": "desktop_action", "desktop_action": desktop_action}, i=item, info=app_info: (
                    self.manager.context_action(a, i, info)
                ),
            )
            self.box.append(b)
        if windows:
            sep = Gtk.Separator()
            self.box.append(sep)
            for w in windows[:6]:
                b = self._item_button(w.get("title") or w.get("app_id") or _("Window"))
                b.connect("clicked", lambda _b, w=w: self.manager.activate_window(w.get("id")))
                self.box.append(b)


    def populate_visibility(self, current):
        child = self.box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.box.remove(child)
            child = nxt
        for mode, label in (
            ("auto", _("Smart Auto-Hide")),
            ("always", _("Always Show")),
            ("hidden", _("Always Hide")),
        ):
            b = self._item_button(("✓ " if mode == current else "  ") + label)
            b.connect("clicked", lambda _b, m=mode: self.manager.set_dock_visibility(m))
            self.box.append(b)


class OverflowSurface(DesktopSurface):
    def __init__(self, app, monitor, manager):
        super().__init__(app, monitor, manager, "overflow", 220, -1, "end")
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        outer.add_css_class("popover-content")
        outer.add_css_class("overflow-content")
        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scrolled.set_max_content_height(320)
        self.scrolled.set_propagate_natural_height(True)
        self.flow = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.scrolled.set_child(self.flow)
        outer.append(self.scrolled)
        self.set_child(outer)

    def populate(self, entries):
        child = self.flow.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.flow.remove(child)
            child = nxt
        title = Gtk.Label(label=_("More apps"))
        title.add_css_class("surface-title")
        title.set_halign(Gtk.Align.START)
        self.flow.append(title)
        _index, infos = self.manager.shell.app_index()
        for item in entries:
            info = infos.get(item.desktop_id)
            b = Gtk.Button()
            b.add_css_class("flat")
            row = Gtk.Box(spacing=8)
            im = Gtk.Image()
            if info is not None and info.get_icon() is not None:
                im.set_from_gicon(info.get_icon())
            else:
                im.set_from_icon_name("application-x-executable-symbolic")
            im.set_pixel_size(24)
            row.append(im)
            name = Gtk.Label(label=apps.info_label(info, item.app_id or ""))
            name.set_halign(Gtk.Align.START)
            name.set_hexpand(True)
            name.set_ellipsize(Pango.EllipsizeMode.END)
            name.set_max_width_chars(18)
            row.append(name)
            b.set_child(row)
            b.connect("clicked", lambda _b, i=item, inf=info: self.manager.activate_item(i, inf))
            self.flow.append(b)


class WindowPreviewSurface(DesktopSurface):
    """Preview cards for every window of an app.

    duo-wc currently exposes output-level capture only. Until a window-scoped
    capture path exists, these cards are an explicit icon/title fallback: they
    never crop a whole-output screenshot and never pretend to be thumbnails.
    """

    def __init__(self, app, monitor, manager):
        super().__init__(app, monitor, manager, "window-preview", 360, -1, "center")
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.add_css_class("popover-content")
        self.title = Gtk.Label()
        self.title.add_css_class("surface-title")
        self.title.set_halign(Gtk.Align.START)
        self.note = Gtk.Label(label=_("Live capture unavailable"))
        self.note.add_css_class("dim-label")
        self.note.set_halign(Gtk.Align.START)
        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        self.cards = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.scrolled.set_child(self.cards)
        outer.append(self.title)
        outer.append(self.note)
        outer.append(self.scrolled)
        self.set_child(outer)
        self._windows = []

    def _clear_cards(self):
        child = self.cards.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.cards.remove(child)
            child = nxt

    def populate(self, item, windows):
        self._windows = list(windows or [])
        self._clear_cards()
        self.title.set_label(item.app_id or _("Window"))
        if len(self._windows) == 1:
            self.title.set_label(
                self._windows[0].get("title") or self._windows[0].get("app_id") or _("Window")
            )
        _index, infos = self.manager.shell.app_index()
        info = infos.get(getattr(item, "desktop_id", None))
        for window in self._windows:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            card.add_css_class("preview-card")
            activate = Gtk.Button()
            activate.add_css_class("preview-activate")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            image = Gtk.Image()
            if info is not None and info.get_icon() is not None:
                image.set_from_gicon(info.get_icon())
            else:
                image.set_from_icon_name("application-x-executable-symbolic")
            image.set_pixel_size(48)
            caption = Gtk.Label(label=window.get("title") or window.get("app_id") or _("Window"))
            caption.set_max_width_chars(18)
            caption.set_ellipsize(Pango.EllipsizeMode.END)
            box.append(image)
            box.append(caption)
            activate.set_child(box)
            activate.set_tooltip_text(_("Activate window"))
            activate.connect(
                "clicked", lambda _b, w=window: self.manager.activate_window(w.get("id"))
            )
            card.append(activate)

            meta = Gtk.Box(spacing=5)
            output = Gtk.Label(label=window.get("output") or self.manager.output())
            output.add_css_class("preview-output-badge")
            output.set_halign(Gtk.Align.START)
            output.set_hexpand(True)
            close = Gtk.Button(label="×")
            close.add_css_class("preview-close")
            close.set_tooltip_text(_("Close window"))
            close.connect("clicked", lambda _b, w=window: self.manager.close_window(w.get("id")))
            meta.append(output)
            meta.append(close)
            card.append(meta)
            self.cards.append(card)
        if not self._windows:
            self.note.set_label(_("No window to preview"))
            self.note.set_visible(True)
        else:
            self.note.set_label(_("Live capture unavailable · icon/title fallback"))
            self.note.set_visible(True)


class DesktopSurfaceManager:
    """Per-output owner of all desktop popovers and their exclusivity."""

    def __init__(self, app, shell, monitor):
        self.app = app
        self.shell = shell
        self.monitor = monitor
        self.controller = desktopmodel.SurfaceController()
        self.backdrop = Backdrop(app, monitor, self.outside_click)
        self.launcher = LauncherSurface(app, monitor, self)
        self.control_center = ControlCenterSurface(app, monitor, self)
        self.calendar = CalendarSurface(app, monitor, self)
        self.context_menu = ContextMenuSurface(app, monitor, self)
        self.overflow = OverflowSurface(app, monitor, self)
        self.preview = WindowPreviewSurface(app, monitor, self)
        self._preview_timer = None

    def edge(self):
        dock = self.shell.taskbars.get(self.output())
        return getattr(dock, "edge", "bottom")

    def output(self):
        return self.monitor.get_connector()

    def destroy(self):
        for w in (
            self.backdrop,
            self.launcher,
            self.control_center,
            self.calendar,
            self.context_menu,
            self.overflow,
            self.preview,
        ):
            w.destroy()
        self.controller.close_all()

    def surfaces(self):
        return {
            "launcher": self.launcher,
            "control_center": self.control_center,
            "calendar": self.calendar,
            "context_menu": self.context_menu,
            "overflow": self.overflow,
            "window_preview": self.preview,
        }

    def sync(self):
        state = self.controller.state()
        primary = state["open"]
        nested = state["stack"]
        preview = state["preview"]
        any_open = primary is not None or bool(nested) or preview is not None
        self.backdrop.set_visible(any_open)
        for name, surface in self.surfaces().items():
            visible = name == primary or name in nested or name == preview
            if visible and not surface.get_visible():
                surface.present_surface()
            elif not visible and surface.get_visible():
                surface.set_visible(False)
        dock = self.shell.taskbars.get(self.output())
        if dock is not None:
            dock.popover_open = any_open
            dock.update_visibility()
        if not any_open:
            # Popover rows and signal closures form ordinary Python reference
            # cycles. Collect at the closed boundary instead of letting many
            # open/close cycles depend on the GC's allocation heuristics.
            gc.collect()

    def open(self, kind):
        if kind in ("launcher", "control_center", "calendar"):
            self.controller.open_surface(kind)
            self.sync()

    def toggle(self, kind):
        if kind == "launcher":
            self.controller.toggle("launcher")
        elif kind == "control_center":
            self.controller.toggle("control_center")
        elif kind == "calendar":
            self.controller.toggle("calendar")
        self.sync()

    def open_context(self, item, info, anchor=None):
        self.shell.close_other_desktop_surfaces(self.output())
        self.context_menu.populate(item, info, anchor)
        self.controller.open_surface("context_menu")
        self.sync()

    def open_app_context(self, app):
        item = dockmodel.Item(app.app_id, app.app_id.removesuffix(".desktop"), False, False)
        self.open_context(item, app.info)

    def open_overflow(self, entries):
        self.shell.close_other_desktop_surfaces(self.output())
        self.overflow.populate(entries)
        self.controller.open_surface("overflow")
        self.sync()

    def open_preview_later(self, item, windows):
        self.shell.close_other_desktop_surfaces(self.output())
        fast = self._preview_timer is not None or self.controller.preview == "window_preview"
        self.cancel_preview()
        self.preview.populate(item, windows)
        self._preview_timer = GLib.timeout_add(60 if fast else 300, self._preview_now)

    def _preview_now(self):
        self._preview_timer = None
        self.controller.open_surface("window_preview")
        self.sync()
        return False

    def cancel_preview(self):
        if self._preview_timer is not None:
            GLib.source_remove(self._preview_timer)
            self._preview_timer = None
        if self.controller.preview == "window_preview":
            self.controller.preview = None
            self.sync()

    def escape(self):
        self.controller.escape()
        self.sync()

    def outside_click(self, escape=False):
        if escape:
            self.escape()
        else:
            self.controller.outside_click()
            self.sync()

    def windows(self):
        st = self.shell.wc_state or {}
        return dockmodel.windows_on(st.get("windows"), self.output(), st)

    def launch_app(self, app):
        self.controller.close_all()
        self.sync()
        self.shell.desk_launch(self.output(), app.info, self.launcher.get_display())

    def activate_item(self, item, info):
        self.controller.close_all()
        self.sync()
        dock = self.shell.taskbars.get(self.output())
        if dock is not None:
            dock.tap(item, info)

    def activate_window(self, window_id):
        self.controller.close_all()
        self.sync()
        self._wc("activate_window", window=window_id)

    def close_window(self, window_id):
        self.controller.close_all()
        self.sync()
        self._wc("close_window", window=window_id)

    def _launch_action(self, info, action=None):
        display = self.launcher.get_display()
        try:
            context = display.get_app_launch_context()
            if action:
                info.launch_action(action, context)
            else:
                info.launch([], context)
        except (AttributeError, GLib.Error, TypeError) as e:
            log("desktop surface: launch action:", e)

    def context_action(self, action, item, info):
        if isinstance(action, str):
            action = {"id": action}
        action_id = action.get("id")
        if action_id == "open":
            windows = desktopmodel.windows_for_app(self.windows(), item, self.shell.app_index()[0])
            if windows:
                self.activate_window(windows[0].get("id"))
            elif info is not None:
                self.controller.close_all()
                self.sync()
                self._launch_action(info)
        elif action_id == "new_window" and info is not None:
            self.controller.close_all()
            self.sync()
            self._launch_action(info, action.get("desktop_action"))
        elif action_id == "desktop_action" and info is not None:
            self.controller.close_all()
            self.sync()
            self._launch_action(info, action.get("desktop_action"))
        elif action_id in ("pin", "unpin") and item is not None and item.desktop_id:
            self.shell.toggle_pin(item.desktop_id)
            self.controller.close_all()
            self.sync()
        elif action_id == "windows":
            self.preview.populate(
                item, desktopmodel.windows_for_app(self.windows(), item, self.shell.app_index()[0])
            )
            self.controller.open_surface("window_preview")
            self.sync()
        elif action_id == "close_all":
            for w in desktopmodel.windows_for_app(self.windows(), item, self.shell.app_index()[0]):
                self._wc("close_window", window=w.get("id"))
            self.controller.close_all()
            self.sync()

    def open_dock_visibility(self, current):
        self.context_menu.populate_visibility(current)
        self.controller.open_surface("context_menu")
        self.sync()

    def set_dock_visibility(self, mode):
        dock = self.shell.taskbars.get(self.output())
        if dock is not None:
            dock.set_visibility_mode(mode)
        self.controller.close_all()
        self.sync()

    def launch_settings(self):
        self.controller.close_all()
        self.sync()
        self.shell.desk_settings(self.output(), None, self.launcher.get_display())

    def toggle_dock_edge(self):
        dock = self.shell.taskbars.get(self.output())
        if dock is not None:
            dock.set_edge(desktopmodel.next_edge(dock.edge))
        self.controller.close_all()
        self.sync()

    def cycle_dock_target(self):
        self.shell.cycle_dock_target()
        self.control_center._update_target_button()

    def leave_laptop(self):
        self.controller.close_all()
        self.sync()
        self.shell.leave_laptop()

    def _wc(self, name, **args):
        try:
            wc.request(name, **args)
        except (OSError, RuntimeError, ValueError) as e:
            log("desktop surface:", name, e)
