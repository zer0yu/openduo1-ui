import unittest

from duoshell import navhandlemodel as nm


def state(**kw):
    st = {"lit": ["DSI-1", "DSI-2"], "active_output": "DSI-2", "blanked": False, "locked": False}
    st.update(kw)
    return st


class PickOutput(unittest.TestCase):
    def test_active_panel_is_the_fallback(self):
        self.assertEqual(nm.pick_output(state()), "DSI-2")
        self.assertEqual(nm.pick_output(state(active_output="DSI-1")), "DSI-1")

    def test_no_role_beats_the_first_lit_alphabetically(self):
        self.assertEqual(nm.pick_output(state(active_output="DSI-9")), "DSI-1")

    def test_dark_or_locked_hide_it(self):
        self.assertIsNone(nm.pick_output(state(blanked=True)))
        self.assertIsNone(nm.pick_output(state(locked=True)))
        self.assertIsNone(nm.pick_output(state(session_lock=True)))
        self.assertIsNone(nm.pick_output(state(lit=[])))
        self.assertIsNone(nm.pick_output(None))
        self.assertIsNone(nm.pick_output({}))

    def test_never_on_the_keyboard_deck(self):
        laptop = {"roles": {"input_deck": "DSI-1", "primary": "DSI-1"}}
        # The deck may not have it even when it is the primary role's panel:
        # the primary falls to the next lit non-deck panel.
        self.assertEqual(nm.pick_output(state(laptop=laptop)), "DSI-2")
        # One panel only and it is the deck: no handle.
        self.assertIsNone(nm.pick_output(state(laptop=laptop, lit=["DSI-1"])))
        # keyboard_output alone (no roles) also excludes.
        self.assertEqual(nm.pick_output(state(keyboard_output="DSI-1")), "DSI-2")

    def test_the_posture_primary_role_wins(self):
        laptop = {"roles": {"input_deck": None, "primary": "DSI-1"}}
        self.assertEqual(nm.pick_output(state(laptop=laptop)), "DSI-1")

    def test_a_primary_that_is_not_lit_does_not(self):
        laptop = {"roles": {"input_deck": None, "primary": "DSI-1"}}
        self.assertEqual(nm.pick_output(state(laptop=laptop, lit=["DSI-2"])), "DSI-2")


if __name__ == "__main__":
    unittest.main()
