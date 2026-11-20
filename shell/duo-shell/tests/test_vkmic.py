"""vkmic.VkMic: the shell side of duo-vk-mic — spawn on a trusted socket,
`down`/`up` on stdin, release idempotent, a dead helper retried on the
next toggle. The helper binary itself is device-tested (it wants
duo-wc's virtual-keyboard global)."""

import io
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# vkmic's _spawn imports GLib lazily (the phone has gi; the host does not).
sys.modules["gi.repository"] = types.SimpleNamespace(
    GLib=types.SimpleNamespace(child_watch_add=lambda *_a: 0, PRIORITY_DEFAULT=0)
)

from duoshell import vkmic  # noqa: E402


class FakeProc:
    def __init__(self):
        self.stdin = io.BytesIO()
        self.pid = 4321


class Spawned(unittest.TestCase):
    """A VkMic whose trust factory and Popen are faked."""

    def setUp(self):
        self.procs = []
        self.ways = []  # the trust fds the helper would have got
        pipes = []

        def wayland_fd():
            rd, wr = os.pipe()
            pipes.append((rd, wr))
            self.ways.append(rd)
            return rd

        def popen(argv, stdin=None, pass_fds=(), env=None):
            proc = FakeProc()
            proc.argv = argv
            proc.pass_fds = tuple(pass_fds)
            proc.env = env
            self.procs.append(proc)
            return proc

        self._pipes = pipes
        self.patches = [
            mock.patch.object(vkmic.trust, "wayland_fd", side_effect=wayland_fd),
            mock.patch.object(
                vkmic.trust, "child_env", side_effect=lambda fd: {"WAYLAND_SOCKET": str(fd)}
            ),
            mock.patch.object(vkmic.subprocess, "Popen", side_effect=popen),
        ]
        for p in self.patches:
            p.start()
        self.mic = vkmic.VkMic()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        for rd, wr in self._pipes:
            for fd in (rd, wr):
                try:
                    os.close(fd)
                except OSError:
                    pass

    def test_the_button_toggle_holds_and_releases(self):
        self.mic.toggle()
        self.assertTrue(self.mic.held)
        self.assertEqual(self.procs[0].stdin.getvalue(), b"down\n")
        self.mic.toggle()
        self.assertFalse(self.mic.held)
        self.assertEqual(self.procs[0].stdin.getvalue(), b"down\nup\n")

    def test_the_child_gets_the_trusted_socket_not_the_factory(self):
        self.mic.press()
        proc = self.procs[0]
        self.assertEqual(proc.argv, [vkmic.EXE])
        self.assertEqual(proc.pass_fds, (self.ways[0],))
        self.assertEqual(proc.env["WAYLAND_SOCKET"], str(self.ways[0]))

    def test_release_without_a_hold_sends_nothing(self):
        self.mic.release()
        self.assertEqual(self.procs, [])

    def test_a_dead_helper_is_respawned_on_the_next_press(self):
        class Gone:
            def write(self, _bytes):
                raise BrokenPipeError("the helper is gone")

            def flush(self):
                raise BrokenPipeError("the helper is gone")

        self.mic.press()
        self.procs[0].stdin = Gone()  # the pipe is gone with the process
        self.mic.release()  # _say breaks -> proc forgotten
        self.assertIsNone(self.mic.proc)
        self.mic.press()
        self.assertEqual(len(self.procs), 2)
        self.assertEqual(self.procs[1].stdin.getvalue(), b"down\n")

    def test_the_child_watch_drops_the_hold(self):
        self.mic.press()
        self.mic._died(self.procs[0].pid, 0)
        self.assertIsNone(self.mic.proc)
        self.assertFalse(self.mic.held)


class NoFactory(unittest.TestCase):
    """No trust factory (the shell started by hand): the button greys."""

    def test_spawning_fails_and_stays_failed(self):
        with mock.patch.object(vkmic.trust, "wayland_fd", side_effect=OSError("no trust factory")):
            mic = vkmic.VkMic()
            mic.press()
            self.assertFalse(mic.held)
            self.assertFalse(mic.available)
            mic.press()  # not retried: the factory does not appear later
            self.assertFalse(mic.held)


if __name__ == "__main__":
    unittest.main()
