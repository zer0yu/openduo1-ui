"""The voice input state the laptop deck's toolbar shows.

WowType, the fcitx5 engine, does not publish a status socket of its own,
but while the voice key is held it opens a PipeWire capture stream
(`alsa_capture.fcitx5`); `pactl subscribe` says when streams change and a
settled `pactl -f json list source-outputs` then answers whether fcitx5
captures — Listening. Ready is the voice engine being the input method in
force with its speech model downloaded; Transcribing and Error stay
inside WowType, there is no stable way to see them.

The strip's input-method control flips WowType's own language mode
(org.wowtype.Input1.Mode, 中/EN) — it never walks the fcitx5 engine list:
keyboard-us exists only for the fields fcitx5 keeps IMs out of.

The input method in force comes from fcitx5's Controller1.CurrentInputMethod
on the session bus — a method, not a property, so a slow poll while laptop
mode shows the strip (the whole watcher is off outside laptop mode).
The rules live in voicemodel.py.
"""

import json

from gi.repository import Gio, GLib

from . import voicemodel

SETTLE_MS = 300
RESTART_S = 2
POLL_MS = 2000

FCITX_NAME = "org.fcitx.Fcitx5"
FCITX_PATH = "/controller"
FCITX_IFACE = "org.fcitx.Fcitx.Controller1"

# WowType publishes its language mode itself (org.wowtype.Input1.Mode):
# the strip's "中/EN" half.
WOWTYPE_NAME = "org.wowtype.Input"
WOWTYPE_PATH = "/org/wowtype/Input"
WOWTYPE_IFACE = "org.wowtype.Input1"


class VoiceStatus:
    """Watches capture streams and polls the input method while `enabled`
    (laptop mode); `changed(im, state, reason)` fires on any change."""

    def __init__(self, changed):
        self.changed = changed
        self.im = ""
        self.mode = ""
        # What the strip last asked fcitx5/WowType for: without a focused
        # input context CurrentInputMethod reports "", so the cycle and
        # the label fall back to this.
        self.asking = None
        # The last poll had no focused input context: SetCurrentIM reaches
        # only a focused one, so a request made then is re-asked when the
        # first context appears.
        self.no_ic = True
        self.state = ""
        self.reason = ""
        self.mic = True
        self.live = False
        self.wow_up = True
        self.fcitx_ok = True
        self.bus = None
        self.proc = None
        self.stream = None
        self.enabled = False
        self.timer = None
        self.poll = None
        self.looking = False
        self.again = False

    def set_enabled(self, enabled):
        if enabled == self.enabled:
            return
        self.enabled = enabled
        if enabled:
            self._bus()
            self._subscribe()
            self.poll = GLib.timeout_add(POLL_MS, self._poll)
            self._poll()
        else:
            self._stop()
            self._report("", "", False)

    def _stop(self):
        for timer in (self.timer, self.poll):
            if timer is not None:
                GLib.source_remove(timer)
        self.timer = self.poll = None
        if self.proc is not None:
            self.proc.force_exit()
        self.proc = self.stream = None
        self.looking = self.again = False

    def _bus(self):
        if self.bus is None:
            try:
                self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            except GLib.Error:
                self.bus = None

    # -- the capture stream (Listening) ---------------------------------------------

    def _subscribe(self):
        if self.proc is not None:
            return
        try:
            self.proc = Gio.Subprocess.new(
                ["pactl", "subscribe"],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE,
            )
        except GLib.Error:
            self.proc = None
            GLib.timeout_add_seconds(RESTART_S, self._resubscribe)
            return
        self.stream = Gio.DataInputStream.new(self.proc.get_stdout_pipe())
        self.stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self._line)
        self._look()

    def _resubscribe(self):
        if self.enabled:
            self._subscribe()
        return False

    def _line(self, stream, res):
        try:
            line, _length = stream.read_line_finish_utf8(res)
        except GLib.Error:
            line = None
        if line is None:
            self.proc = self.stream = None
            if self.enabled:
                GLib.timeout_add_seconds(RESTART_S, self._resubscribe)
            return
        if "source" in line:
            self._schedule()
        if self.stream is not None:
            self.stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self._line)

    def _schedule(self):
        if self.looking:
            self.again = True
            return
        if self.timer is None:
            self.timer = GLib.timeout_add(SETTLE_MS, self._look)

    def _look(self):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None
        if self.looking:
            self.again = True
            return
        self.looking = True
        _run(["pactl", "-f", "json", "list", "source-outputs"], self._outputs)

    def _outputs(self, text):
        try:
            outputs = json.loads(text) if text else []
        except ValueError:
            outputs = []
        self.live = voicemodel.listening(outputs)
        if self.im == "wowtype":
            # Whether any microphone exists only matters while the voice
            # engine could be asked for one.
            _run(["pactl", "-f", "json", "list", "sources"], self._sources)
        else:
            self._finish_look(True)

    def _sources(self, text):
        try:
            sources = json.loads(text) if text else []
        except ValueError:
            sources = []
        self._finish_look(voicemodel.mic_present(sources))

    def _finish_look(self, mic):
        self.looking = False
        self.mic = mic
        if self.again:
            self.again = False
            self._look()
            return
        self._report(self.im, self.mode, self.live, wow_up=self.wow_up)

    # -- the input method (Ready) ----------------------------------------------------

    def _poll(self):
        if self.bus is not None:
            self.bus.call(
                FCITX_NAME,
                FCITX_PATH,
                FCITX_IFACE,
                "CurrentInputMethod",
                None,
                GLib.VariantType.new("(s)"),
                Gio.DBusCallFlags.NONE,
                2000,
                None,
                self._called,
            )
        else:
            self._report("", "", self.live)
        return self.enabled

    def _called(self, conn, res):
        try:
            im = conn.call_finish(res).unpack()[0] or ""
            self.fcitx_ok = True
        except GLib.Error:
            # fcitx5 itself unreachable: the strip must say so, not go blank.
            im = ""
            self.fcitx_ok = False
        was_no_ic = self.no_ic
        self.no_ic = self.fcitx_ok and not im
        if not im and self.fcitx_ok and self.asking is not None:
            # No focused input context: fcitx5 reports "", the IM the
            # strip last asked for is the best known state.
            self._report(self.asking[0], self.asking[1], self.live)
            return
        if im and was_no_ic and self.asking is not None and im != self.asking[0]:
            # A context just focused on another IM while the request
            # stood: ask again — SetCurrentIM applies to the focused
            # context, so the request made with none up never landed.
            self._set_mode(self.asking[1])
            return
        if im:
            self.asking = (im, "")
        if im == "wowtype":
            conn.call(
                WOWTYPE_NAME,
                WOWTYPE_PATH,
                WOWTYPE_IFACE,
                "Mode",
                None,
                GLib.VariantType.new("(s)"),
                Gio.DBusCallFlags.NONE,
                2000,
                None,
                self._mode_reply,
            )
        else:
            self.wow_up = True
            self._report(im, "", self.live)

    def _mode_reply(self, conn, res):
        try:
            mode = conn.call_finish(res).unpack()[0] or ""
            self.wow_up = True
        except GLib.Error:
            mode = ""
            self.wow_up = False
        self.asking = ("wowtype", mode)
        self._report("wowtype", mode, self.live, wow_up=self.wow_up)

    # -- the strip's IME button -------------------------------------------------------

    def cycle_im(self):
        """One tap on the strip's input-method cell: WowType 中 <-> EN
        (voicemodel.next_mode). The input method stays wowtype — only
        its Mode flips; the toggle never goes through keyboard-us."""
        self._bus()
        if self.bus is None:
            self.fcitx_ok = False
            self._report(self.im, self.mode, self.live)
            return
        self._set_mode(voicemodel.next_mode(self.mode))

    def _set_mode(self, mode):
        """Ask WowType for `mode` — and, while a focused context sits on
        another engine, fcitx5 for wowtype first: the tap's request, or
        the same request delivered late to a just-focused context."""
        self.asking = ("wowtype", mode)
        if not self.no_ic and self.im and self.im != "wowtype":
            self.bus.call(
                FCITX_NAME,
                FCITX_PATH,
                FCITX_IFACE,
                "SetCurrentIM",
                GLib.Variant("(s)", ("wowtype",)),
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
                self._im_set,
                mode,
            )
        else:
            self._wow_mode(mode)

    def _wow_mode(self, mode):
        self.bus.call(
            WOWTYPE_NAME,
            WOWTYPE_PATH,
            WOWTYPE_IFACE,
            "SetMode",
            GLib.Variant("(s)", (mode,)),
            GLib.VariantType.new("(s)"),
            Gio.DBusCallFlags.NONE,
            2000,
            None,
            self._mode_set,
        )

    def _im_set(self, conn, res, mode):
        try:
            conn.call_finish(res)
            self.fcitx_ok = True
        except GLib.Error:
            self.fcitx_ok = False
            self.asking = None
            self._report(self.im, self.mode, self.live)
            return
        if mode:
            self._wow_mode(mode)
        else:
            self._poll()

    def _mode_set(self, conn, res):
        try:
            conn.call_finish(res)
        except GLib.Error:
            self.wow_up = False
            self._report(self.im, self.mode, self.live, wow_up=False)
            return
        self._poll()

    def _report(self, im, mode, is_listening, wow_up=True):
        model = voicemodel.model_present(GLib.get_user_data_dir())
        state, reason = voicemodel.voice_state(
            im, is_listening, model, wow_up=wow_up, mic=self.mic, fcitx_ok=self.fcitx_ok
        )
        if im != self.im or mode != self.mode or state != self.state or reason != self.reason:
            self.im, self.mode, self.state, self.reason = im, mode, state, reason
            self.changed(im, state, reason)


def _run(argv, done):
    """argv's stdout to done(text or None), without blocking."""
    try:
        proc = Gio.Subprocess.new(
            argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE
        )
    except GLib.Error:
        done(None)
        return

    def finish(p, res):
        try:
            _ok, out, _err = p.communicate_utf8_finish(res)
        except GLib.Error:
            out = None
        done(out if p.get_successful() else None)

    proc.communicate_utf8_async(None, None, finish)


__all__ = ["VoiceStatus"]
