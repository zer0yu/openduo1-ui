"""The App Hub's tab strip: the explicit Running | All Apps switch.

One small layer-shell overlay window, top-centre of the hub's panel, shown
while the hub is open in either view. The touch-ux contract: the two views
are one overlay with an explicit active tab - never two competing
launchers, never silently one when the other was asked for. Tapping a tab
switches the view; the strip itself is the visible proof of which view is
active.
"""

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

from . import apphubmodel  # noqa: E402
from .i18n import _  # noqa: E402

TOP_MARGIN = 52  # below the status bar (48) with a small gap


class HubTabs(Gtk.Window):
    def __init__(self, app, switch):
        """`switch(view)` is the shell's hub_open."""
        super().__init__(application=app)
        self.output = None
        self.view = None
        self.add_css_class("duo-hubtabs")
        self.set_decorated(False)
        LayerShell.init_for_window(self)
        LayerShell.set_namespace(self, "duo-hubtabs")
        LayerShell.set_layer(self, LayerShell.Layer.OVERLAY)
        LayerShell.set_anchor(self, LayerShell.Edge.TOP, True)
        LayerShell.set_margin(self, LayerShell.Edge.TOP, TOP_MARGIN)
        LayerShell.set_keyboard_mode(self, LayerShell.KeyboardMode.NONE)
        LayerShell.set_exclusive_zone(self, -1)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        box.add_css_class("hubtabs-box")
        self.buttons = {}
        for view, label in (
            (apphubmodel.RUNNING, _("Running")),
            (apphubmodel.ALL_APPS, _("All apps")),
        ):
            button = Gtk.Button(label=label)
            button.add_css_class("hubtab")
            button.set_can_focus(False)
            button.connect("clicked", lambda _b, v=view: switch(v))
            box.append(button)
            self.buttons[view] = button
        self.set_child(box)

    def sync(self, monitor_named, output, view):
        """Show on `output` with `view` lit; output or view None hides."""
        if output is None or view is None:
            if self.get_visible():
                self.set_visible(False)
            self.output = None
            self.view = None
            return
        for v, button in self.buttons.items():
            if v == view:
                button.add_css_class("on")
            else:
                button.remove_css_class("on")
        if output == self.output and view == self.view and self.get_visible():
            return
        monitor = monitor_named(output)
        if monitor is None:
            return
        self.output = output
        self.view = view
        LayerShell.set_monitor(self, monitor)
        if not self.get_visible():
            self.present()
