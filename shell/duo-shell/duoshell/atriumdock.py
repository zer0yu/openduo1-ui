"""The desktop Dock: a floating, non-exclusive capsule on one desk output.

This is the desk implementation of the Atrium-inspired design. The mobile
Dock in dock.py is separate and unchanged. Visual size comes from Atrium's
small-display metrics; the approved Gemini desktop mock supplies the floating
bottom-centred form and the light/dark translucent material direction.
"""

import math

import cairo
import gi

gi.require_foreign("cairo")
from gi.repository import Gdk, GLib, Graphene, Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

from . import (  # noqa: E402
    apps,
    atriumblur,
    atriumblurproc,
    atriumlayout,
    atriummath,
    atriumvisibility,
    deskmodel,
    desktopmodel,
    dockmodel,
    status,
    timefmt,
    wc,
)
from .i18n import _  # noqa: E402

HEIGHT = atriumlayout.METRICS.height
LONG_PRESS_S = 0.6
REVEAL_GRACE_MS = 2600
MAGNIFY = 1.5
TOP_HEADROOM = 8
BOTTOM_INSET = 8


def continuous_path(ctx, x, y, width, height, radius, steps=48):
    """A sampled path of the analytic G3 boundary in a cairo context."""
    profile = atriummath.corner_for(width, height, radius)
    reach = profile.reach
    if width <= 0 or height <= 0:
        return
    if reach <= 0:
        ctx.rectangle(x, y, width, height)
        return
    centres = (
        (x + width - reach, y + reach),
        (x + width - reach, y + height - reach),
        (x + reach, y + height - reach),
        (x + reach, y + reach),
    )
    first = True
    for corner in range(4):
        cx, cy = centres[corner]
        for i in range(steps + 1):
            px, py = atriummath.continuous_corner_point(math.pi / 2.0 * i / steps, profile.a)
            rx = px if corner == 0 else -py if corner == 1 else -px if corner == 2 else py
            ry = py if corner == 0 else px if corner == 1 else -py if corner == 2 else -px
            if first:
                ctx.move_to(cx + reach * rx, cy + reach * ry)
                first = False
            else:
                ctx.line_to(cx + reach * rx, cy + reach * ry)
    ctx.close_path()


class CapsuleBackground(Gtk.DrawingArea):
    """The sampled G3 capsule behind the Dock's widgets."""

    def __init__(self):
        super().__init__()
        self.capsule_width = 1
        self.capsule_height = HEIGHT
        self.variant = "dark"
        self.mix = 0.0  # 0 dark, 1 light; set_material_variant animates it over 450 ms
        self.edge = "bottom"
        self.set_can_target(False)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_draw_func(self._draw)

    def _draw(self, _area, ctx, width, height):
        capsule = min(self.capsule_width, width if self.edge != "left" else height)
        if self.edge == "left":
            x = (width - self.capsule_height) / 2.0
            y = (height - capsule) / 2.0
            continuous_path(ctx, x, y, self.capsule_height, capsule, atriumlayout.METRICS.radius)
        else:
            x = (width - capsule) / 2.0
            y = height - BOTTOM_INSET - self.capsule_height
            continuous_path(ctx, x, y, capsule, self.capsule_height, atriumlayout.METRICS.radius)
        dark = (24.0 / 255.0, 27.0 / 255.0, 33.0 / 255.0, 0.66)
        light = (1.0, 1.0, 1.0, 0.34)
        mix = max(0.0, min(1.0, self.mix))
        rgba = tuple(dark[i] + (light[i] - dark[i]) * mix for i in range(4))
        ctx.set_source_rgba(*rgba)
        ctx.fill_preserve()
        ctx.set_source_rgba(1.0, 1.0, 1.0, 0.12 + (0.42 - 0.12) * mix)
        ctx.set_line_width(1.0)
        ctx.stroke()


class WaveVisual(Gtk.Box):
    """Render-only wave transform around a stable hit-target allocation."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL)
        self.dx = 0.0
        self.scale = 1.0
        self.vertical = False

    def set_wave(self, dx, scale):
        dx = max(-80.0, min(80.0, dx))
        scale = max(1.0, min(2.0, scale))
        if abs(dx - self.dx) < 0.01 and abs(scale - self.scale) < 0.001:
            return
        self.dx = dx
        self.scale = scale
        self.queue_draw()

    def do_snapshot(self, snapshot):
        if abs(self.dx) > 0.01 or abs(self.scale - 1.0) > 0.001:
            width = max(1.0, self.get_width())
            height = max(1.0, self.get_height())
            cx = width / 2.0 + self.dx
            cy = height / 2.0
            snapshot.save()
            snapshot.translate(
                Graphene.Point().init(
                    width / 2.0 if self.vertical else cx, cy if self.vertical else height / 2.0
                )
            )
            snapshot.scale(self.scale, self.scale)
            snapshot.translate(Graphene.Point().init(-width / 2.0, -height / 2.0))
            Gtk.Box.do_snapshot(self, snapshot)
            snapshot.restore()
        else:
            Gtk.Box.do_snapshot(self, snapshot)


class ShiftedVisual(Gtk.Box):
    """Render-only vertical slide for the whole Dock body."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.shift_y = 0.0
        self.shift_x = 0.0

    def set_shift(self, shift_y, shift_x=0.0):
        if abs(shift_y - self.shift_y) > 0.001 or abs(shift_x - self.shift_x) > 0.001:
            self.shift_y = shift_y
            self.shift_x = shift_x
            self.queue_draw()

    def do_snapshot(self, snapshot):
        if abs(self.shift_y) > 0.01 or abs(self.shift_x) > 0.01:
            snapshot.save()
            snapshot.translate(Graphene.Point().init(self.shift_x, self.shift_y))
            Gtk.Box.do_snapshot(self, snapshot)
            snapshot.restore()
        else:
            Gtk.Box.do_snapshot(self, snapshot)




class BatteryGlyph(Gtk.DrawingArea):
    """A legible battery glyph independent of tiny symbolic-icon rasterisation."""

    def __init__(self):
        super().__init__()
        self.percent = None
        self.powered = False
        self.dark_foreground = False
        self.set_can_target(False)
        self.set_size_request(22, 12)
        self.set_valign(Gtk.Align.CENTER)
        self.set_draw_func(self._draw)

    def set_dark(self, dark):
        dark = bool(dark)
        if dark != self.dark_foreground:
            self.dark_foreground = dark
            self.queue_draw()

    def set_state(self, percent, powered):
        percent = None if percent is None else max(0, min(100, int(percent)))
        powered = bool(powered)
        if percent != self.percent or powered != self.powered:
            self.percent = percent
            self.powered = powered
            self.queue_draw()

    def _draw(self, _area, ctx, width, height):
        x = 1.0
        y = (height - 9.0) / 2.0
        body_w = 15.0
        body_h = 9.0
        known = self.percent is not None
        if self.dark_foreground:
            foreground = (0.10, 0.12, 0.16, 1.0)
        else:
            foreground = (1.0, 1.0, 1.0, 1.0)
        outline = (foreground[0], foreground[1], foreground[2], 0.78 if known else 0.35)
        fill = (0.30, 0.68, 0.30, 0.95) if self.powered else (
            foreground[0], foreground[1], foreground[2], 0.82
        )
        if not known:
            fill = (foreground[0], foreground[1], foreground[2], 0.25)

        ctx.set_line_width(1.0)
        ctx.set_source_rgba(*outline)
        ctx.new_sub_path()
        ctx.arc(x + 2.0, y + 2.0, 2.0, math.pi, math.pi * 1.5)
        ctx.arc(x + body_w - 2.0, y + 2.0, 2.0, math.pi * 1.5, math.pi * 2.0)
        ctx.arc(x + body_w - 2.0, y + body_h - 2.0, 2.0, 0.0, math.pi * 0.5)
        ctx.arc(x + 2.0, y + body_h - 2.0, 2.0, math.pi * 0.5, math.pi)
        ctx.close_path()
        ctx.stroke()
        ctx.rectangle(x + body_w + 0.5, y + 3.0, 2.0, 3.0)
        ctx.fill()

        if known:
            inner_x = x + 2.0
            inner_y = y + 2.0
            inner_w = (body_w - 4.0) * self.percent / 100.0
            if inner_w > 0.4:
                ctx.set_source_rgba(*fill)
                ctx.rectangle(inner_x, inner_y, inner_w, body_h - 4.0)
                ctx.fill()
            if self.powered:
                ctx.set_source_rgba(0.08, 0.10, 0.12, 0.92)
                ctx.move_to(x + 8.5, y + 1.0)
                ctx.line_to(x + 5.5, y + 5.0)
                ctx.line_to(x + 7.7, y + 5.0)
                ctx.line_to(x + 6.4, y + 8.0)
                ctx.line_to(x + 10.0, y + 4.0)
                ctx.line_to(x + 7.8, y + 4.0)
                ctx.close_path()
                ctx.fill()


class EdgeRevealSensor(Gtk.Window):
    """A narrow bottom-edge input surface shown only while the Dock is hidden."""

    def __init__(self, app, monitor, on_reveal, edge="bottom"):
        super().__init__(application=app)
        self.add_css_class("duo-atrium-sensor")
        self.set_decorated(False)
        LayerShell.init_for_window(self)
        LayerShell.set_namespace(self, "duo-atrium-dock-edge")
        LayerShell.set_layer(self, LayerShell.Layer.OVERLAY)
        LayerShell.set_monitor(self, monitor)
        LayerShell.set_anchor(self, LayerShell.Edge.LEFT, edge == "left")
        LayerShell.set_anchor(self, LayerShell.Edge.BOTTOM, edge != "left")
        LayerShell.set_keyboard_mode(self, LayerShell.KeyboardMode.NONE)
        LayerShell.set_exclusive_zone(self, 0)
        width = max(1, monitor.get_geometry().width)
        height = max(1, monitor.get_geometry().height)
        self.set_default_size(width, 12) if edge != "left" else self.set_default_size(12, height)
        child = Gtk.Box()
        child.set_opacity(0.0)
        self.set_child(child)
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", lambda *_a: on_reveal())
        motion.connect("motion", lambda *_a: on_reveal())
        self.add_controller(motion)


class AtriumDock(Gtk.Window):
    def __init__(self, app, shell, monitor):
        super().__init__(application=app)
        self.app = app
        self.shell = shell
        self.monitor = monitor
        self.shown = None
        self.toast_timer = None
        self.entries = []
        self.app_visuals = []
        self.visible_count = 0
        self.has_overflow = False
        self.pointer_x = -1.0
        self.pointer_y = -1.0
        self.visibility_mode = dockmodel.load_visibility(dockmodel.config_path())
        self.revealed = False
        self.hide_timer = None
        self.slide = 0.0
        self.slide_target = 0.0
        self.slide_from = 0.0
        self.slide_elapsed_ms = 0.0
        self.slide_duration_ms = 1.0
        self.slide_moving = False
        self.edge_sensor = None
        self.wave = atriummath.HoverWave()
        self.tick_added = False
        self.tick_id = None
        self.last_frame_ms = None
        self.material_variant = "dark"
        self.material_from = 0.0
        self.material_target = 0.0
        self.material_elapsed_ms = 450.0
        self.shell_visible = False
        self.popover_open = False
        self.edge = dockmodel.load_edge(dockmodel.config_path())
        self.blur = atriumblurproc.BlurEffect()
        self.add_css_class("duo-atrium-dock")
        self.add_css_class("edge-left" if self.edge == "left" else "edge-bottom")
        self.add_css_class("dark")
        self.set_decorated(False)
        self.connect("realize", lambda *_a: self._apply_input_region())
        self.connect("map", lambda *_a: self.update_visibility())
        self.connect("notify::visible", lambda *_a: self._sync_blur())
        self.connect("unmap", lambda *_a: self._hide_edge_sensor())
        LayerShell.init_for_window(self)
        LayerShell.set_namespace(self, "duo-atrium-dock")
        LayerShell.set_layer(self, LayerShell.Layer.OVERLAY)
        LayerShell.set_monitor(self, monitor)
        LayerShell.set_anchor(self, LayerShell.Edge.LEFT, self.edge == "left")
        LayerShell.set_anchor(self, LayerShell.Edge.BOTTOM, self.edge != "left")
        LayerShell.set_keyboard_mode(self, LayerShell.KeyboardMode.NONE)
        LayerShell.set_exclusive_zone(self, 0)

        self.background = CapsuleBackground()
        self.background.edge = self.edge
        orientation = (
            Gtk.Orientation.VERTICAL if self.edge == "left" else Gtk.Orientation.HORIZONTAL
        )
        self.row = Gtk.Box(orientation=orientation, spacing=atriumlayout.METRICS.gap)
        self.row.add_css_class("dock-row")
        if self.edge == "left":
            self.row.set_halign(Gtk.Align.FILL)
            self.row.set_valign(Gtk.Align.CENTER)
        else:
            self.row.set_halign(Gtk.Align.CENTER)
            self.row.set_valign(Gtk.Align.FILL)

        self.launcher = Gtk.Button()
        self.launcher.add_css_class("dock-launcher")
        self.launcher.set_can_focus(False)
        self.launcher.set_valign(Gtk.Align.FILL)
        self._oriented_size(self.launcher, atriumlayout.METRICS.launcher)
        launcher_icon = Gtk.Image.new_from_icon_name("view-app-grid-symbolic")
        launcher_icon.set_pixel_size(atriumlayout.METRICS.icon)
        launcher_icon.set_halign(Gtk.Align.CENTER)
        launcher_icon.set_valign(Gtk.Align.CENTER)
        self.launcher.set_child(self._visual_plate(launcher_icon))
        self.launcher.set_tooltip_text(_("Apps"))
        self.launcher.update_property([Gtk.AccessibleProperty.LABEL], [_("Apps")])
        self.launcher.connect(
            "clicked", lambda _b: shell.toggle_desktop_surface(self.connector(), "launcher")
        )
        launcher_menu = Gtk.GestureClick()
        launcher_menu.set_button(3)
        launcher_menu.connect("pressed", lambda *_a: self.open_visibility_menu())
        self.launcher.add_controller(launcher_menu)

        self.wifi = Gtk.Image.new_from_icon_name("network-wireless-offline-symbolic")
        self.wifi.set_pixel_size(15)
        self.clock = Gtk.Label()
        self.clock.add_css_class("clock")
        self.date = Gtk.Label()
        self.date.add_css_class("date")
        when = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        when.set_valign(Gtk.Align.CENTER)
        when.append(self.clock)
        when.append(self.date)
        when.set_halign(Gtk.Align.CENTER)
        self.tray = Gtk.Button()
        self.tray.add_css_class("dock-tray")
        self.tray.set_can_focus(False)
        self.tray.set_valign(Gtk.Align.FILL)
        status_len = 52 if self.edge == "left" else 90
        self._oriented_size(self.tray, status_len)
        self.bluetooth_icon = Gtk.Image.new_from_icon_name("bluetooth-disabled-symbolic")
        self.bluetooth_icon.set_pixel_size(12)
        self.battery_icon = BatteryGlyph()
        self.battery_percent = Gtk.Label(label="--")
        self.battery_percent.add_css_class("dock-battery-percent")
        self.wifi.set_pixel_size(14)
        self.bluetooth_icon.set_pixel_size(13)
        if self.edge == "left":
            # The 52-DIP vertical capsule cannot fit horizontal Wi-Fi+BT or
            # battery+percent pairs. Keep the real battery glyph, stack the
            # status icons, and omit only the redundant numeric percent there.
            status_icons = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            status_icons.append(self.wifi)
            status_icons.append(self.bluetooth_icon)
            status_icons.append(self.battery_icon)
            self.battery_percent.set_visible(False)
        else:
            status_icons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            status_icons.append(self.wifi)
            status_icons.append(self.bluetooth_icon)
            status_icons.append(self.battery_icon)
            status_icons.append(self.battery_percent)
        status_icons.set_halign(Gtk.Align.CENTER)
        status_icons.set_valign(Gtk.Align.CENTER)
        self.tray.set_child(status_icons)
        self.tray.set_tooltip_text(_("System status"))
        self.tray.update_property([Gtk.AccessibleProperty.LABEL], [_("System status")])
        self.tray.connect(
            "clicked", lambda _b: shell.toggle_desktop_surface(self.connector(), "control_center")
        )
        tray_menu = Gtk.GestureClick()
        tray_menu.set_button(3)
        tray_menu.connect("pressed", lambda *_a: self.open_visibility_menu())
        self.tray.add_controller(tray_menu)
        self.clock_button = Gtk.Button()
        self.clock_button.add_css_class("dock-clock")
        self.clock_button.set_can_focus(False)
        self.clock_button.set_valign(Gtk.Align.FILL)
        self._oriented_size(
            self.clock_button, atriumlayout.METRICS.tray - status_len
        )
        self.clock_button.set_child(when)
        self.clock_button.set_tooltip_text(_("Calendar"))
        self.clock_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Calendar")])
        self.clock_button.connect(
            "clicked", lambda _b: shell.toggle_desktop_surface(self.connector(), "calendar")
        )

        overlay = Gtk.Overlay()
        overlay.set_child(self.background)
        overlay.add_overlay(self.row)
        self.body = ShiftedVisual()
        self.body.append(overlay)
        self.set_child(self.body)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._pointer_motion)
        motion.connect("leave", self._pointer_leave)
        self.row.add_controller(motion)

        self.toast = Gtk.Label()
        self.toast.add_css_class("toast")
        self.toast.set_halign(Gtk.Align.CENTER)
        self.toast.set_valign(Gtk.Align.START)
        self.toast.set_visible(False)
        overlay.add_overlay(self.toast)

        self._sync_size(0)
        self.populate(force=True)

    def present(self):
        self.shell_visible = True
        super().present()
        self._sync_blur()

    def set_visible(self, visible):
        self.shell_visible = bool(visible)
        super().set_visible(visible)
        self._sync_blur()

    def connector(self):
        return self.monitor.get_connector()

    def set_visibility_mode(self, mode):
        self.visibility_mode = atriumvisibility.normalize_mode(mode)
        try:
            dockmodel.save_visibility(dockmodel.config_path(), self.visibility_mode)
        except OSError as e:
            print("duo-shell: atrium dock: cannot save visibility: %s" % e, flush=True)
        self.revealed = False
        self.update_visibility()

    def set_edge(self, edge):
        edge = desktopmodel.normalize_edge(edge)
        if edge == self.edge:
            return
        try:
            dockmodel.save_edge(dockmodel.config_path(), edge)
        except OSError as e:
            print("duo-shell: atrium dock: cannot save edge: %s" % e, flush=True)
        # Rebuilding the layer surface is safer than mutating every allocation
        # and input-region rule in place; the compositor-facing object is small.
        output = self.connector()
        self.destroy()
        self.shell.taskbars.pop(output, None)
        taskbar = self.shell.taskbar_for(output)
        if taskbar is not None:
            taskbar.update(self.shell.state)
            taskbar.present()

    def destroy(self):
        self.blur.stop()
        if self.edge_sensor is not None:
            self.edge_sensor.destroy()
            self.edge_sensor = None
        Gtk.Window.destroy(self)

    def _output_size(self):
        geo = self.monitor.get_geometry()
        return max(1, geo.width), max(1, geo.height)

    def _apply_input_region(self):
        surface = self.get_surface()
        if surface is None:
            return
        if self.slide_target > 0.0:
            surface.set_input_region(cairo.Region())
            return
        if self.edge == "left":
            y = round((self.surface_height - self.capsule_width) / 2.0)
            region = cairo.RectangleInt(TOP_HEADROOM, y, HEIGHT, round(self.capsule_width))
        else:
            x = round((self.surface_width - self.capsule_width) / 2.0)
            region = cairo.RectangleInt(x, TOP_HEADROOM, round(self.capsule_width), HEIGHT)
        surface.set_input_region(cairo.Region(region))

    def _sync_size(self, app_count):
        width, height = self._output_size()
        axis = height if self.edge == "left" else width
        self.visible_count, self.has_overflow = atriumlayout.fit_apps(app_count, axis)
        capsule = atriumlayout.capsule_width(self.visible_count, axis, overflow=self.has_overflow)
        if self.edge == "left":
            surface_w, surface_h, margin = atriumlayout.surface_geometry_left(capsule, width)
            self.row.set_size_request(surface_w, capsule)
            LayerShell.set_margin(self, LayerShell.Edge.LEFT, margin)
            LayerShell.set_margin(self, LayerShell.Edge.BOTTOM, 0)
        else:
            surface_w, surface_h, margin = atriumlayout.surface_geometry(capsule, height)
            self.row.set_size_request(capsule, surface_h)
            LayerShell.set_margin(self, LayerShell.Edge.BOTTOM, margin)
            LayerShell.set_margin(self, LayerShell.Edge.LEFT, 0)
        self.capsule_width = capsule
        self.surface_width = surface_w
        self.surface_height = surface_h
        self.background.capsule_width = capsule
        self.background.capsule_height = HEIGHT
        self.set_default_size(surface_w, surface_h)
        self._apply_input_region()
        self._sync_blur()

    def _sync_blur(self):
        width, height = self._output_size()
        if self.edge == "left":
            margin = max(0, min(8, round(width * 0.013)) - 8)
            y = round((self.surface_height - self.capsule_width) / 2.0)
            rects = atriumblur.capsule_scanlines(
                TOP_HEADROOM, y, HEIGHT, self.capsule_width, atriumlayout.METRICS.radius
            )
            rects = atriumblur.shifted_scanlines(
                rects,
                0,
                self.surface_width,
                self.surface_height,
                dx=-self.slide * self.surface_width,
            )
        else:
            margin = atriumlayout.bottom_margin(height) - 8
            x = round((self.surface_width - self.capsule_width) / 2.0)
            rects = atriumblur.capsule_scanlines(
                x, TOP_HEADROOM, self.capsule_width, HEIGHT, atriumlayout.METRICS.radius
            )
            rects = atriumblur.shifted_scanlines(
                rects, self.slide * self.surface_height, self.surface_width, self.surface_height
            )
        visible = self.shell_visible and bool(rects)
        self.blur.send(
            self.connector() or "",
            self.surface_width,
            self.surface_height,
            margin,
            rects,
            visible,
            edge=self.edge,
        )

    def _windows(self):
        st = self.shell.wc_state or {}
        return dockmodel.windows_on(st.get("windows"), self.connector(), st)

    def populate(self, force=False):
        index, infos = self.shell.app_index()
        windows = self._windows()
        entries = dockmodel.items(self.shell.pinned, windows, index)
        self._sync_size(len(entries))
        visible = entries[: self.visible_count]
        hidden = len(entries) - len(visible)
        signature = (
            deskmodel.taskbar_signature(visible, windows),
            self.visible_count,
            self.has_overflow,
            hidden,
        )
        self.update_visibility()
        if not force and signature == self.shown and self.row.get_first_child() is not None:
            return
        self.shown = signature
        self.entries = visible
        self.app_visuals = []
        child = self.row.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.row.remove(child)
            child = nxt

        self.row.append(self.launcher)
        self.row.append(self._separator())
        for item in visible:
            front = bool(item.app_id) and deskmodel.is_front_app(windows, item.app_id)
            self.row.append(self._app_button(item, infos.get(item.desktop_id), front))
        if self.has_overflow:
            self.row.append(self._overflow_button(hidden))
        self.row.append(self._separator())
        self.row.append(self.tray)
        self.row.append(self.clock_button)
        self._apply_wave()

    def _separator(self):
        separator = Gtk.Separator(
            orientation=Gtk.Orientation.HORIZONTAL
            if self.edge == "left"
            else Gtk.Orientation.VERTICAL
        )
        separator.add_css_class("dock-separator")
        separator.set_valign(Gtk.Align.CENTER)
        return separator

    def _oriented_size(self, widget, length):
        if self.edge == "left":
            widget.set_size_request(-1, length)
        else:
            widget.set_size_request(length, -1)

    def _visual_plate(self, child, css="plate"):
        visual = WaveVisual()
        visual.add_css_class(css)
        visual.set_size_request(atriumlayout.METRICS.plate, atriumlayout.METRICS.plate)
        if self.edge == "left":
            visual.set_halign(Gtk.Align.START)
            visual.set_margin_start(BOTTOM_INSET + (HEIGHT - atriumlayout.METRICS.plate) // 2)
        else:
            visual.set_valign(Gtk.Align.END)
            visual.set_margin_bottom(BOTTOM_INSET + (HEIGHT - atriumlayout.METRICS.plate) // 2)
        visual.append(child)
        return visual

    def _overflow_button(self, hidden):
        button = Gtk.Button()
        button.add_css_class("dock-overflow")
        button.set_can_focus(False)
        button.set_valign(Gtk.Align.FILL)
        self._oriented_size(button, atriumlayout.METRICS.overflow)
        label = Gtk.Label(label="+%d" % hidden)
        label.add_css_class("overflow-count")
        label.set_halign(Gtk.Align.CENTER)
        label.set_valign(Gtk.Align.CENTER)
        button.set_child(self._visual_plate(label))
        button.set_tooltip_text(_("More apps"))
        button.update_property([Gtk.AccessibleProperty.LABEL], [_("More apps")])
        button.connect("clicked", lambda _b: self.open_overflow(hidden))
        return button

    def _app_button(self, item, info, front):
        button = Gtk.Button()
        button.add_css_class("task")
        if front:
            button.add_css_class("front")
        button.set_can_focus(False)
        button.set_valign(Gtk.Align.FILL)
        self._oriented_size(button, atriumlayout.METRICS.plate)
        image = Gtk.Image()
        if info is not None and info.get_icon() is not None:
            image.set_from_gicon(info.get_icon())
        else:
            image.set_from_icon_name("application-x-executable-symbolic")
        image.set_pixel_size(atriumlayout.METRICS.icon)
        image.set_halign(Gtk.Align.CENTER)
        image.set_valign(Gtk.Align.CENTER)
        dot = Gtk.Box()
        dot.add_css_class("dot")
        dot.set_halign(Gtk.Align.CENTER)
        dot.set_valign(Gtk.Align.END)
        dot.set_margin_bottom(6)
        dot.set_opacity(1.0 if item.running else 0.0)
        box = Gtk.Overlay()
        box.set_child(image)
        box.add_overlay(dot)
        visual = self._visual_plate(box)
        button.set_child(visual)
        self.app_visuals.append((button, visual))
        name = apps.info_label(info, item.app_id or "")
        button.set_tooltip_text(name)
        button.update_property([Gtk.AccessibleProperty.LABEL], [name])
        held = {"at": None, "menu": False}
        down = Gtk.GestureClick()
        down.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        down.connect(
            "pressed",
            lambda *_a: (held.__setitem__("at", GLib.get_monotonic_time()), held.__setitem__("menu", False)),
        )
        button.add_controller(down)
        long_press = Gtk.GestureLongPress()
        long_press.connect(
            "pressed", lambda *_a: self._long_pressed(item, info, button, held)
        )
        button.add_controller(long_press)
        secondary = Gtk.GestureClick()
        secondary.set_button(3)
        secondary.connect("pressed", lambda *_a: self.open_context(item, info, button))
        button.add_controller(secondary)
        hover = Gtk.EventControllerMotion()
        hover.connect("enter", lambda c, *_a: None if self._touch_event(c) else self.preview_item(item))
        hover.connect("leave", lambda c, *_a: None if self._touch_event(c) else self.cancel_preview())
        button.add_controller(hover)
        button.connect("clicked", lambda _b: self._clicked(item, info, held, button))
        return button

    def _long_pressed(self, item, info, source, held):
        held["menu"] = True
        # Long press is the touch route to the same transient context menu as
        # secondary click; Pin/Unpin remains an explicit menu action.
        self.open_context(item, info, source)

    def _clicked(self, item, info, held, source=None):
        at, held["at"] = held["at"], None
        menu, held["menu"] = held.get("menu"), False
        if menu:
            return
        if at is not None and (GLib.get_monotonic_time() - at) / 1e6 >= LONG_PRESS_S:
            # Fallback for backends/input paths where GtkGestureLongPress did
            # not win the sequence: release still opens the menu rather than
            # launching as a side effect of the same long press.
            self.open_context(item, info, source)
        else:
            self.tap(item, info)


    def _context_anchor(self, source):
        """Output-local logical centre of the triggering Dock button."""
        if source is None:
            return None
        try:
            ok, point = source.compute_point(self.row, Graphene.Point().init(0, 0))
        except (AttributeError, TypeError, ValueError):
            return None
        if not ok:
            return None
        if self.edge == "left":
            row_start = (self.surface_height - self.capsule_width) / 2.0
            return {"y": row_start + point.y + source.get_height() / 2.0}
        row_start = (self.surface_width - self.capsule_width) / 2.0
        return {"x": row_start + point.x + source.get_width() / 2.0}

    def open_visibility_menu(self):
        manager = self.shell.desktop_surface_manager_for(self.connector())
        if manager is not None:
            manager.open_dock_visibility(self.visibility_mode)

    def open_context(self, item, info, source=None):
        manager = self.shell.desktop_surface_manager_for(self.connector())
        if manager is not None:
            manager.open_context(item, info, self._context_anchor(source))

    def open_overflow(self, hidden):
        manager = self.shell.desktop_surface_manager_for(self.connector())
        if manager is None:
            self.show_toast(_("%d more apps") % hidden)
            return
        _index, infos = self.shell.app_index()
        windows = self._windows()
        entries = dockmodel.items(self.shell.pinned, windows, _index)
        manager.open_overflow(entries[self.visible_count :])

    def preview_item(self, item):
        if not item.running:
            return
        manager = self.shell.desktop_surface_manager_for(self.connector())
        if manager is not None:
            windows = desktopmodel.windows_for_app(self._windows(), item, self.shell.app_index()[0])
            manager.open_preview_later(item, windows)

    def cancel_preview(self):
        manager = self.shell.desktop_surfaces.get(self.connector())
        if manager is not None:
            manager.cancel_preview()

    def tap(self, item, info):
        action, window = deskmodel.tap_action(self._windows(), item.app_id)
        if action == "activate":
            self._wc("activate_window", window=window)
        elif action == "minimize":
            self._wc("minimize_window", window=window)
        else:
            self.shell.desk_launch(self.connector(), info, self.get_display())

    def pin(self, item):
        if not item.desktop_id:
            self.show_toast(_("Cannot pin this app"))
            return
        pinned = self.shell.toggle_pin(item.desktop_id)
        self.show_toast(_("Pinned") if pinned else _("Unpinned"))

    def _wc(self, name, **args):
        try:
            wc.request(name, **args)
        except (OSError, RuntimeError, ValueError) as e:
            print("duo-shell: atrium dock: %s: %s" % (name, e), flush=True)

    def show_toast(self, text):
        self.toast.set_label(text)
        self.toast.set_visible(True)
        if self.toast_timer is not None:
            GLib.source_remove(self.toast_timer)
        self.toast_timer = GLib.timeout_add(1400, self._toast_done)
        self.update_visibility()

    def _toast_done(self):
        self.toast_timer = None
        self.toast.set_visible(False)
        self.update_visibility()
        return False

    def update(self, st):
        now = GLib.DateTime.new_now_local()
        self.clock.set_label(now.format(timefmt.hm()) or "")
        self.date.set_label(now.format("%x") or "")
        self.wifi.set_from_icon_name(status.wifi_icon((st or {}).get("wifi") or {}))
        bluetooth_on = bool((st or {}).get("bluetooth"))
        self.bluetooth_icon.set_from_icon_name(
            "bluetooth-active-symbolic" if bluetooth_on else "bluetooth-disabled-symbolic"
        )
        self.bluetooth_icon.set_opacity(1.0 if bluetooth_on else 0.45)
        battery = (st or {}).get("battery") or (None, None)
        percent = battery[0] if isinstance(battery, (list, tuple)) else None
        charging = battery[1] if isinstance(battery, (list, tuple)) and len(battery) > 1 else None
        self.battery_icon.set_state(percent, charging in ("Charging", "Full", "Not charging"))
        self.battery_icon.set_opacity(1.0 if percent is not None else 0.45)
        self.battery_percent.set_label("--" if percent is None else "%d%%" % percent)
        self.battery_percent.set_opacity(1.0 if percent is not None else 0.35)
        is_charging = charging in ("Charging", "Full", "Not charging")
        if is_charging:
            self.battery_percent.add_css_class("charging")
            self.battery_icon.add_css_class("charging")
        else:
            self.battery_percent.remove_css_class("charging")
            self.battery_icon.remove_css_class("charging")

    def _sensor_for(self):
        if self.edge_sensor is None:
            self.edge_sensor = EdgeRevealSensor(self.app, self.monitor, self.reveal_edge, self.edge)
        return self.edge_sensor

    def _hide_edge_sensor(self):
        if self.edge_sensor is not None and self.edge_sensor.get_visible():
            self.edge_sensor.set_visible(False)

    def _sync_edge_sensor(self):
        should = self.get_visible() and self.slide_target > 0.0
        if should:
            sensor = self._sensor_for()
            if not sensor.get_visible():
                sensor.present()
        else:
            self._hide_edge_sensor()

    def _cancel_reveal_timer(self):
        if self.hide_timer is not None:
            GLib.source_remove(self.hide_timer)
            self.hide_timer = None

    def reveal_edge(self):
        if not self.get_visible():
            return
        if any(w.get("fullscreen") and not w.get("minimized") for w in self._windows()):
            return
        self._cancel_reveal_timer()
        self.revealed = True
        self.update_visibility()

    def _reveal_done(self):
        self.hide_timer = None
        self.revealed = False
        self.update_visibility()
        return False

    def _schedule_reveal_done(self):
        self._cancel_reveal_timer()
        if self.revealed:
            self.hide_timer = GLib.timeout_add(REVEAL_GRACE_MS, self._reveal_done)

    def update_visibility(self):
        width, height = self._output_size()
        covered = atriumvisibility.any_covers_output(self._windows(), width, height)
        if self.visibility_mode == "auto" and not covered:
            self.revealed = False
            self._cancel_reveal_timer()
        hidden = atriumvisibility.should_hide(
            self.visibility_mode,
            covered,
            revealed=self.revealed,
            pointer_inside=self.pointer_x >= 0.0,
            popover_open=self.toast.get_visible() or self.popover_open,
        )
        self._set_slide_hidden(hidden)
        self._sync_blur()

    def _set_slide_hidden(self, hidden):
        target = 1.0 if hidden else 0.0
        if target == self.slide_target and not self.slide_moving:
            self._sync_edge_sensor()
            return
        if target == self.slide_target and self.slide_moving:
            return
        self.slide_target = target
        self.slide_from = self.slide
        self.slide_elapsed_ms = 0.0
        self.slide_duration_ms = 300.0 if target else 420.0
        self.slide_moving = True
        self._sync_edge_sensor()
        self._apply_input_region()
        self._ensure_tick()

    def _slide_step(self, dt):
        if not self.slide_moving:
            return False
        self.slide_elapsed_ms += dt
        t = atriummath.clamp(self.slide_elapsed_ms / self.slide_duration_ms, 0.0, 1.0)
        if self.slide_target > 0.0:
            eased = t * t * t
        else:
            eased = atriummath.ease_out_back(t, 0.55)
        self.slide = self.slide_from + (self.slide_target - self.slide_from) * eased
        if t >= 1.0:
            self.slide = self.slide_target
            self.slide_moving = False
        self.body.set_shift(
            0.0 if self.edge == "left" else self.slide * self.surface_height,
            -self.slide * self.surface_width if self.edge == "left" else 0.0,
        )
        self._sync_blur()
        if not self.slide_moving:
            self._apply_input_region()
            self._sync_edge_sensor()
        return self.slide_moving

    def set_material_variant(self, variant):
        variant = "light" if variant == "light" else "dark"
        if variant == self.material_variant:
            return
        self.remove_css_class(self.material_variant)
        self.material_variant = variant
        self.add_css_class(variant)
        self.background.variant = variant
        self.material_from = self.background.mix
        self.material_target = 1.0 if variant == "light" else 0.0
        settings = Gtk.Settings.get_default()
        animations = settings is None or bool(settings.get_property("gtk-enable-animations"))
        self.material_elapsed_ms = 0.0 if animations else 450.0
        if not animations:
            self.background.mix = self.material_target
        self.background.queue_draw()
        self.battery_icon.set_dark(variant == "light")
        if animations:
            self._ensure_tick()

    def _material_step(self, dt):
        if self.material_elapsed_ms >= 450.0:
            return False
        self.material_elapsed_ms += dt
        t = atriummath.clamp(self.material_elapsed_ms / 450.0, 0.0, 1.0)
        eased = 1.0 - (1.0 - t) * (1.0 - t)
        self.background.mix = self.material_from + (self.material_target - self.material_from) * eased
        self.background.queue_draw()
        return t < 1.0

    @staticmethod
    def _touch_event(controller):
        if controller is None:
            return False
        event = controller.get_current_event()
        if event is None:
            return False
        device = event.get_device()
        return device is not None and device.get_source() == Gdk.InputSource.TOUCHSCREEN

    def _pointer_motion(self, controller, x, y):
        if self._touch_event(controller):
            # Touch is a tap, not a hover: driving the magnification wave or
            # visibility keep-alive from it makes icons jump away from their
            # stable hit plates and opens previews under the finger.
            return
        self.pointer_x = x
        self.pointer_y = y
        self._cancel_reveal_timer()
        if not self.tick_added:
            self._wave_step(16.0)
            self._apply_wave()
        self.update_visibility()
        self._ensure_tick()

    def _pointer_leave(self, controller):
        if self._touch_event(controller):
            return
        self.pointer_x = -1.0
        self.pointer_y = -1.0
        if not self.tick_added:
            self._wave_step(16.0)
            self._apply_wave()
        self._schedule_reveal_done()
        self._ensure_tick()

    def _request_wave_frame(self):
        self.row.queue_draw()
        clock = self.row.get_frame_clock()
        if clock is not None:
            clock.request_phase(Gdk.FrameClockPhase.UPDATE)

    def _ensure_tick(self):
        if not self.tick_added:
            self.tick_added = True
            self.last_frame_ms = None
            self._tick_callback = lambda widget, clock: self._tick(widget, clock)
            self.tick_id = self.row.add_tick_callback(self._tick_callback)
        self._request_wave_frame()

    def _wave_step(self, dt):
        return self.wave.update(
            dt,
            pointer_x=self.pointer_y if self.edge == "left" else self.pointer_x,
            pointer_y=self.pointer_x if self.edge == "left" else self.pointer_y,
            bar_top=TOP_HEADROOM,
            magnify=MAGNIFY,
            magnify_range=(atriumlayout.METRICS.plate + atriumlayout.METRICS.gap) * 2.3,
        )

    def _tick(self, _widget, frame_clock):
        now_ms = frame_clock.get_frame_time() / 1000.0
        if self.last_frame_ms is None:
            dt = 16.666
        else:
            dt = max(0.0, min(100.0, now_ms - self.last_frame_ms))
        self.last_frame_ms = now_ms
        sliding = self._slide_step(dt)
        moving = self._wave_step(dt)
        material = self._material_step(dt)
        self._apply_wave()
        active = moving or sliding or material
        if active:
            self._request_wave_frame()
        if not active:
            self.tick_added = False
            self.tick_id = None
            self.last_frame_ms = None
        return active

    def _apply_wave(self):
        for _button, visual in self.app_visuals:
            point = visual.translate_coordinates(self.row, 0.0, 0.0)
            if point is None:
                continue
            x, y = point
            if self.edge == "left":
                visual.vertical = True
                centre = y + max(1.0, visual.get_height()) / 2.0
            else:
                visual.vertical = False
                centre = x + max(1.0, visual.get_width()) / 2.0
            mapped = self.wave.map_x(centre)
            visual.set_wave(mapped - centre, self.wave.scale(centre, max(1.0, visual.get_width())))
