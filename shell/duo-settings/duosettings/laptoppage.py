"""Settings > Laptop mode: one screen a desktop (windows that float, a
taskbar, a pointer), the other a keyboard and a touchpad. duo-wc does it
(compositor/duo-wc README "Laptop mode"); this page switches it through the
helper (`duo-settings-helper laptop ...`, duo-wc's admin socket) and reads
duo-wc's state for what is on now. duo-wc keeps the two settings itself."""

from gi.repository import Adw, Gtk

from . import keyboard, system, voice
from .main import Page, _, combo_row, run_async, select_quietly, set_quietly, switch_row

PANELS = (("DSI-1", _("Left")), ("DSI-2", _("Right")))
DECKS = (("full", _("Keyboard only")), ("touchpad", _("Keyboard + touchpad")))
LAYOUTS = (
    ("auto", _("Automatic")),
    ("dual_display", _("Two desktops")),
    ("input_deck", _("Input deck")),
)


class LaptopPage(Page):
    icon = "computer-symbolic"
    title = _("Laptop mode")

    def build(self):
        g = self.group(
            None,
            _(
                "One screen becomes a desktop: windows you can move, resize and put side by side, a "
                "taskbar and a pointer, and it stays a touch screen. The other screen becomes a "
                "keyboard with a touchpad. Hold the keyboard key at its top right to leave."
            ),
        )
        self.on = switch_row(_("Laptop mode"), on_toggle=self.toggle)
        g.add(self.on)
        g = self.group(_("Automatically"))
        self.auto = switch_row(
            _("Turn on in the laptop posture"),
            _(
                "One half lying flat, the other standing up. It turns off again when the phone "
                "leaves that posture"
            ),
            on_toggle=lambda on: self.helper(
                ["auto", "on" if on else "off"], _("Could not save the setting")
            ),
        )
        g.add(self.auto)
        g = self.group(
            _("Keyboard screen"),
            _(
                "Turned sideways like a laptop, the keyboard is always on the lower screen. "
                "Held upright, it goes here:"
            ),
        )
        row = Adw.PreferencesRow()
        row.set_activatable(False)
        box = Gtk.Box(
            spacing=6, homogeneous=True, margin_top=8, margin_bottom=8, margin_start=8, margin_end=8
        )
        self.panel_buttons = {}
        self._quiet = False
        first = None
        for key, label in PANELS:
            b = Gtk.ToggleButton(label=label)
            b.set_size_request(-1, 48)
            if first:
                b.set_group(first)
            first = first or b
            b.connect(
                "toggled",
                lambda btn, k=key: (
                    btn.get_active()
                    and not self._quiet
                    and self.helper(["keys", k], _("Could not save the setting"))
                ),
            )
            box.append(b)
            self.panel_buttons[key] = b
        row.set_child(box)
        g.add(row)
        # The input deck: a duo-wc new enough reports it (this group is for
        # it only; an older one keeps its keys-over-touchpad always).
        self.deck_group = self.group(
            _("Input deck"),
            _(
                "The keyboard screen either is all keyboard, or keeps the touchpad under the "
                "keys. A keyboard you connect turns the deck off (the screen is a normal "
                "workspace); a mouse or a touchpad you connect keeps the virtual one folded."
            ),
        )
        row = Adw.PreferencesRow()
        row.set_activatable(False)
        box = Gtk.Box(
            spacing=6, homogeneous=True, margin_top=8, margin_bottom=8, margin_start=8, margin_end=8
        )
        self.deck_buttons = {}
        first = None
        for key, label in DECKS:
            b = Gtk.ToggleButton(label=label)
            b.set_size_request(-1, 48)
            if first:
                b.set_group(first)
            first = first or b
            b.connect(
                "toggled",
                lambda btn, k=key: (
                    btn.get_active()
                    and not self._quiet
                    and self.helper(["deck", k], _("Could not save the setting"))
                ),
            )
            box.append(b)
            self.deck_buttons[key] = b
        row.set_child(box)
        self.deck_group.add(row)
        # The screen layout: what the keyboard screen is — a duo-wc new
        # enough reports the preference (`layout_pref`); an older one has
        # the deck only, so the group hides.
        self.screen_layout_group = self.group(
            _("Screen layout"),
            _(
                "Automatic turns the keyboard screen into a normal desktop while a keyboard "
                "you can type on is connected, and back to the input deck when it goes — "
                "unsure stays a deck so a way to type is never lost. A mouse alone keeps "
                "the deck (it folds only its duplicate touchpad). Forced either way stays."
            ),
        )
        row = Adw.PreferencesRow()
        row.set_activatable(False)
        box = Gtk.Box(
            spacing=6, homogeneous=True, margin_top=8, margin_bottom=8, margin_start=8, margin_end=8
        )
        self.layout_buttons = {}
        first = None
        for key, label in LAYOUTS:
            b = Gtk.ToggleButton(label=label)
            b.set_size_request(-1, 48)
            if first:
                b.set_group(first)
            first = first or b
            b.connect(
                "toggled",
                lambda btn, k=key: (
                    btn.get_active()
                    and not self._quiet
                    and self.helper(["layout", k], _("Could not save the setting"))
                ),
            )
            box.append(b)
            self.layout_buttons[key] = b
        row.set_child(box)
        self.screen_layout_group.add(row)
        self.now = Adw.ActionRow(title=_("Now"))
        g.add(self.now)
        # The deck's keys (spec's Keyboard section): the XKB group in
        # force is a real switch (duo-wc's set_keyboard); the feel rows
        # describe the deck's real behavior — the highlight is always on
        # and the da7280's trigger path is not built yet, so no fake
        # switches.
        g = self.group(_("Keyboard"))
        self.layout = combo_row(
            _("Layout"),
            [""],
            on_select=self.pick_layout,
            subtitle=_("In force on the deck and on a keyboard you connect"),
        )
        g.add(self.layout)
        row = Adw.ActionRow(title=_("Key feedback"), use_markup=False)
        row.set_subtitle(_("Pressed keys highlight"))
        row.add_suffix(Gtk.Label(label=_("On"), valign=Gtk.Align.CENTER))
        g.add(row)
        self.haptic = switch_row(
            _("Haptic feedback"),
            _("A vibration on each key press — the haptics driver's trigger path is not built"),
        )
        self.haptic.set_sensitive(False)
        g.add(self.haptic)
        # Voice input (the wireframe's section): the voice path's facts —
        # the key, the service's live state, the microphone it takes.
        g = self.group(
            _("Voice input"),
            _(
                "WowType's dictation through Fcitx5: hold the voice key, or the on-screen "
                "keyboard's microphone, to speak."
            ),
        )
        row = Adw.ActionRow(title=_("Voice key"), use_markup=False)
        row.set_subtitle(_("Hold to dictate; release to transcribe"))
        row.add_suffix(Gtk.Label(label=_("Right Alt"), valign=Gtk.Align.CENTER))
        g.add(row)
        self.voice_row = Adw.ActionRow(title=_("WowType"), use_markup=False)
        self.voice_value = Gtk.Label(valign=Gtk.Align.CENTER)
        self.voice_row.add_suffix(self.voice_value)
        g.add(self.voice_row)
        self.mic = combo_row(
            _("Microphone"),
            [""],
            on_select=self.pick_mic,
            subtitle=_("The source WowType captures"),
        )
        g.add(self.mic)
        self.mic_names = []
        self.layout_names = []

    def shown(self):
        self.every(2, self.refresh)

    def refresh(self):
        st = system.wc_state()
        lt = st.get("laptop") or {}
        set_quietly(self.on, bool(lt.get("on")))
        set_quietly(self.auto, bool(lt.get("auto")))
        self._quiet = True
        self.panel_buttons.get(lt.get("keys_pref"), self.panel_buttons["DSI-2"]).set_active(True)
        # No "deck" in the state: an older duo-wc, its deck is fixed.
        deck = lt.get("deck")
        self.deck_group.set_visible(deck is not None)
        self.deck_buttons.get(deck, self.deck_buttons["full"]).set_active(True)
        # The screen layout: a duo-wc new enough names the preference.
        pref = lt.get("layout_pref")
        self.screen_layout_group.set_visible(pref is not None)
        self.layout_buttons.get(pref, self.layout_buttons["auto"]).set_active(True)
        self._quiet = False
        # The layout combo follows duo-wc's list and its group in force; one
        # layout has nothing to switch, so the combo is not shown then.
        kbd = st.get("keyboard") or {}
        entries = kbd.get("layouts") or []
        self.layout_names = [e.get("layout", "") for e in entries]
        labels = [keyboard.name(e.get("layout", ""), e.get("variant", "")) for e in entries]
        self.layout._quiet = True
        self.layout.set_model(Gtk.StringList.new(labels or [""]))
        self.layout._quiet = False
        self.layout.set_visible(len(labels) > 1)
        select_quietly(self.layout, int(kbd.get("active") or 0))
        # The voice rows' live state: the same signals the deck's strip
        # reads (voicestatus.py — it says why these are the observable ones).
        state, mode = voice.status(
            system.bus_name_owned("org.fcitx.Fcitx5"),
            system.bus_name_owned("org.wowtype.Input"),
            system.wowtype_mode(),
            system.capturing(),
        )
        self.voice_value.set_label(
            {
                "listening": _("Listening"),
                "ready": _("Ready"),
                "off": _("Not running"),
            }[state]
            + (" · " + mode if mode else "")
        )
        # The microphone list from PipeWire; hidden when there are no real
        # sources to pick between.
        labels, self.mic_names, selected = voice.source_names(
            system.sources(), system.default_source()
        )
        self.mic.set_visible(bool(labels))
        self.mic._quiet = True
        self.mic.set_model(Gtk.StringList.new(labels or [""]))
        self.mic._quiet = False
        select_quietly(self.mic, selected)
        if lt.get("on"):
            effective = lt.get("effective") or (
                "dual_display" if lt.get("deck_suspended") else "virtual_input"
            )
            if effective == "dual_display":
                if lt.get("keyboard") == "present":
                    self.now.set_subtitle(_("A keyboard is connected: two desktops"))
                else:
                    self.now.set_subtitle(_("Two desktops (forced: no keyboard connected)"))
            else:
                self.now.set_subtitle(
                    _("Desktop on the left screen, keyboard on the right")
                    if lt.get("desk") == "DSI-1"
                    else _("Desktop on the right screen, keyboard on the left")
                )
        elif not lt:
            self.now.set_subtitle(_("This display server has no laptop mode"))
        else:
            self.now.set_subtitle(_("Off"))

    def toggle(self, on):
        self.helper(
            ["on" if on else "off"],
            _("Laptop mode needs both screens in use")
            if on
            else _("Could not turn laptop mode off"),
        )

    def pick_layout(self, index):
        """The Layout combo: the seat's XKB group in force (duo-wc's
        set_keyboard — privileged, through the helper)."""
        if index >= len(self.layout_names):
            return

        def done(ok, _o):
            if not ok:
                self.toast(_("Could not switch the layout"))
            self.refresh()

        run_async(
            ["sudo", "-n", system.HELPER, "keyboard", "layout", self.layout_names[index]],
            done,
        )

    def pick_mic(self, index):
        """The Microphone combo: PipeWire's default source (what WowType's
        capture lands on)."""
        if index >= len(self.mic_names):
            return
        if not system.set_default_source(self.mic_names[index]):
            self.toast(_("Could not set the microphone"))
        self.refresh()

    def helper(self, args, failed):
        def done(ok, _o):
            if not ok:
                self.toast(failed)
            self.refresh()

        run_async(["sudo", "-n", system.HELPER, "laptop"] + args, done)
