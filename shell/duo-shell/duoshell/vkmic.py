"""The shell side of duo-vk-mic (the helper file sits beside
duoshell/): spawn it with a trusted Wayland connection (the session's
trust factory — an app cannot get one), write `down`/`up` lines to its
stdin while the bar's mic button toggles, and release when the typing
context goes away (the OSK hides, laptop mode opens, the shell exits).

A dead helper is retried once on the next toggle; if spawning fails at
all (no trust factory — the shell started by hand) `available` stays
False and the button greys out instead of promising a dead control.
"""

import os
import subprocess

from . import trust

EXE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "duo-vk-mic")


class VkMic:
    def __init__(self):
        self.proc = None
        self.held = False
        # No spawn ever succeeded: the button greys (no trust factory).
        self.failed = not os.access(EXE, os.X_OK)

    @property
    def available(self):
        return not self.failed

    def toggle(self):
        """The mic button: start holding Alt_R, or let it go."""
        if self.held:
            self.release()
        else:
            self.press()

    def press(self):
        if self.proc is None and not self._spawn():
            return
        self.held = self._say(b"down\n")

    def release(self):
        """Let the key go if we are holding it — idempotent, safe to call
        on every transition that ends the typing context."""
        if not self.held:
            return
        self.held = False
        self._say(b"up\n")

    def _spawn(self):
        from gi.repository import GLib  # gi is on the phone only

        try:
            fd = trust.wayland_fd()
        except OSError:
            self.failed = True
            return False
        try:
            proc = subprocess.Popen(
                [EXE], stdin=subprocess.PIPE, pass_fds=(fd,), env=trust.child_env(fd)
            )
        except OSError:
            self.failed = True
            return False
        finally:
            os.close(fd)
        self.proc = proc
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, proc.pid, self._died)
        return True

    def _died(self, _pid, _status):
        self.proc = None
        self.held = False

    def _say(self, line):
        """Write the command; a broken pipe means the helper went — retry
        once, then let the next toggle spawn a fresh one."""
        if self.proc is None:
            return False
        try:
            self.proc.stdin.write(line)
            self.proc.stdin.flush()
            return True
        except (BrokenPipeError, OSError):
            self.proc = None
            self.held = False
            return False


__all__ = ["VkMic"]
