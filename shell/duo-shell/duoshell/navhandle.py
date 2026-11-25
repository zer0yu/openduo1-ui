"""The one global navigation handle (the placement rules: navhandlemodel.py).

A bottom-centred pill on the posture-safe primary panel, in the prototype's
geometry (prototype/index.html .nav-button/.nav-pill): a 160x52 logical px
hit area - the contract's 48-56 px target height - with a small 72x6 px
pill inside (the hit region is large, the visual small). A tap toggles
duo-wc's task overview (the Running view). The bottom edge's swipes are
duo-wc's before they are this surface's: a swipe up never reaches the pill,
a tap that was not a swipe falls through to it.

There is exactly one instance; it moves between the panels' monitors as the
placement model says (one object, never two copies).
"""

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

WIDTH = 160
HEIGHT = 52
BOTTOM_MARGIN = 2


def log(*args):
    print("duo-shell:", *args, flush=True)


class NavHandle(Gtk.Window):
    """The pill's window. `tapped()` is the overview toggle."""

    def __init__(self, app, tapped):
        super().__init__(application=app)
        self.output = None
        self.add_css_class("duo-navhandle")
        self.set_decorated(False)
        LayerShell.init_for_window(self)
        LayerShell.set_namespace(self, "duo-navhandle")
        LayerShell.set_layer(self, LayerShell.Layer.OVERLAY)
        # Anchored at the bottom only: centred across the panel.
        LayerShell.set_anchor(self, LayerShell.Edge.BOTTOM, True)
        LayerShell.set_margin(self, LayerShell.Edge.BOTTOM, BOTTOM_MARGIN)
        LayerShell.set_keyboard_mode(self, LayerShell.KeyboardMode.NONE)
        LayerShell.set_exclusive_zone(self, -1)
        button = Gtk.Button()
        button.add_css_class("navhandle-button")
        button.set_size_request(WIDTH, HEIGHT)
        pill = Gtk.Box()
        pill.add_css_class("navhandle-pill")
        pill.set_size_request(72, 6)
        pill.set_valign(Gtk.Align.CENTER)
        pill.set_halign(Gtk.Align.CENTER)
        pill.set_sensitive(False)
        button.set_child(pill)
        button.connect("clicked", lambda *_args: tapped())
        self.set_child(button)

    def place(self, monitor_named, output):
        """Show on `output`'s monitor; None hides. A move is a monitor change
        of the same object, never a second instance."""
        if output is None:
            if self.output is not None or self.get_visible():
                self.output = None
                self.set_visible(False)
            return
        if output == self.output and self.get_visible():
            return
        monitor = monitor_named(output)
        if monitor is None:
            return
        self.output = output
        LayerShell.set_monitor(self, monitor)
        if not self.get_visible():
            self.present()
