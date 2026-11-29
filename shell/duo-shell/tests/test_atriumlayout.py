import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from duoshell import atriumlayout as al  # noqa: E402


class LayoutTest(unittest.TestCase):
    def test_bottom_margin_matches_the_user_reviewed_close_float(self):
        self.assertEqual(al.bottom_margin(600), 8)
        self.assertEqual(al.bottom_margin(1080), 8)
        self.assertEqual(al.bottom_margin(300), 4)

    def test_the_prototypes_seven_icon_row_scales_to_a_touchable_capsule(self):
        count, overflow = al.fit_apps(7, 800)
        self.assertEqual((count, overflow), (7, False))
        self.assertEqual(al.capsule_width(7, 800), al.content_width(7) + 2 * al.METRICS.padding_x)

    def test_overflow_is_explicit_and_metrics_do_not_shrink(self):
        count, overflow = al.fit_apps(30, 800)
        self.assertTrue(overflow)
        self.assertLess(count, 30)
        width = al.capsule_width(count, 800, overflow=True)
        self.assertLessEqual(width, 784)
        self.assertEqual(al.METRICS.height, 52)
        self.assertEqual(al.METRICS.radius, 26)
        self.assertEqual(al.METRICS.icon, 26)
        self.assertEqual(al.METRICS.plate, 40)
        self.assertGreaterEqual(al.METRICS.plate, 40)

    def test_no_apps_is_a_small_empty_capsule_without_overflow(self):
        count, overflow = al.fit_apps(0, 800)
        self.assertEqual((count, overflow), (0, False))
        self.assertEqual(al.capsule_width(0, 800), al.content_width(0) + 2 * al.METRICS.padding_x)

    def test_surface_has_magnification_headroom_and_visual_margin(self):
        capsule = al.capsule_width(6, 800)
        width, height, margin = al.surface_geometry(capsule, 600)
        self.assertGreater(width, capsule)
        self.assertEqual(height, al.METRICS.height + 16)
        self.assertEqual(margin, 0)
        self.assertLessEqual(width, 800)

    def test_plate_positions_use_the_base_pitch(self):
        pitch = al.METRICS.plate + al.METRICS.gap
        self.assertEqual(al.plate_positions(16.0, 3), [36.0, 36.0 + pitch, 36.0 + 2 * pitch])


if __name__ == "__main__":
    unittest.main()
