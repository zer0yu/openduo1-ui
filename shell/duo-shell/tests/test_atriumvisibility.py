import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from duoshell import atriumvisibility as av  # noqa: E402


class VisibilityTest(unittest.TestCase):
    def test_modes_default_to_auto(self):
        self.assertEqual(av.normalize_mode("always"), "always")
        self.assertEqual(av.normalize_mode("bogus"), "auto")

    def test_maximized_and_fullscreen_windows_cover_the_output(self):
        maximized = {"x": 0, "y": 0, "w": 800, "h": 600}
        floating = {"x": 80, "y": 90, "w": 640, "h": 390}
        self.assertTrue(av.covers_output(maximized, 800, 600))
        self.assertTrue(av.covers_output({"fullscreen": True}, 800, 600))
        self.assertFalse(av.covers_output(floating, 800, 600))
        self.assertFalse(av.covers_output(dict(maximized, minimized=True), 800, 600))

    def test_visibility_modes(self):
        self.assertFalse(av.should_hide("always", True))
        self.assertTrue(av.should_hide("auto", True))
        self.assertFalse(av.should_hide("auto", False))
        self.assertTrue(av.should_hide("hidden", False))
        self.assertFalse(av.should_hide("hidden", False, revealed=True))
        self.assertFalse(av.should_hide("auto", True, pointer_inside=True))
        self.assertFalse(av.should_hide("hidden", False, popover_open=True))


if __name__ == "__main__":
    unittest.main()
