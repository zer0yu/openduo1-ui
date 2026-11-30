import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from duoshell import desktopmodel as dm  # noqa: E402
from duoshell import dockmodel  # noqa: E402

LAPTOP_OFF = {
    "laptop": {
        "on": True,
        "desk": "DSI-2",
        "keys": "DSI-1",
        "keyboard": "absent",
        "deck_suspended": False,
    }
}
LAPTOP_KEY = {
    "laptop": {
        "on": True,
        "desk": "DSI-2",
        "keys": "DSI-1",
        "keyboard": "present",
        "deck_suspended": True,
    }
}


class DockOutput(unittest.TestCase):
    def test_auto_uses_desk_without_keyboard_and_keys_with_keyboard(self):
        names = ["DSI-1", "DSI-2"]
        self.assertEqual(dm.dock_output(LAPTOP_OFF, names), "DSI-2")
        self.assertEqual(dm.dock_output(LAPTOP_KEY, names), "DSI-1")

    def test_pointer_or_mouse_state_does_not_migrate(self):
        st = {"laptop": dict(LAPTOP_OFF["laptop"], pointer="present", ext_pointer=True)}
        self.assertEqual(dm.dock_output(st, ["DSI-1", "DSI-2"]), "DSI-2")

    def test_manual_target_only_when_a_desk(self):
        self.assertEqual(dm.dock_output(LAPTOP_OFF, ["DSI-1", "DSI-2"], "dsi1"), "DSI-2")
        self.assertEqual(dm.dock_output(LAPTOP_KEY, ["DSI-1", "DSI-2"], "dsi1"), "DSI-1")

    def test_edge_normalization(self):
        self.assertEqual(dm.normalize_edge("left"), "left")
        self.assertEqual(dm.normalize_edge("right"), "bottom")
        self.assertEqual(dm.next_edge("bottom"), "left")
        self.assertEqual(dm.next_edge("left"), "bottom")


    def test_centered_margin_clamps_inside_output(self):
        self.assertEqual(dm.centered_margin(100, 170, 800), 15)
        self.assertEqual(dm.centered_margin(20, 170, 800), 8)
        self.assertEqual(dm.centered_margin(790, 170, 800), 622)


class SurfaceState(unittest.TestCase):
    def test_one_primary_and_two_stage_escape(self):
        c = dm.SurfaceController()
        self.assertEqual(c.open_surface("launcher"), "opened")
        self.assertEqual(c.open_surface("control_center"), "opened")
        self.assertEqual(c.state()["open"], "control_center")
        self.assertEqual(c.escape(), "primary")
        self.assertFalse(c.is_open())
        self.assertEqual(c.escape(), "none")

    def test_context_menu_is_transient_then_primary(self):
        c = dm.SurfaceController()
        c.open_surface("launcher")
        c.open_surface("context_menu")
        self.assertEqual(c.state()["preview"], "context_menu")
        self.assertEqual(c.escape(), "preview")
        self.assertEqual(c.state()["open"], "launcher")
        self.assertEqual(c.escape(), "primary")
        self.assertFalse(c.is_open())

    def test_preview_is_transient_and_first_escape(self):
        c = dm.SurfaceController()
        c.open_surface("launcher")
        c.open_surface("window_preview")
        self.assertEqual(c.escape(), "preview")
        self.assertEqual(c.state()["open"], "launcher")

    def test_outside_click_closes_everything(self):
        c = dm.SurfaceController()
        c.open_surface("launcher")
        c.open_surface("context_menu")
        self.assertTrue(c.outside_click())
        self.assertFalse(c.is_open())
        self.assertFalse(c.outside_click())

    def test_toggle_closes_same_surface(self):
        c = dm.SurfaceController()
        self.assertEqual(c.toggle("calendar"), "opened")
        self.assertEqual(c.toggle("calendar"), "closed")


class LauncherAndWindows(unittest.TestCase):
    def test_search_all_terms_case_insensitive(self):
        entries = [("org.gnome.TextEditor.desktop", "Text Editor"), ("foot.desktop", "Terminal")]
        self.assertEqual(dm.filter_launcher("text edit", entries), ["org.gnome.TextEditor.desktop"])
        self.assertEqual(dm.filter_launcher("TERM", entries), ["foot.desktop"])
        self.assertEqual(dm.filter_launcher("", entries), [e[0] for e in entries])

    def test_window_matching_and_actions(self):
        index = {"foot.desktop": ("foot", "foot"), "editor.desktop": (None, "editor")}
        item = dockmodel.Item("foot.desktop", "foot", True, True)
        windows = [
            {"id": 1, "app_id": "foot", "minimized": True},
            {"id": 2, "app_id": "editor"},
            {"id": 3, "app_id": "foot", "minimized": False},
        ]
        self.assertEqual([w["id"] for w in dm.windows_for_app(windows, item, index)], [3, 1])
        self.assertEqual(dm.tap_window_action(windows, item, index), ("minimize", 3))
        one = [windows[0]]
        self.assertEqual(dm.tap_window_action(one, item, index), ("activate", 1))

    def test_multi_window_front_click_cycles(self):
        index = {"foot.desktop": ("foot", "foot")}
        item = dockmodel.Item("foot.desktop", "foot", True, True)
        windows = [
            {"id": 1, "app_id": "foot"},
            {"id": 2, "app_id": "other"},
            {"id": 3, "app_id": "foot"},
        ]
        self.assertEqual(dm.tap_window_action(windows, item, index), ("activate", 1))

    def test_context_actions_availability(self):
        acts = dm.app_actions(object(), "x.desktop", False, False)
        by = {a["id"]: a for a in acts}
        self.assertTrue(by["open"]["enabled"])
        self.assertNotIn("new_window", by)
        self.assertTrue(by["pin"]["enabled"])
        self.assertFalse(by["close_all"]["enabled"])
        acts = dm.app_actions(None, None, True, True)
        ids = [a["id"] for a in acts]
        self.assertIn("unpin", ids)
        self.assertIn("close_all", ids)

    def test_new_window_only_when_desktop_action_exists(self):
        class Info:
            def list_actions(self):
                return ["new-window", "preferences"]

            def get_action_name(self, action):
                return {"preferences": "Preferences"}.get(action, action)

        acts = dm.app_actions(Info(), "x.desktop", False, False)
        by = {a["id"]: a for a in acts}
        self.assertEqual(by["new_window"]["desktop_action"], "new-window")
        self.assertEqual(dm.desktop_file_actions(Info()), [("preferences", "Preferences")])


class MonthStepEdges(unittest.TestCase):
    def test_month_step_year_boundary(self):
        self.assertEqual(dm.month_step(2026, 12, 1), (2027, 1))
        self.assertEqual(dm.month_step(2026, 1, -1), (2025, 12))
        self.assertEqual(dm.month_step(2026, 6, 0), (2026, 6))


class MidnightRefresh(unittest.TestCase):
    def test_seconds_until_next_local_day(self):
        now = datetime.datetime(2026, 11, 29, 23, 59, 58)
        self.assertEqual(dm.seconds_until_next_local_day(now), 3)
        now = datetime.datetime(2026, 11, 29, 0, 0, 0)
        self.assertEqual(dm.seconds_until_next_local_day(now), 86401)


class CalendarAndContrast(unittest.TestCase):
    def test_month_is_six_rows_with_today(self):
        import datetime

        weeks = dm.calendar_month(2026, 2, today=datetime.date(2026, 2, 14))
        self.assertEqual(len(weeks), 6)
        self.assertTrue(all(len(w) == 7 for w in weeks))
        self.assertEqual(sum(1 for w in weeks for d in w if d["today"]), 1)

    def test_month_step_wraps(self):
        self.assertEqual(dm.month_step(2026, 1, -1), (2025, 12))
        self.assertEqual(dm.month_step(2026, 12, 1), (2027, 1))

    def test_locale_week_start_uses_lc_time_data(self):
        import datetime

        def fake_runner(_lang):
            return "week-1stday=19971130\nfirst_weekday=1\nfirst_workday=2\n"

        def monday_runner(_lang):
            return "week-1stday=19971130\nfirst_weekday=2\nfirst_workday=2\n"

        self.assertEqual(dm.locale_firstweekday("en_US.UTF-8", fake_runner), 6)
        self.assertEqual(dm.locale_firstweekday("de_DE.UTF-8", monday_runner), 0)
        sunday = dm.calendar_month(2026, 2, today=datetime.date(2026, 2, 14), firstweekday=6)
        self.assertEqual(sunday[0][0]["date"], "2026-02-01")

    def test_locale_week_start_bad_data_explicitly_falls_back_to_monday(self):
        self.assertEqual(dm.locale_firstweekday("xx", lambda _lang: "not locale data"), 0)

    def test_hysteresis(self):
        self.assertEqual(dm.contrast_variant(0.6, "light"), "dark")
        self.assertEqual(dm.contrast_variant(0.3, "dark"), "light")
        self.assertEqual(dm.contrast_variant(0.46, "light"), "light")
        self.assertEqual(dm.contrast_variant(0.46, "dark"), "dark")


class DesktopServiceHelpers(unittest.TestCase):
    def test_wpa_scan_results_hide_bssid_and_sort(self):
        from duoshell import desktopbackends as desktopsurfaces

        text = "bssid / frequency / signal level / flags / ssid\n02:00:00:00:00:01\t2412\t-70\t[WPA2-PSK-CCMP]\tweak\n02:00:00:00:00:02\t5180\t-50\t[WPA2-PSK-CCMP]\tstrong\n"
        got = desktopsurfaces.parse_scan_results(text)
        self.assertEqual([n["ssid"] for n in got], ["strong", "weak"])
        self.assertNotIn("bssid", got[0])
        self.assertTrue(got[0]["secure"])
        self.assertFalse(got[0]["enterprise"])

    def test_wpa_scan_dedupes_same_ssid_keeping_strongest(self):
        from duoshell import desktopbackends

        text = (
            "bssid / frequency / signal level / flags / ssid\n"
            "02:00:00:00:00:01\t2412\t-70\t[WPA2-PSK-CCMP]\thome\n"
            "02:00:00:00:00:02\t5180\t-50\t[WPA2-PSK-CCMP]\thome\n"
            "02:00:00:00:00:03\t2412\t-60\t[WPA2-PSK-CCMP]\tother\n"
            "02:00:00:00:00:04\t2412\t-55\t[WPA2-PSK-CCMP]\t\n"
            "02:00:00:00:00:05\t2412\t-54\t[WPA2-PSK-CCMP]\t\n"
        )
        got = desktopbackends.parse_scan_results(text)
        self.assertEqual([n["ssid"] for n in got], ["home", "", "", "other"])
        self.assertEqual(got[0]["frequency"], "5180")

    def test_wpa_scan_marks_enterprise_for_settings_route(self):
        from duoshell import desktopbackends

        text = "bssid / frequency / signal level / flags / ssid\n02:00:00:00:00:03\t5180\t-50\t[WPA2-EAP-CCMP][ESS]\tcorp\n"
        got = desktopbackends.parse_scan_results(text)
        self.assertTrue(got[0]["enterprise"])

    def test_wifi_connect_commands_quote_and_never_echo_in_constructor(self):
        from duoshell import desktopbackends as desktopsurfaces

        cmds = desktopsurfaces.wifi_connect_commands('a "q"', "secret")
        flat = " ".join(" ".join(c) for c in cmds)
        self.assertIn('ssid "a \\"q\\""', flat)
        self.assertNotIn("SAVE_CONFIG", flat)
        self.assertIn("{NET}", flat)


if __name__ == "__main__":
    unittest.main()
