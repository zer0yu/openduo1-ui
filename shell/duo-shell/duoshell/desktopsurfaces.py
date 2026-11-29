"""Laptop-mode desktop surfaces.

These GTK surfaces replace the legacy mobile desk menu/quick menu routes for
Desktop Mode only. They are layer-shell popovers owned by one per-output
DesktopSurfaceManager: one primary surface at a time, explicit nested
surfaces, a backdrop for outside clicks and two-stage Escape behaviour.
"""

import datetime
import os
import threading
import time

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango
from gi.repository import Gtk4LayerShell as LayerShell

from . import apps, desktopbackends, desktopmodel, dockmodel, status, system, volume, wc
from .i18n import _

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
    all socket I/O is performed in worker threads."""

    def current(self, done):
        def work():
            iface = status.find_wifi_iface()
            if not iface:
                return {"state": "absent", "networks": []}
            ctrl = status.WpaCtrl(iface, timeout=1.2)
            scan = ctrl.command("SCAN")
            if scan is not None and scan.startswith("OK"):
                time.sleep(0.7)  # this is the worker thread, never GTK
            results = ctrl.command("SCAN_RESULTS")
            networks = desktopbackends.parse_scan_results(results or "")
            current = status.read_wifi(iface)
            return {
                "state": current.get("state"),
                "ssid": current.get("ssid"),
                "networks": networks,
            }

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
                    raise RuntimeError("wpa_supplicant refused the network")
            return True

        async_work(work, done)


class BluetoothBackend:
    """Small asynchronous BlueZ object reader for the details section."""

    def read(self, done):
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
    def read(self, done):
        try:
            proc = Gio.Subprocess.new(
                ["wpctl", "get-volume", volume.SINK],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE,
            )
        except GLib.Error as e:
            done(None, e)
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
        settings = Gtk.Button(label=_("Settings"))
        settings.add_css_class("launcher-footer-button")
        settings.connect("clicked", lambda *_a: self.manager.launch_settings())
        self.settings_button = settings
        leave = Gtk.Button(label=_("Exit Laptop Mode"))
        leave.add_css_class("destructive-action")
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
        child = self.flow.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.flow.remove(child)
            child = nxt
        self.app_buttons = []
        query = self.search.get_text()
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
            image.set_pixel_size(32)
            label = Gtk.Label(label=app.short)
            label.add_css_class("app-name")
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_max_width_chars(10)
            box.append(image)
            box.append(label)
            button.set_child(box)
            button.connect("clicked", lambda _b, a=app: self.manager.launch_app(a))
            gesture = Gtk.GestureClick()
            gesture.set_button(3)
            gesture.connect("pressed", lambda _g, _n, x, y, a=app: self.manager.open_app_context(a))
            button.add_controller(gesture)
            self.flow.append(button)
            flow_child = button.get_parent()
            self.app_buttons.append((flow_child, button, app))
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
    def __init__(self, app, monitor, manager):
        super().__init__(app, monitor, manager, "control-center", 340, -1, "end")
        self.wifi_backend = WifiBackend()
        self.bt_backend = BluetoothBackend()
        self.volume_backend = VolumeBackend()
        self.wifi_networks = []
        self.bt_devices = []
        self.wifi_detail_open = False
        self.bt_detail_open = False
        self.selected_network = None
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        outer.add_css_class("popover-content")
        title = Gtk.Label(label=_("Control Center"))
        title.add_css_class("surface-title")
        title.set_halign(Gtk.Align.START)
        outer.append(title)
        self.error = Gtk.Label()
        self.error.add_css_class("error")
        self.error.set_halign(Gtk.Align.START)
        self.error.set_visible(False)
        outer.append(self.error)
        grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        grid.set_column_homogeneous(True)
        self.toggles = {}
        for i, (key, label, icon) in enumerate(
            [
                ("wifi", _("Wi-Fi"), "network-wireless-symbolic"),
                ("bluetooth", _("Bluetooth"), "bluetooth-active-symbolic"),
                ("airplane", _("Airplane"), "airplane-mode-symbolic"),
                ("rotation", _("Rotation"), "object-rotate-left-symbolic"),
            ]
        ):
            b = Gtk.ToggleButton()
            im = Gtk.Image.new_from_icon_name(icon)
            im.set_pixel_size(20)
            if key in ("wifi", "bluetooth"):
                module = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
                module.add_css_class("cc-module")
                b.add_css_class("cc-module-toggle")
                b.set_child(im)
                b.connect("toggled", self._toggle, key)
                detail = Gtk.Button(label=label)
                detail.add_css_class("cc-module-detail")
                detail.set_hexpand(True)
                detail.connect(
                    "clicked",
                    lambda *_a, k=key: self.toggle_wifi_detail()
                    if k == "wifi"
                    else self.toggle_bt_detail(),
                )
                module.append(b)
                module.append(detail)
                grid.attach(module, i % 2, i // 2, 1, 1)
            else:
                b.add_css_class("cc-toggle")
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
                im.set_pixel_size(24)
                box.append(im)
                box.append(Gtk.Label(label=label))
                b.set_child(box)
                b.connect("toggled", self._toggle, key)
                grid.attach(b, i % 2, i // 2, 1, 1)
            self.toggles[key] = b
        outer.append(grid)
        outer.append(Gtk.Separator())
        self.brightness_scale = self._slider_row(outer, _("Brightness"), self._brightness_changed)
        self.volume_scale = self._slider_row(outer, _("Volume"), self._volume_changed)
        outer.append(Gtk.Separator())
        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        wifi_row = Gtk.Box(spacing=8)
        self.wifi_label = Gtk.Label(label=_("Wi-Fi: loading…"))
        self.wifi_label.set_halign(Gtk.Align.START)
        self.wifi_label.set_hexpand(True)
        self.wifi_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.wifi_label.set_max_width_chars(22)
        wifi_row.append(self.wifi_label)
        details.append(wifi_row)
        self.wifi_detail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.wifi_detail.add_css_class("detail-panel")
        self.wifi_networks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.wifi_detail.append(self.wifi_networks_box)
        self.wifi_password = Gtk.Entry()
        self.wifi_password.set_visibility(False)
        self.wifi_password.set_placeholder_text(_("Wi-Fi password"))
        self.wifi_password.set_visible(False)
        self.wifi_detail.append(self.wifi_password)
        connect_row = Gtk.Box(spacing=8)
        self.wifi_connect = Gtk.Button(label=_("Connect"))
        self.wifi_connect.set_visible(False)
        self.wifi_connect.connect("clicked", self._connect_wifi)
        connect_row.append(self.wifi_connect)
        self.wifi_detail.append(connect_row)
        self.wifi_detail.set_visible(True)
        self.wifi_detail_revealer = Gtk.Revealer()
        self.wifi_detail_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.wifi_detail_revealer.set_transition_duration(320)
        self.wifi_detail_revealer.set_child(self.wifi_detail)
        self.wifi_detail_revealer.set_reveal_child(False)
        details.append(self.wifi_detail_revealer)
        bt_row = Gtk.Box(spacing=8)
        self.bt_label = Gtk.Label(label=_("Bluetooth: loading…"))
        self.bt_label.set_halign(Gtk.Align.START)
        self.bt_label.set_hexpand(True)
        self.bt_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.bt_label.set_max_width_chars(22)
        bt_row.append(self.bt_label)
        details.append(bt_row)
        self.bt_detail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.bt_detail.add_css_class("detail-panel")
        self.bt_detail.set_visible(True)
        self.bt_detail_revealer = Gtk.Revealer()
        self.bt_detail_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.bt_detail_revealer.set_transition_duration(320)
        self.bt_detail_revealer.set_child(self.bt_detail)
        self.bt_detail_revealer.set_reveal_child(False)
        details.append(self.bt_detail_revealer)
        self.battery_label = Gtk.Label()
        self.battery_label.set_halign(Gtk.Align.START)
        details.append(self.battery_label)
        outer.append(details)
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("cc-footer")
        settings = Gtk.Button(label=_("Settings"))
        settings.add_css_class("cc-footer-button")
        settings.set_hexpand(True)
        settings.connect("clicked", lambda *_a: self.manager.launch_settings())
        leave = Gtk.Button(label=_("Exit Laptop Mode"))
        leave.add_css_class("destructive-action")
        leave.add_css_class("cc-footer-button")
        leave.set_hexpand(True)
        leave.connect("clicked", lambda *_a: self.manager.leave_laptop())
        footer.append(settings)
        footer.append(leave)
        outer.append(footer)
        self.set_child(outer)
        self._quiet = False

    def _slider_row(self, outer, label, callback):
        row = Gtk.Box(spacing=8)
        row.append(Gtk.Label(label=label))
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        scale.set_hexpand(True)
        scale.set_draw_value(False)
        scale.connect("value-changed", callback)
        row.append(scale)
        outer.append(row)
        return scale

    def _key(self, _c, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape and (self.wifi_detail_open or self.bt_detail_open):
            self.wifi_detail_open = self.bt_detail_open = False
            self.wifi_detail_revealer.set_reveal_child(False)
            self.bt_detail_revealer.set_reveal_child(False)
            return True
        return super()._key(_c, keyval, _code, _state)

    def present_surface(self):
        self.refresh()
        super().present_surface()

    def refresh(self):
        st = self.manager.shell.state or {}
        wifi = st.get("wifi") or {}
        self._quiet = True
        self.toggles["wifi"].set_active(not bool(system.rfkill_blocked("wlan")))
        self.toggles["bluetooth"].set_active(bool(st.get("bluetooth")))
        self.toggles["airplane"].set_active(system.read_airplane())
        rot = system.read_auto_rotate()
        self.toggles["rotation"].set_active(rot == "on")
        percent = system.backlight_percent()
        if percent is not None and hasattr(self, "brightness_scale"):
            self.brightness_scale.set_value(percent)
        self._quiet = False
        ssid = wifi.get("ssid")
        battery = st.get("battery") or (None, None)
        battery_percent = battery[0] if isinstance(battery, (list, tuple)) else None
        self.battery_label.set_label(
            _("Battery: unknown")
            if battery_percent is None
            else _("Battery: %(percent)d%%") % {"percent": battery_percent}
        )
        self.wifi_label.set_label(_("Wi-Fi: %s") % (ssid or wifi.get("state") or _("unknown")))
        self.bt_label.set_label(_("Bluetooth: %s") % (_("on") if st.get("bluetooth") else _("off")))
        self.wifi_backend.current(self._wifi_done)
        self.bt_backend.read(self._bt_done)
        self.volume_backend.read(self._volume_done)

    # The brightness scale is created after volume in `_slider_row`; keep a named alias.
    def _brightness_changed(self, scale):
        if not self._quiet:
            system.helper("brightness", int(scale.get_value()))

    def _volume_changed(self, scale):
        if not self._quiet:
            self.volume_backend.set_level(scale.get_value() / 100.0)

    def _update_target_button(self):
        labels = {"auto": _("Auto"), "dsi2": "DSI-2", "dsi1": "DSI-1", "dp1": "DP-1"}
        target = desktopmodel.normalize_target(getattr(self.manager.shell, "dock_target", "auto"))
        if hasattr(self, "target_button"):
            self.target_button.set_label(_("Target: %s") % labels[target])

    def toggle_wifi_detail(self):
        self.wifi_detail_open = not self.wifi_detail_open
        self.bt_detail_open = False
        self.bt_detail_revealer.set_reveal_child(False)
        self.wifi_detail_revealer.set_reveal_child(self.wifi_detail_open)
        if self.wifi_detail_open:
            self._populate_wifi_detail()
            self.wifi_backend.current(self._wifi_done)

    def toggle_bt_detail(self):
        self.bt_detail_open = not self.bt_detail_open
        self.wifi_detail_open = False
        self.wifi_detail_revealer.set_reveal_child(False)
        self.bt_detail_revealer.set_reveal_child(self.bt_detail_open)
        if self.bt_detail_open:
            self._populate_bt_detail()
            self.bt_backend.read(self._bt_done)

    def _clear_box(self, box):
        child = box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            box.remove(child)
            child = nxt

    def _populate_wifi_detail(self):
        self._clear_box(self.wifi_networks_box)
        if not self.wifi_networks:
            lab = Gtk.Label(label=_("No Wi-Fi networks found"))
            lab.add_css_class("dim-label")
            lab.set_halign(Gtk.Align.START)
            self.wifi_networks_box.append(lab)
            return
        for network in self.wifi_networks[:8]:
            row = Gtk.Box(spacing=8)
            name = network.get("ssid") or _("Hidden network")
            button = Gtk.Button()
            button.add_css_class("flat")
            label = Gtk.Label(label=name)
            label.set_halign(Gtk.Align.START)
            label.set_hexpand(True)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_max_width_chars(16)
            button.set_child(label)
            if network.get("ssid") == self.selected_network:
                button.add_css_class("selected")
            button.connect("clicked", lambda _b, n=network: self._select_network(n))
            row.append(button)
            signal = network.get("signal")
            meta = []
            if signal is not None:
                meta.append(_("%d dBm") % signal)
            meta.append(_("secured") if network.get("secure") else _("open"))
            row.append(Gtk.Label(label=" · ".join(meta)))
            self.wifi_networks_box.append(row)

    def _select_network(self, network):
        self.selected_network = network.get("ssid")
        secure = bool(network.get("secure"))
        self.wifi_password.set_visible(secure)
        self.wifi_connect.set_visible(bool(self.selected_network))
        self._populate_wifi_detail()

    def _connect_wifi(self, *_args):
        ssid = self.selected_network
        if not ssid:
            return
        password = self.wifi_password.get_text() or None
        self.wifi_connect.set_sensitive(False)
        self.error.set_visible(False)
        self.wifi_backend.connect(ssid, password, self._wifi_connect_done)

    def _wifi_connect_done(self, value, error):
        self.wifi_connect.set_sensitive(True)
        if error is not None:
            self.error.set_label(_("Wi-Fi connection failed"))
            self.error.set_visible(True)
        else:
            self.error.set_visible(False)
            self.wifi_password.set_text("")
        self.refresh()
        return False

    def _populate_bt_detail(self):
        self._clear_box(self.bt_detail)
        if not self.bt_devices:
            lab = Gtk.Label(label=_("No Bluetooth devices found"))
            lab.add_css_class("dim-label")
            lab.set_halign(Gtk.Align.START)
            self.bt_detail.append(lab)
            return
        for device in self.bt_devices[:8]:
            row = Gtk.Box(spacing=6)
            name = Gtk.Label(label=device.get("name") or _("Bluetooth device"))
            name.set_halign(Gtk.Align.START)
            name.set_hexpand(True)
            name.set_ellipsize(Pango.EllipsizeMode.END)
            name.set_max_width_chars(12)
            row.append(name)
            state = (
                _("connected")
                if device.get("connected")
                else _("paired")
                if device.get("paired")
                else _("available")
            )
            row.append(Gtk.Label(label=state))
            action = Gtk.Button(label=_("Disconnect") if device.get("connected") else _("Connect"))
            action.add_css_class("flat")
            action.connect(
                "clicked",
                lambda _b, d=device: self._bluetooth_device_action(
                    d, "Disconnect" if d.get("connected") else "Connect"
                ),
            )
            row.append(action)
            trust = Gtk.ToggleButton(label=_("Trust"))
            trust.add_css_class("flat")
            trust.set_active(bool(device.get("trusted")))
            trust.connect("toggled", lambda b, d=device: self._bluetooth_trust(d, b.get_active()))
            row.append(trust)
            self.bt_detail.append(row)

    def _bluetooth_device_action(self, device, method):
        if not device.get("path"):
            return
        self.error.set_visible(False)
        self.bt_backend.device_call(device["path"], method, self._bluetooth_action_done)

    def _bluetooth_trust(self, device, trusted):
        if not device.get("path"):
            return
        self.bt_backend.device_call(
            device["path"], "", self._bluetooth_action_done, trusted=trusted
        )

    def _bluetooth_action_done(self, ok, error):
        if not ok or error is not None:
            self.error.set_label(_("Bluetooth operation failed"))
            self.error.set_visible(True)
        else:
            self.error.set_visible(False)
        self.bt_backend.read(self._bt_done)
        return False

    def _toggle(self, button, key):
        if self._quiet:
            return
        on = button.get_active()
        if key == "wifi":
            system.helper("wifi", "on" if on else "off", done=lambda _ok: self.refresh())
        elif key == "bluetooth":
            if self.manager.shell.bluetooth is not None:
                self.manager.shell.bluetooth.set_powered(on)
            if system.rfkill_blocked("bluetooth") and on:
                system.helper("bluetooth", "on")
        elif key == "airplane":
            system.helper("airplane", "on" if on else "off", done=lambda _ok: self.refresh())
        elif key == "rotation":
            system.helper("auto-rotate", "on" if on else "off", done=lambda _ok: self.refresh())

    def _wifi_done(self, value, error):
        if error is not None or not value:
            self.wifi_label.set_label(_("Wi-Fi: unavailable"))
            self.error.set_label(_("Wi-Fi details unavailable"))
            self.error.set_visible(True)
            return False
        state = value.get("state") or "unknown"
        ssid = value.get("ssid")
        self.wifi_label.set_label(_("Wi-Fi: %s") % (ssid or state))
        networks = value.get("networks") or []
        self.wifi_networks = networks
        if self.wifi_detail_open:
            self._populate_wifi_detail()
        if networks:
            names = []
            for network in networks:
                name = network["ssid"] or _("hidden")
                if name != ssid and name not in names:
                    names.append(name)
            if names:
                self.wifi_label.set_label(
                    _("Wi-Fi: %s — %s") % (ssid or state, ", ".join(names[:3]))
                )
        return False

    def _bt_done(self, value, error):
        if error is not None or not value or not value.get("adapter"):
            self.bt_label.set_label(_("Bluetooth: unavailable"))
            return False
        adapter = value["adapter"]
        self.bt_devices = value.get("devices", [])
        if self.bt_detail_open:
            self._populate_bt_detail()
        connected = [d["name"] for d in self.bt_devices if d.get("connected")]
        text = _("Bluetooth: on") if adapter.get("powered") else _("Bluetooth: off")
        if connected:
            text += " — " + ", ".join(connected[:3])
        self.bt_label.set_label(text)
        return False

    def _volume_done(self, value, error):
        if value is not None:
            self._quiet = True
            self.volume_scale.set_value(volume.percent(value[0]))
            self._quiet = False
        return False


class CalendarSurface(DesktopSurface):
    def __init__(self, app, monitor, manager):
        super().__init__(app, monitor, manager, "calendar", 336, -1, "end")
        now = GLib.DateTime.new_now_local()
        self.year = now.get_year()
        self.month = now.get_month()
        self.firstweekday = desktopmodel.locale_firstweekday(
            os.environ.get("LC_TIME") or os.environ.get("LANG")
        )
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.add_css_class("popover-content")
        head = Gtk.Box(spacing=8)
        self.title = Gtk.Label()
        self.title.add_css_class("surface-title")
        self.title.set_hexpand(True)
        self.title.set_halign(Gtk.Align.START)
        prev = Gtk.Button(label="‹")
        nxt = Gtk.Button(label="›")
        prev.connect("clicked", lambda *_a: self.step(-1))
        nxt.connect("clicked", lambda *_a: self.step(1))
        head.append(self.title)
        head.append(prev)
        head.append(nxt)
        outer.append(head)
        self.stack = Gtk.Stack()
        self.stack.set_transition_duration(260)
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        outer.append(self.stack)
        self.grid = None
        self._calendar_page = 0
        self.events = Gtk.Label(label=_("No calendar service connected"))
        self.events.add_css_class("dim-label")
        self.events.set_halign(Gtk.Align.START)
        outer.append(self.events)
        self.set_child(outer)
        self.populate()

    def step(self, delta):
        self.year, self.month = desktopmodel.month_step(self.year, self.month, delta)
        self.populate(delta)

    def populate(self, delta=0):
        first = datetime.date(self.year, self.month, 1)
        self.title.set_label(first.strftime("%B %Y"))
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
        self.stack.set_transition_type(
            Gtk.StackTransitionType.SLIDE_LEFT if delta > 0 else Gtk.StackTransitionType.SLIDE_RIGHT
        )
        self.stack.set_visible_child(grid)

        def remove_old():
            if old.get_parent() is self.stack:
                self.stack.remove(old)
            return False

        GLib.timeout_add(270, remove_old)


class ContextMenuSurface(DesktopSurface):
    def __init__(self, app, monitor, manager):
        super().__init__(app, monitor, manager, "context-menu", 170, -1, "center")
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.box.add_css_class("popover-content")
        self.box.add_css_class("context-menu-content")
        self.set_child(self.box)

    def populate(self, item, app_info=None):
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
            b = Gtk.Button(label=_(action["label"]))
            b.add_css_class("flat")
            b.add_css_class("context-menu-item")
            b.set_sensitive(bool(action["enabled"]))
            b.connect(
                "clicked",
                lambda _b, a=action, i=item, info=app_info: self.manager.context_action(a, i, info),
            )
            self.box.append(b)
        for desktop_action, label in desktopmodel.desktop_file_actions(app_info):
            b = Gtk.Button(label=_(label))
            b.add_css_class("flat")
            b.add_css_class("context-menu-item")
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
                b = Gtk.Button(label=w.get("title") or w.get("app_id") or _("Window"))
                b.add_css_class("flat")
                b.add_css_class("context-menu-item")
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
            b = Gtk.Button(label=(("✓ " if mode == current else "  ") + label))
            b.add_css_class("flat")
            b.add_css_class("context-menu-item")
            b.connect("clicked", lambda _b, m=mode: self.manager.set_dock_visibility(m))
            self.box.append(b)


class OverflowSurface(DesktopSurface):
    def __init__(self, app, monitor, manager):
        super().__init__(app, monitor, manager, "overflow", 320, -1, "center")
        self.flow = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.flow.add_css_class("popover-content")
        self.flow.add_css_class("overflow-content")
        self.set_child(self.flow)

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
            row.append(Gtk.Label(label=apps.info_label(info, item.app_id or "")))
            b.set_child(row)
            b.connect("clicked", lambda _b, i=item, inf=info: self.manager.activate_item(i, inf))
            self.flow.append(b)


class WindowPreviewSurface(DesktopSurface):
    """One-shot compositor-backed preview cards for every window of an app.

    There is exactly one screenshot IPC request when the preview opens, then
    local crops. There is deliberately no repeated capture loop.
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
        self._cards = []

    def _clear_cards(self):
        child = self.cards.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.cards.remove(child)
            child = nxt
        self._cards = []

    def populate(self, item, windows):
        self._windows = list(windows or [])
        self._clear_cards()
        self.title.set_label(item.app_id or _("Window"))
        if len(self._windows) == 1:
            self.title.set_label(
                self._windows[0].get("title") or self._windows[0].get("app_id") or _("Window")
            )
        for window in self._windows:
            button = Gtk.Button()
            button.add_css_class("preview-card")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            image = Gtk.Image.new_from_icon_name("window-pop-up-symbolic")
            image.set_pixel_size(64)
            caption = Gtk.Label(label=window.get("title") or window.get("app_id") or _("Window"))
            caption.set_max_width_chars(22)
            caption.set_ellipsize(Pango.EllipsizeMode.END)
            box.append(image)
            box.append(caption)
            button.set_child(box)
            button.connect(
                "clicked", lambda _b, w=window: self.manager.activate_window(w.get("id"))
            )
            self.cards.append(button)
            self._cards.append((window, image))
        if not self._windows:
            self.note.set_label(_("No window to preview"))
            self.note.set_visible(True)
            return
        self.note.set_label(_("Capturing window…"))
        self.note.set_visible(True)

    def present_surface(self):
        super().present_surface()
        self.capture()

    def capture(self):
        """One output capture per preview opening, never a shell screenshot loop."""
        if not self._windows:
            return
        output = self.manager.output()
        path = "/tmp/duo-shell-preview-%d.png" % os.getpid()

        def work():
            wc.request("screenshot", output=output, path=path, timeout=4.0)
            return path

        async_work(work, self._capture_done)

    def _capture_done(self, path, error):
        if error is not None or not path:
            self.note.set_label(_("Live capture unavailable"))
            return False
        captured = 0
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
            geo = self.monitor.get_geometry()
            ratio = pixbuf.get_width() / max(1, geo.width)
            for window, image in self._cards:
                x = max(0, int(float(window.get("x") or 0) * ratio))
                y = max(0, int(float(window.get("y") or 0) * ratio))
                w = max(1, int(float(window.get("w") or geo.width) * ratio))
                h = max(1, int(float(window.get("h") or geo.height) * ratio))
                w = min(w, pixbuf.get_width() - x)
                h = min(h, pixbuf.get_height() - y)
                if w <= 8 or h <= 8:
                    continue
                cropped = pixbuf.new_subpixbuf(x, y, w, h)
                image.set_from_paintable(Gdk.Texture.new_for_pixbuf(cropped))
                image.set_size_request(180, max(100, int(180 * h / max(1, w))))
                captured += 1
            if captured:
                self.note.set_visible(False)
            else:
                self.note.set_label(_("Live capture unavailable"))
        except GLib.Error:
            self.note.set_label(_("Live capture unavailable"))
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        return False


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

    def toggle(self, kind):
        if kind == "launcher":
            self.controller.toggle("launcher")
        elif kind == "control_center":
            self.controller.toggle("control_center")
        elif kind == "calendar":
            self.controller.toggle("calendar")
        self.sync()

    def open_context(self, item, info):
        self.shell.close_other_desktop_surfaces(self.output())
        self.context_menu.populate(item, info)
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
        fast = self._preview_timer is not None or self.controller.preview is not None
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
        if self.controller.preview is not None:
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
