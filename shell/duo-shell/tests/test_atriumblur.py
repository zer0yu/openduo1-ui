import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from duoshell import atriumblur  # noqa: E402


class AtriumBlurTest(unittest.TestCase):
    def test_capsule_scanlines_are_bounded_and_shaped(self):
        rects = atriumblur.capsule_scanlines(10, 20, 200, 37, 15)
        self.assertEqual(len(rects), 37)
        self.assertTrue(all(r[3] == 1 for r in rects))
        middle = rects[18]
        edge = rects[0]
        self.assertEqual(middle[2], 200)
        self.assertLess(edge[2], middle[2])
        self.assertGreater(edge[0], 10)
        self.assertEqual(rects[18][1], 38)

    def test_shifted_scanlines_clip_to_surface(self):
        rects = [(10, 8, 100, 1), (10, 44, 100, 1)]
        self.assertEqual(atriumblur.shifted_scanlines(rects, 4.2, 200, 53), [(10, 12, 100, 1), (10, 48, 100, 1)])
        self.assertEqual(atriumblur.shifted_scanlines(rects, 53, 200, 53), [])
        self.assertEqual(
            atriumblur.shifted_scanlines([(10, 8, 100, 1)], 0, 200, 53, dx=-50),
            [(0, 8, 60, 1)],
        )

    def test_pack_unpack_rects(self):
        rects = [(1, 2, 3, 1), (4, 5, 6, 1)]
        packed = atriumblur.pack_rects(rects)
        self.assertEqual(atriumblur.unpack_rects(packed), rects)
        self.assertEqual(atriumblur.unpack_rects("bad;1,2,0,4"), [])


if __name__ == "__main__":
    unittest.main()
