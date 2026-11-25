import unittest

from duoshell import posematrix as m


def state(outs, lit):
    return {"outputs": outs, "lit": lit}


def out(name, x, y, rotation="270"):
    return {"name": name, "x": x, "y": y, "rotation": rotation}


class PoseMatrixTest(unittest.TestCase):
    def test_stacked_270(self):
        st = state([out("DSI-2", 0, 0), out("DSI-1", 0, 600)], ["DSI-1", "DSI-2"])
        self.assertEqual(m.stacked_upper_lower(st), ("DSI-2", "DSI-1"))
        self.assertEqual(m.role(st, "DSI-2"), "upper")
        self.assertEqual(m.role(st, "DSI-1"), "lower")

    def test_order_independent(self):
        st = state([out("DSI-1", 0, 600), out("DSI-2", 0, 0)], ["DSI-1", "DSI-2"])
        self.assertEqual(m.stacked_upper_lower(st), ("DSI-2", "DSI-1"))

    def test_side_by_side_is_not_stacked(self):
        st = state([out("DSI-1", 0, 0, "0"), out("DSI-2", 600, 0, "0")], ["DSI-1", "DSI-2"])
        self.assertIsNone(m.stacked_upper_lower(st))

    def test_portrait_rotation_is_not_stacked(self):
        st = state([out("DSI-2", 0, 0, "0"), out("DSI-1", 0, 800, "0")], ["DSI-1", "DSI-2"])
        self.assertIsNone(m.stacked_upper_lower(st))

    def test_one_panel_dark_is_not_stacked(self):
        st = state([out("DSI-2", 0, 0), out("DSI-1", 0, 600)], ["DSI-2"])
        self.assertIsNone(m.stacked_upper_lower(st))

    def test_single_panel_mode(self):
        st = state([out("DSI-2", 0, 0)], ["DSI-2"])
        self.assertIsNone(m.stacked_upper_lower(st))
        self.assertIsNone(m.role(st, "DSI-2"))

    def test_empty_state(self):
        self.assertIsNone(m.stacked_upper_lower(None))
        self.assertIsNone(m.stacked_upper_lower({}))


if __name__ == "__main__":
    unittest.main()
