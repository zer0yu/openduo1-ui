import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from duoshell import atriumblurproc  # noqa: E402


class BlurEffectTest(unittest.TestCase):
    def test_failed_helper_is_silent_fallback(self):
        effect = atriumblurproc.BlurEffect()
        effect.failed = True
        effect.send("DSI-2", 100, 53, 16, [(0, 0, 10, 1)], True)
        self.assertIsNone(effect.proc)

    def test_state_dedupes_identical_geometry(self):
        effect = atriumblurproc.BlurEffect()
        effect.failed = True
        effect.last = ("DSI-2", 1, 1, 0, ((0, 0, 1, 1),), True)
        effect.proc = mock.Mock()
        effect.send("DSI-2", 1, 1, 0, [(0, 0, 1, 1)], True)
        effect.proc.stdin.write.assert_not_called()

    def test_a_full_helper_pipe_drops_the_helper_without_blocking(self):
        effect = atriumblurproc.BlurEffect()
        proc = mock.Mock()
        proc.poll.return_value = None
        proc.stdin.fileno.return_value = 99
        effect.proc = proc
        with mock.patch("duoshell.atriumblurproc.os.write", side_effect=BlockingIOError):
            effect.send("DSI-2", 100, 53, 16, [(0, 0, 10, 1)], True)
        self.assertIsNone(effect.proc)
        proc.terminate.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
