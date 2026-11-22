"""The on-screen keyboard's accessory strip: one per panel, parked
directly above the OSK while it is up there.

A wlr-layer-shell surface on the top layer, anchored left, bottom and
right — above the keyboard's own layer, reconfigured (never recreated)
as the keyboard moves between panels or the panel rotates. Its
exclusive zone is its height over the OSK's measured bounds (duo-wc's
`osk_rect` — a real rect, no guessed offset or screen percentage), so
the window above ends at the strip: no key of the keyboard is covered
and the input method's candidate popup keeps the app's whole region to
place itself in. The strip takes no keyboard focus: a tap is a button
press, the text field keeps the keys.

What it shows (the approved mobile bar): the input method's mode, a
button to the other WowType mode, the OSK's microphone — the same
duo-vk-mic Alt_R path as the deck's voice key, not a second engine —
and a hide button. Landscape runs the compact height; the 26-key
QWERTY OSK below is untouched.
"""

from gi.repository import Gtk
from gi.repository import Gtk4LayerShell as LayerShell

from . import laptopmodel, oskpolicy, voicemodel
from .i18n import _

HEIGHT = 44  # portrait
HEIGHT_WIDE = 36  # landscape: compact padding, the touch targets stay


def _button(icon, label, callback):
    button = Gtk.Button()
    if icon:
        button.set_child(Gtk.Image.new_from_icon_name(icon))
    button.set_tooltip_text(label)
    button.update_property([Gtk.AccessibleProperty.LABEL], [label])
    button.set_focus_on_click(False)
    button.set_can_focus(False)
    button.connect("clicked", lambda _b: callback())
    return button


class AccessoryBar(Gtk.Window):
    def __init__(self, app, shell, monitor):
        super().__init__(application=app)
        self.shell = shell
        self.monitor = monitor
        self.add_css_class("duo-accessory")
        self.set_decorated(False)

        LayerShell.init_for_window(self)
        LayerShell.set_namespace(self, "duo-accessory")
        LayerShell.set_layer(self, LayerShell.Layer.TOP)
        LayerShell.set_monitor(self, monitor)
        for edge in (LayerShell.Edge.BOTTOM, LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT):
            LayerShell.set_anchor(self, edge, True)
        # -1 ("auto"): the strip is parked by its bottom margin in the
        # output's whole frame, not in the zone the exclusive surfaces
        # left — the OSK's own zone would put it one keyboard height too
        # high, and the surfaces' map order is not ours to rely on. It
        # reserves no space for itself; the OSK's zone already ends the
        # windows at the keyboard's top.
        LayerShell.set_exclusive_zone(self, -1)
        LayerShell.set_keyboard_mode(self, LayerShell.KeyboardMode.NONE)

        self.mode = Gtk.Label()
        self.mode.add_css_class("mode")
        self.mode.set_valign(Gtk.Align.CENTER)

        self.action = _button(None, _("Switch mode"), lambda: shell.toggle_im())
        self.action.add_css_class("mode-action")
        self.action_label = Gtk.Label()
        self.action.set_child(self.action_label)

        # The OSK's voice entry: a tap-to-toggle that holds Alt_R via
        # duo-vk-mic — the same WowType capture as the deck's Right Alt.
        self.mic = _button("audio-input-microphone-symbolic", _("Dictate"), shell.toggle_voice)
        self.mic.add_css_class("mic")

        self.hide_button = _button("go-down-symbolic", _("Hide keyboard"), shell.hide_keyboard)

        left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        left.set_valign(Gtk.Align.CENTER)
        left.append(self.mode)

        center = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        center.set_valign(Gtk.Align.CENTER)
        center.append(self.action)

        # The mic and the hide arrow are the two easy taps to confuse:
        # a real gap between their targets, not two flush 40px buttons.
        right = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        right.set_valign(Gtk.Align.CENTER)
        right.append(self.mic)
        right.append(self.hide_button)
        self.hide_button.set_margin_end(4)

        strip = Gtk.CenterBox()
        strip.set_start_widget(left)
        strip.set_center_widget(center)
        strip.set_end_widget(right)
        self.set_child(strip)

        self.height = 0
        self.margin = None

    def connector(self):
        return self.monitor.get_connector()

    def _place(self, height, margin):
        """Reconfigure the one surface: height for the panel's
        orientation, the measured margin over the OSK's bounds."""
        if height != self.height:
            self.height = height
            self.set_default_size(-1, height)
        if margin != self.margin:
            self.margin = margin
            LayerShell.set_margin(self, LayerShell.Edge.BOTTOM, margin)

    def update(self, st, locked):
        """Show a Shell state dict (main.Shell.status) — the strip while
        duo-wc reports the OSK on this panel, parked on its measured
        bounds; hidden while locked."""
        shown, margin = oskpolicy.accessory(
            st.get("osk_output"),
            self.connector(),
            st.get("osk_rect"),
            self.monitor.get_geometry().height,
            self.margin,
        )
        if shown and locked:
            shown, margin = False, self.margin
        if shown:
            geometry = self.monitor.get_geometry()
            self._place(HEIGHT_WIDE if geometry.width > geometry.height else HEIGHT, margin)
        if shown != self.get_visible():
            self.set_visible(shown)
        if not shown:
            return

        self.mode.set_label(voicemodel.accessory_mode(st.get("voice_im"), st.get("voice_mode")))
        action = voicemodel.accessory_action(st.get("voice_im"), st.get("voice_mode"))
        self.action_label.set_label(action)
        self.action.set_visible(bool(action))

        # The microphone is this panel's OSK voice entry: greyed when the
        # voice path is broken, lit while it captures.
        _shown, mic_ok, mic_lit = oskpolicy.mic_affordance(
            True,
            laptopmodel.summary(self.shell.wc_state) is not None,
            st.get("voice_state", ""),
            st.get("mic_ok", False),
            st.get("voice_im", ""),
        )
        self.mic.set_sensitive(mic_ok)
        if mic_lit:
            self.mic.add_css_class("on")
        else:
            self.mic.remove_css_class("on")
        if st.get("voice_state") == "error":
            # Translators: the greyed microphone button's hint; %s is why
            # the voice path cannot capture ("no microphone", ...).
            mic_tip = _("Dictate — %s") % (st.get("voice_reason") or _("voice is off"))
        else:
            mic_tip = _("Dictate")
        self.mic.set_tooltip_text(mic_tip)
        self.mic.update_property([Gtk.AccessibleProperty.LABEL], [mic_tip])
