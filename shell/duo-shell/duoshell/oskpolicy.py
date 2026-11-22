"""What the bar's keyboard button does (pure; tests/test_oskpolicy.py).

The button looks at the keyboard as it was just BEFORE the tap: shown on this
panel -> hide it; anything else -> show it here: the shell asks duo-wc to give
this panel the keyboard focus (`focus_output`; a touch on a status bar does
not move the keyboard since 2026-11-07), then the keyboard comes up where the
focus is. (Before that, the tap itself moved the focus, and the keyboard with
it, before the click handler ran: hence "before the tap".)
"""

# How far back "before the tap" is: longer than a tap and the keyboard's own
# reaction to the focus change, shorter than two deliberate taps.
SETTLE_S = 0.5


class History:
    """(time, visible, panel) of the on-screen keyboard, newest last."""

    def __init__(self, limit=32):
        self.items = []
        self.limit = limit

    def note(self, now, visible, panel):
        if self.items and self.items[-1][1:] == (visible, panel):
            return
        self.items.append((now, visible, panel))
        del self.items[: -self.limit]

    def at(self, when):
        """The state at time `when` (the oldest known if it is older)."""
        state = self.items[0] if self.items else (0.0, False, None)
        for item in self.items:
            if item[0] <= when:
                state = item
        return state[1], state[2]


def button_hides(history, now, panel):
    """True: the button on `panel` hides the keyboard; False: it shows it."""
    visible, where = history.at(now - SETTLE_S)
    return bool(visible) and where in (None, panel)


def drive(wanted, away, locked, laptop_on):
    """Whether the shell should hold the on-screen keyboard visible while
    the seat's input-method object is a real IME's (duo-wc `input_method`,
    DUO_WC_FEATURES "fcitx-im"). No `activate` event reaches the keyboard
    then, so the compositor's `osk_wanted` (a focused, enabled text field)
    drives its SetVisible — except when duo-wc put it away (a tap beside
    the field), the session is locked, or the laptop deck replaced it."""
    return bool(wanted) and not away and not locked and not laptop_on


def button_lit(visible, away, osk_output, panel, laptop_on):
    """Whether the keyboard button on `panel` is lit: the keyboard says
    `visible` and duo-wc shows it there (`osk_output`; None while the task
    overview is open: lit on every panel). Put away by duo-wc (`away`: a tap
    beside the field, or the keyboard's blink when it starts, held back) it
    is shown nowhere, though the keyboard says visible. In laptop mode the
    input deck, not the OSK, is the keyboard: `osk_output` is None too, and
    the button — greyed then — is never lit."""
    return bool(visible) and not away and not laptop_on and osk_output in (None, panel)


def tile(laptop_on, visible):
    """(sensitive, sub) for the quick menu's Keyboard tile and the bar's
    keyboard button: in laptop mode the input deck, not the on-screen
    keyboard, is the keyboard (spec 43.2), so the affordance greys and says
    why instead of promising an OSK it cannot summon."""
    if laptop_on:
        return False, "Laptop mode"
    return True, "Shown" if visible else "Hidden"


def mic_affordance(osk_here, laptop_on, voice_state, helper_ok, im="wowtype"):
    """(visible, sensitive, lit) for the bar's microphone button — the
    mobile OSK's and companion keyboard's entry to the same WowType path
    as the deck's Right Alt (spec 44.6; phosh-osk-stub carries no custom
    keys, so the affordance is a shell control, duo-vk-mic).

    It shows only where the OSK/companion keyboard is — outside laptop
    mode (the deck's own voice key and strip dot cover it there). An
    error (the voice path is broken), a helper that never spawned, or a
    focused field whose IM is not WowType (a password field's keyboard-*)
    greys it instead of offering a dead button; an active capture lights
    it. `im` defaults to WowType so callers without the field's IM keep
    the old behavior."""
    if laptop_on or not osk_here:
        return False, False, False
    if not helper_ok or voice_state == "error" or (im not in ("", "wowtype")):
        return True, False, False
    return True, True, voice_state == "listening"


def mic_releases(on, laptop_on, locked):
    """Whether the held helper key (duo-vk-mic's Alt_R) lets go.

    The hold only ever comes from an OSK surface — the deck's dictation
    is its real Alt_R key — so it ends when the watcher stops (`on`
    False: the OSK hid), and also when laptop mode or the lock screen
    replaces that OSK: `on` keeps watching for the deck's strip there,
    but the hold is over."""
    return (not on) or laptop_on or locked


def mic_presses(im):
    """Whether a mic-button tap may hold Alt_R: only while the focused
    field's IM is WowType. A password field's keyboard-* could never
    capture it — a press there would hold a dead key."""
    return im == "wowtype"


def accessory(osk_output, panel, osk_rect, out_h, margin_was):
    """(shown, margin_bottom) for the OSK's accessory strip on `panel`.

    Shown while duo-wc reports the keyboard there (`osk_output`: None
    while it is hidden, put away or the task overview is open — the
    strip follows the OSK exactly). `margin_bottom` parks the strip
    directly above the OSK's measured bounds (`osk_rect`, [x, y, w, h]
    in the output's logical frame). The frame the rect is missing — the
    keyboard's remap on a rotation — keeps `margin_was`, the last
    measured one; no rect ever and the strip stays hidden: never a
    guessed offset."""
    if osk_output != panel:
        return False, 0
    if osk_rect is not None:
        return True, max(0, out_h - osk_rect[1])
    return margin_was is not None, margin_was or 0
