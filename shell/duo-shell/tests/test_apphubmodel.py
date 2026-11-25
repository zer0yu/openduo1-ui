import unittest

from duoshell import apphubmodel as m


class HubStateMachineTest(unittest.TestCase):
    def test_open_view_replaces(self):
        self.assertEqual(m.open_view(m.CLOSED, m.RUNNING), m.RUNNING)
        self.assertEqual(m.open_view(m.RUNNING, m.ALL_APPS), m.ALL_APPS)
        self.assertEqual(m.open_view(m.ALL_APPS, m.RUNNING), m.RUNNING)

    def test_handle_tap_toggles_running(self):
        self.assertEqual(m.toggle_running(m.CLOSED), m.RUNNING)
        self.assertEqual(m.toggle_running(m.RUNNING), m.CLOSED)
        self.assertEqual(m.toggle_running(m.ALL_APPS), m.RUNNING)

    def test_close(self):
        self.assertEqual(m.close(m.RUNNING), m.CLOSED)
        self.assertEqual(m.close(m.ALL_APPS), m.CLOSED)
        self.assertEqual(m.close(m.CLOSED), m.CLOSED)

    def test_running_follows_the_overview(self):
        self.assertEqual(m.follows_overview(m.RUNNING, False), m.CLOSED)
        self.assertEqual(m.follows_overview(m.RUNNING, True), m.RUNNING)
        self.assertEqual(m.follows_overview(m.ALL_APPS, False), m.ALL_APPS)
        self.assertEqual(m.follows_overview(m.CLOSED, False), m.CLOSED)

    def test_all_apps_follows_the_grid(self):
        self.assertEqual(m.follows_grid(m.ALL_APPS, False), m.CLOSED)
        self.assertEqual(m.follows_grid(m.ALL_APPS, True), m.ALL_APPS)
        self.assertEqual(m.follows_grid(m.RUNNING, False), m.RUNNING)

    def test_views_are_exactly_two(self):
        self.assertEqual(sorted(m.VIEWS), sorted([m.RUNNING, m.ALL_APPS]))


if __name__ == "__main__":
    unittest.main()


class HubPanelTest(unittest.TestCase):
    def _state(self, **kw):
        st = {
            "lit": ["DSI-1", "DSI-2"],
            "active_output": "DSI-2",
            "laptop": {"roles": {"input_deck": None, "primary": None}},
        }
        st.update(kw)
        return st

    def test_active_panel_is_the_fallback(self):
        self.assertEqual(m.hub_panel(self._state()), "DSI-2")

    def test_prefer_wins_when_lit(self):
        self.assertEqual(m.hub_panel(self._state(), prefer="DSI-1"), "DSI-1")

    def test_prefer_ignored_when_dark(self):
        st = self._state(lit=["DSI-2"])
        self.assertEqual(m.hub_panel(st, prefer="DSI-1"), "DSI-2")

    def test_never_the_keyboard_deck(self):
        st = self._state(laptop={"roles": {"input_deck": "DSI-2", "primary": None}})
        self.assertEqual(m.hub_panel(st), "DSI-1")

    def test_laptop_primary_role_wins(self):
        st = self._state(laptop={"roles": {"input_deck": None, "primary": "DSI-1"}})
        self.assertEqual(m.hub_panel(st), "DSI-1")

    def test_blanked_or_locked_hides(self):
        self.assertIsNone(m.hub_panel(self._state(blanked=True)))
        self.assertIsNone(m.hub_panel(self._state(locked=True)))

    def test_no_lit_panels(self):
        self.assertIsNone(m.hub_panel(self._state(lit=[])))

    def test_other_panels(self):
        self.assertEqual(m.other_panels(self._state(), "DSI-2"), ["DSI-1"])
