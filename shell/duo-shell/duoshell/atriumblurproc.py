"""Shell-side process management for the Atrium blur helper. No GTK."""

import json
import os
import subprocess
import time

from . import trust

EXE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "duo-atrium-blur")


class BlurEffect:
    """A best-effort trusted helper; failure leaves the Frosted fallback."""

    def __init__(self):
        self.proc = None
        self.failed = not os.access(EXE, os.X_OK)
        self.last = None
        self.retry_after = 0.0

    def send(self, output, width, height, margin, rects, visible, edge="bottom"):
        state = (output, width, height, margin, tuple(rects), bool(visible), edge)
        if state == self.last and self.proc is not None:
            return
        self.last = state
        if self.failed or time.monotonic() < self.retry_after:
            return
        if self.proc is not None and self.proc.poll() is not None:
            self.proc = None
        if self.proc is None and not self._spawn():
            return
        line = (
            json.dumps(
                {
                    "output": output,
                    "width": width,
                    "height": height,
                    "margin": margin,
                    "rects": ";".join("%d,%d,%d,%d" % r for r in rects),
                    "visible": bool(visible),
                    "edge": edge,
                },
                separators=(",", ":"),
            ).encode()
            + b"\n"
        )
        try:
            written = os.write(self.proc.stdin.fileno(), line)
        except (BlockingIOError, BrokenPipeError, OSError):
            self._drop_helper()
            return
        if written != len(line):
            self._drop_helper()

    def stop(self):
        self.last = None
        if self.proc is None:
            return
        try:
            self.proc.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        self.proc = None

    def _spawn(self):
        from gi.repository import GLib  # gi is on the phone only

        try:
            fd = trust.wayland_fd()
        except OSError:
            self.failed = True
            return False
        try:
            self.proc = subprocess.Popen(
                [EXE], stdin=subprocess.PIPE, bufsize=0, pass_fds=(fd,), env=trust.child_env(fd)
            )
            os.set_blocking(self.proc.stdin.fileno(), False)
        except OSError:
            self.failed = True
            return False
        finally:
            os.close(fd)
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, self.proc.pid, self._died)
        return True

    def _drop_helper(self):
        """Stop using a wedged helper rather than blocking the shell's main loop."""
        proc = self.proc
        self.proc = None
        self.retry_after = time.monotonic() + 5.0
        if proc is None:
            return
        try:
            proc.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        try:
            proc.terminate()
        except (ProcessLookupError, OSError):
            pass

    def _died(self, _pid, _status):
        self.proc = None


__all__ = ["BlurEffect"]
