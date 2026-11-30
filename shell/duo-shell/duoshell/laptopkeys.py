"""The labels on laptop mode's keyboard panel.

duo-wc draws the key caps and the touchpad on the keyboard panel and takes
every touch there (laptopmodel); this see-through surface, the only one
duo-wc shows on that panel (namespace `duo-laptop-keys`), puts each key's
label on its cap. Its input region is empty: the keys are duo-wc's.
"""

import gi

gi.require_foreign("cairo")  # python3-gi-cairo: Gdk.Surface.set_input_region

import math  # noqa: E402

import cairo  # noqa: E402
from gi.repository import Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

from . import laptopmodel  # noqa: E402

NAMESPACE = "duo-laptop-keys"

# V3.1 graphite keycap labels: primary legends near-white, secondary
# legends muted; the strip's controls use restrained steel blue. The
# microphone label is white on the coral key.
MAIN = (0.933, 0.941, 0.957)  # #eef0f4
CORNER = (0.537, 0.561, 0.612)  # #898f9c
ACCENT = (0.80, 0.88, 1.0)
COLOURS = {
    "menu": ACCENT,
    "menu-active": (1.0, 1.0, 1.0),
    "menu-add": CORNER,
    "voice": (1.0, 1.0, 1.0),
    "deck": ACCENT,
    "deck-active": MAIN,
    "deck-inactive": CORNER,
    "reset": MAIN,
    "strip-im": MAIN,
    "voice-ready": CORNER,
    "voice-live": (0.98, 0.30, 0.24),
    "voice-error": (0.98, 0.64, 0.22),
}


def _rounded_rectangle(ctx, x, y, w, h, radius):
    radius = min(radius, w / 2, h / 2)
    ctx.new_sub_path()
    ctx.arc(x + w - radius, y + radius, radius, -math.pi / 2, 0)
    ctx.arc(x + w - radius, y + h - radius, radius, 0, math.pi / 2)
    ctx.arc(x + radius, y + h - radius, radius, math.pi / 2, math.pi)
    ctx.arc(x + radius, y + radius, radius, math.pi, math.pi * 1.5)
    ctx.close_path()


def _draw_microphone(ctx, label):
    u = min(label.w, label.h)
    cx, cy = label.x + label.w / 2, label.y + label.h / 2
    ctx.set_source_rgb(*COLOURS.get(label.kind, COLOURS["voice"]))
    _rounded_rectangle(ctx, cx - u * 0.12, cy - u * 0.25, u * 0.24, u * 0.42, u * 0.12)
    ctx.fill()
    ctx.set_line_width(max(1.4, u * 0.055))
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.arc(cx, cy + u * 0.01, u * 0.25, 0, math.pi)
    ctx.stroke()
    ctx.move_to(cx, cy + u * 0.26)
    ctx.line_to(cx, cy + u * 0.39)
    ctx.move_to(cx - u * 0.14, cy + u * 0.39)
    ctx.line_to(cx + u * 0.14, cy + u * 0.39)
    ctx.stroke()


def _draw_speaker(ctx, label, high):
    u = min(label.w, label.h)
    cx, cy = label.x + label.w / 2, label.y + label.h / 2
    ctx.set_source_rgb(*COLOURS.get(label.kind, MAIN))
    ctx.move_to(cx - u * 0.32, cy - u * 0.12)
    ctx.line_to(cx - u * 0.17, cy - u * 0.12)
    ctx.line_to(cx + u * 0.04, cy - u * 0.30)
    ctx.line_to(cx + u * 0.04, cy + u * 0.30)
    ctx.line_to(cx - u * 0.17, cy + u * 0.12)
    ctx.line_to(cx - u * 0.32, cy + u * 0.12)
    ctx.close_path()
    ctx.fill()
    ctx.set_line_width(max(1.3, u * 0.055))
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.arc(cx + u * 0.04, cy, u * 0.18, -0.72, 0.72)
    ctx.stroke()
    if high:
        ctx.arc(cx + u * 0.04, cy, u * 0.30, -0.72, 0.72)
        ctx.stroke()


def draw_icon(ctx, label):
    """Draw a key's vector icon; whether the key has one."""
    if label.key_id == "voice":
        _draw_microphone(ctx, label)
        return True
    if label.key_id in ("vol_down", "vol_up"):
        _draw_speaker(ctx, label, label.key_id == "vol_up")
        return True
    return False


class LaptopKeys(Gtk.Window):
    def __init__(self, app, monitor):
        super().__init__(application=app)
        self.monitor = monitor
        self.labels = []
        self.shown = None
        self.add_css_class("duo-laptop-keys")
        self.set_decorated(False)
        LayerShell.init_for_window(self)
        LayerShell.set_namespace(self, NAMESPACE)
        LayerShell.set_layer(self, LayerShell.Layer.OVERLAY)
        LayerShell.set_monitor(self, monitor)
        for edge in (
            LayerShell.Edge.TOP,
            LayerShell.Edge.BOTTOM,
            LayerShell.Edge.LEFT,
            LayerShell.Edge.RIGHT,
        ):
            LayerShell.set_anchor(self, edge, True)
        # The whole panel, in its own frame (the caps are given in it).
        LayerShell.set_exclusive_zone(self, -1)
        LayerShell.set_keyboard_mode(self, LayerShell.KeyboardMode.NONE)
        self.connect("realize", self._see_through)
        self.area = Gtk.DrawingArea()
        self.area.set_hexpand(True)
        self.area.set_vexpand(True)
        self.area.set_can_target(False)
        self.area.set_draw_func(self._draw)
        self.set_child(self.area)

    def _see_through(self, *_args):
        surface = self.get_surface()
        if surface is not None:
            surface.set_input_region(cairo.Region())

    def show_labels(self, state, strip=("", "")):
        sig = (laptopmodel.signature(state), strip)
        if sig == self.shown and self.get_visible():
            return
        self.shown = sig
        self.labels = (
            laptopmodel.labels(state)
            + laptopmodel.menu_labels(state)
            + laptopmodel.strip_labels(state, *strip[:2])
        )
        # The voice key cap shares the strip dot's live state.
        if len(strip) > 1 and strip[1] in ("listening", "error"):
            mark = "voice-live" if strip[1] == "listening" else "voice-error"
            for label in self.labels:
                if label.kind == "voice":
                    label.kind = mark
        self.area.queue_draw()
        self.present()

    def hide_labels(self):
        self.shown = None
        self.labels = []
        if self.get_visible():
            self.set_visible(False)

    def _draw(self, _area, ctx, _w, _h):
        from gi.repository import Pango, PangoCairo

        ctx.set_operator(cairo.OPERATOR_SOURCE)
        ctx.set_source_rgba(0, 0, 0, 0)
        ctx.paint()
        ctx.set_operator(cairo.OPERATOR_OVER)

        def layout_of(text, px, bold=True):
            layout = PangoCairo.create_layout(ctx)
            font = Pango.FontDescription.from_string("Cantarell Bold" if bold else "Cantarell")
            font.set_absolute_size(max(6, px) * Pango.SCALE)
            layout.set_font_description(font)
            layout.set_text(text, -1)
            return layout

        for label in self.labels:
            icon = draw_icon(ctx, label)
            if label.main and not icon:
                px = label.h * label.size
                layout = layout_of(label.main, px)
                _ink, logical = layout.get_pixel_extents()
                # Words never wider than the cap.
                room = label.w - 8
                if logical.width > room > 0:
                    layout = layout_of(label.main, px * room / logical.width)
                    _ink, logical = layout.get_pixel_extents()
                ctx.set_source_rgb(*COLOURS.get(label.kind, MAIN))
                # V3's macOS-like modifier legends sit at the lower outer
                # corner; character and centre labels remain centred.
                left = {"esc", "tab", "capslock", "shift_l"}
                right = {"delete", "backspace", "enter", "shift_r"}
                if label.key_id in left and len(label.main) > 1:
                    tx = label.x + 5
                    ty = label.y + label.h - logical.height - 3
                elif label.key_id in right and len(label.main) > 1:
                    tx = label.x + label.w - logical.width - 5
                    ty = label.y + label.h - logical.height - 3
                else:
                    tx = label.x + (label.w - logical.width) / 2
                    ty = label.y + (label.h - logical.height) / 2
                ctx.move_to(tx, ty)
                PangoCairo.show_layout(ctx, layout)
            if label.corner:
                ctx.set_source_rgb(*COLOURS.get(label.kind, CORNER))
                if label.key_id == "voice" and label.corner == "●":
                    ctx.arc(label.x + 7, label.y + 7, 2.5, 0, math.pi * 2)
                    ctx.fill()
                else:
                    layout = layout_of(label.corner, label.h * 0.24, bold=False)
                    ctx.move_to(label.x + 4, label.y + 1)
                    PangoCairo.show_layout(ctx, layout)
            if label.third:
                # What AltGr types: small at the bottom right.
                layout = layout_of(label.third, label.h * 0.24, bold=False)
                _ink, logical = layout.get_pixel_extents()
                ctx.set_source_rgb(*ACCENT)
                ctx.move_to(
                    label.x + label.w - logical.width - 4, label.y + label.h - logical.height - 1
                )
                PangoCairo.show_layout(ctx, layout)


def sync(shell, state, make, strip=("", "")):
    """Show the labels on laptop mode's keyboard panel, hide them
    elsewhere. `make(name)` gives a panel's LaptopKeys (made when first
    needed); `strip` is (the input method's name, the voice state) for
    the toolbar's cells."""
    keys = laptopmodel.keys_panel(state)
    for name, surface in list(shell.laptop_keys.items()):
        if name != keys:
            surface.hide_labels()
    if keys:
        surface = make(keys)
        if surface is not None:
            surface.show_labels(state, strip)


__all__ = ["LaptopKeys", "sync", "draw_icon", "NAMESPACE"]
