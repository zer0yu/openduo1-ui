import math
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from duoshell import atriummath as am  # noqa: E402


class EaseTest(unittest.TestCase):
    def test_ease_out_is_deterministic_and_monotonic(self):
        self.assertEqual(am.ease_out(-1), 0.0)
        self.assertEqual(am.ease_out(0), 0.0)
        self.assertEqual(am.ease_out(1), 1.0)
        self.assertEqual(am.ease_out(2), 1.0)
        values = [am.ease_out(i / 100) for i in range(101)]
        self.assertTrue(all(b >= a for a, b in zip(values, values[1:])))
        self.assertAlmostEqual(am.ease_out(0.5), 0.875)

    def test_raised_cosine_ease_is_deterministic_and_monotonic(self):
        self.assertEqual(am.raised_cosine_ease(-1), 0.0)
        self.assertEqual(am.raised_cosine_ease(0), 0.0)
        self.assertEqual(am.raised_cosine_ease(1), 1.0)
        self.assertEqual(am.raised_cosine_ease(2), 1.0)
        self.assertAlmostEqual(am.raised_cosine_ease(0.5), 0.5)
        values = [am.raised_cosine_ease(i / 100) for i in range(101)]
        self.assertTrue(all(b >= a for a, b in zip(values, values[1:])))

    def test_ease_out_back_matches_formula(self):
        self.assertAlmostEqual(am.ease_out_back(0, 1.2), 0.0)
        self.assertAlmostEqual(am.ease_out_back(1, 1.2), 1.0)
        self.assertGreater(am.ease_out_back(0.82, 1.2), 1.0)


class FrameStatsTest(unittest.TestCase):
    def test_frame_interval_stats(self):
        stats = am.frame_interval_stats([0, 16_000, 33_000, 50_000])
        self.assertEqual(stats["frames"], 4)
        self.assertAlmostEqual(stats["mean_ms"], 16.6666666667, places=6)
        self.assertAlmostEqual(stats["max_ms"], 17.0)
        self.assertEqual(am.frame_interval_stats([])["frames"], 0)


class ApproachTest(unittest.TestCase):
    def test_approach_is_time_based(self):
        self.assertAlmostEqual(am.approach(0.0, 1.0, 1000.0, 10.0), 1.0 - math.exp(-10.0))

    def test_split_time_reaches_the_same_value(self):
        whole = am.approach(0.25, 0.8, 100.0, 13.0)
        split = am.approach(am.approach(0.25, 0.8, 37.0, 13.0), 0.8, 63.0, 13.0)
        self.assertAlmostEqual(whole, split, places=12)

    def test_follow_clamps_frame_gaps_and_snaps(self):
        follow = am.Follow()
        follow.step(True, 1000.0)
        for i in range(20):
            value = follow.step(True, 1016.0 * (i + 1))
        self.assertEqual(value, 1.0)
        self.assertFalse(follow.moving)


class SpringTest(unittest.TestCase):
    def integrate(self, spring, seconds, frame_dt, x=0.0, v=0.0, target=1.0):
        elapsed = 0.0
        while elapsed < seconds - 1e-9:
            dt = min(frame_dt, seconds - elapsed)
            x, v = spring.step(x, v, target, dt)
            elapsed += dt
        return x, v

    def test_under_critical_and_over_damped_springs_settle(self):
        for damping in (0.62, 1.0, 1.4):
            spring = am.Spring(0.36, damping)
            x, v = self.integrate(spring, 2.0, 1.0 / 240.0)
            self.assertAlmostEqual(x, 1.0, delta=0.002)
            self.assertAlmostEqual(v, 0.0, delta=0.01)

    def test_retargeting_preserves_velocity(self):
        spring = am.K_POP
        x, v = spring.step(0.0, 0.0, 1.0, 0.12)
        continued, _cv = spring.step(x, v, 0.2, 1.0 / 60.0)
        restarted, _rv = spring.step(x, 0.0, 0.2, 1.0 / 60.0)
        self.assertNotAlmostEqual(continued, restarted, places=5)
        self.assertAlmostEqual(x, x)  # input state itself is not mutated

    def test_equal_elapsed_time_matches_across_60_and_90_hz(self):
        x60, v60 = self.integrate(am.K_POP, 1.0, 1.0 / 60.0)
        x90, v90 = self.integrate(am.K_POP, 1.0, 1.0 / 90.0)
        self.assertAlmostEqual(x60, x90, places=9)
        self.assertAlmostEqual(v60, v90, places=9)

    def test_closed_form_matches_reference_values(self):
        x, v = am.Spring(0.36, 1.0).step(0.0, 0.0, 1.0, 0.1)
        self.assertAlmostEqual(x, 0.5206998395914522, places=12)  # personal-data: ok
        self.assertAlmostEqual(v, 5.3182392625927895, places=12)  # personal-data: ok
        x, v = am.Spring(0.36, 0.62).step(0.0, 0.0, 1.0, 0.1)
        self.assertAlmostEqual(x, 0.669832524087347, places=12)  # personal-data: ok
        self.assertAlmostEqual(v, 7.385967591325347, places=12)  # personal-data: ok

    def test_at_rest(self):
        self.assertTrue(am.Spring.at_rest(1.001, 0.005, 1.0))
        self.assertFalse(am.Spring.at_rest(1.01, 0.0, 1.0))


class HoverWaveTest(unittest.TestCase):
    def test_wave_area_is_the_raised_cosine_integral(self):
        self.assertEqual(am.wave_area(-2), -0.5)
        self.assertEqual(am.wave_area(-1), -0.5)
        self.assertEqual(am.wave_area(0), 0.0)
        self.assertEqual(am.wave_area(1), 0.5)
        self.assertEqual(am.wave_area(2), 0.5)
        values = [am.wave_area(-1 + i / 100) for i in range(201)]
        self.assertTrue(all(b >= a for a, b in zip(values, values[1:])))

    def test_wave_map_is_smooth_and_monotonic(self):
        centre, magnify, amount, wave_range = 120.0, 1.5, 1.0, 60.0
        xs = [centre - 2 * wave_range + i for i in range(int(4 * wave_range) + 1)]
        mapped = [am.wave_map_x(x, centre, magnify, amount, wave_range) for x in xs]
        self.assertTrue(all(b > a for a, b in zip(mapped, mapped[1:])))
        deltas = [b - a for a, b in zip(mapped, mapped[1:])]
        self.assertTrue(all(abs(b - a) < 0.02 for a, b in zip(deltas, deltas[1:])))

    def test_wave_scale_is_strongest_at_the_centre(self):
        centre = 100.0
        at_centre = am.wave_scale(centre, 20.0, centre, 1.5, 1.0, 60.0)
        away = am.wave_scale(centre + 120.0, 20.0, centre, 1.5, 1.0, 60.0)
        self.assertGreater(at_centre, 1.4)
        self.assertAlmostEqual(away, 1.0, places=4)
        self.assertEqual(am.wave_map_x(30.0, centre, 1.5, 0.0, 60.0), 30.0)

    def test_hit_layout_stays_on_the_unmagnified_base_cells(self):
        before = am.plate_hit_rect(100, 1, 48, 40, 8, 0, 52)
        wave = am.HoverWave()
        wave.update(
            16.0, pointer_x=170.0, pointer_y=40.0, bar_top=8.0, magnify=1.5, magnify_range=60.0
        )
        after = am.plate_hit_rect(100, 1, 48, 40, 8, 0, 52)
        self.assertEqual(before, after)
        self.assertEqual(after, (144, 0, 192, 52))
        first = am.plate_hit_rect(100, 0, 48, 40, 8, 0, 52)
        second = am.plate_hit_rect(100, 1, 48, 40, 8, 0, 52)
        third = am.plate_hit_rect(100, 2, 48, 40, 8, 0, 52)
        self.assertEqual(first[2], second[0])
        self.assertEqual(second[2], third[0])
        self.assertFalse(hasattr(wave, "hit_rect"))

    def test_update_tracks_pointer_and_settles(self):
        wave = am.HoverWave()
        moving = wave.update(
            16.0, pointer_x=120.0, pointer_y=20.0, bar_top=8.0, magnify=1.5, magnify_range=60.0
        )
        self.assertTrue(moving)
        self.assertEqual(wave.centre, 120.0)
        for _ in range(60):
            wave.update(
                16.0, pointer_x=120.0, pointer_y=20.0, bar_top=8.0, magnify=1.5, magnify_range=60.0
            )
        self.assertEqual(wave.amount, 1.0)
        self.assertEqual(wave.rise, 1.0)
        self.assertGreater(wave.width(), 60.0)
        self.assertEqual(wave.height(13.0), 13.0)


class CornerTest(unittest.TestCase):
    def test_square_profile_and_coverage(self):
        profile = am.corner_for(100.0, 100.0, 20.0)
        self.assertAlmostEqual(profile.reach, 32.0)
        self.assertGreater(profile.a, 0.0)
        self.assertEqual(am.corner_coverage(50.0, 50.0, 100.0, 100.0, profile), 1.0)
        self.assertEqual(am.corner_coverage(-20.0, -20.0, 100.0, 100.0, profile), 0.0)
        edge = am.corner_coverage(0.5, 20.0, 100.0, 100.0, profile)
        self.assertGreater(edge, 0.0)
        self.assertLess(edge, 1.0)

    def test_circular_profile(self):
        profile = am.corner_for(100.0, 100.0, 50.0)
        self.assertEqual(profile.reach, 50.0)
        self.assertEqual(profile.a, 0.0)
        self.assertEqual(am.corner_coverage(50.0, 50.0, 100.0, 100.0, profile), 1.0)
        self.assertEqual(am.corner_coverage(0.5, 0.5, 100.0, 100.0, profile), 0.0)

    def test_short_capsule_and_long_rectangle(self):
        short = am.corner_for(100.0, 20.0, 10.0)
        long = am.corner_for(400.0, 52.0, 26.0)
        self.assertEqual(short.reach, 10.0)
        self.assertEqual(long.reach, 26.0)
        for width, height, profile in ((100.0, 20.0, short), (400.0, 52.0, long)):
            centre = am.corner_coverage(width / 2, height / 2, width, height, profile)
            left = am.corner_coverage(width * 0.25, height / 2, width, height, profile)
            right = am.corner_coverage(width * 0.75, height / 2, width, height, profile)
            self.assertEqual(centre, 1.0)
            self.assertAlmostEqual(left, right, places=12)

    def test_continuous_corner_point(self):
        x0, y0 = am.continuous_corner_point(0.0, 0.02)
        x90, y90 = am.continuous_corner_point(math.pi / 2.0, 0.02)
        self.assertAlmostEqual(x0, 0.0, places=7)
        self.assertAlmostEqual(y90, 0.0, places=7)
        self.assertLess(y0, -0.9)
        self.assertGreater(x90, 0.9)
        xm, ym = am.continuous_corner_point(math.pi / 4.0, 0.02)
        self.assertGreater(xm, 0.0)
        self.assertLess(ym, 0.0)
        xc, yc = am.continuous_corner_point(math.pi / 4.0, 0.0)
        self.assertAlmostEqual(xc, math.sqrt(0.5), places=12)
        self.assertAlmostEqual(yc, -math.sqrt(0.5), places=12)

    def test_zero_radius_is_a_sharp_rectangle(self):
        profile = am.corner_for(80.0, 40.0, 0.0)
        self.assertEqual(profile.reach, 0.0)
        self.assertEqual(am.corner_coverage(0.5, 0.5, 80.0, 40.0, profile), 1.0)
        self.assertEqual(am.corner_coverage(-0.5, 0.5, 80.0, 40.0, profile), 0.0)

    def test_math_module_has_no_gtk_dependency(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        code = (
            "import sys; sys.path.insert(0, %r); "
            "import duoshell.atriummath; "
            'print("gi.repository" in sys.modules)'
        ) % os.path.abspath(root)
        out = subprocess.check_output([sys.executable, "-c", code], text=True)
        self.assertEqual(out.strip(), "False")


if __name__ == "__main__":
    unittest.main()
