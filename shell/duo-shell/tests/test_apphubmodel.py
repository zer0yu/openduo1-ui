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
