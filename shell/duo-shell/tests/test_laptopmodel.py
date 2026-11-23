import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from duoshell import laptopmodel as lm  # noqa: E402

# An ISO board as duo-wc sends it (the symbols from the keymap).
KEYS = [
    {
        "id": "esc",
        "x": 8.5,
        "y": 8.5,
        "w": 44.0,
        "h": 39.0,
        "label": "Esc",
        "shift": "",
        "altgr": "",
        "kind": "key",
    },
    {
        "id": "ae10",
        "x": 500.0,
        "y": 52.0,
        "w": 44.0,
        "h": 39.0,
        "label": "ö",
        "shift": "Ö",
        "altgr": "˝",
        "kind": "key",
    },
    {
        "id": "ae02",
        "x": 57.0,
        "y": 52.0,
        "w": 44.0,
        "h": 39.0,
        "label": "2",
        "shift": '"',
        "altgr": "ˇ",
        "kind": "key",
    },
    {
        "id": "ad01",
        "x": 82.0,
        "y": 96.0,
        "w": 44.0,
        "h": 39.0,
        "label": "q",
        "shift": "Q",
        "altgr": "\\",
        "kind": "key",
    },
    {
        "id": "ab04",
        "x": 230.0,
        "y": 184.0,
        "w": 44.0,
        "h": 39.0,
        "label": "v",
        "shift": "V",
        "altgr": "@",
        "kind": "key",
    },
    {
        "id": "shift_l",
        "x": 8.5,
        "y": 184.0,
        "w": 106.0,
        "h": 39.0,
        "label": "Shift",
        "shift": "",
        "altgr": "",
        "kind": "mod",
    },
    {
        "id": "space",
        "x": 190.0,
        "y": 228.0,
        "w": 230.0,
        "h": 39.0,
        "label": "",
        "shift": "",
        "altgr": "",
        "kind": "key",
    },
    {
        "id": "left",
        "x": 600.0,
        "y": 228.0,
        "w": 44.0,
        "h": 39.0,
        "label": "←",
        "shift": "",
        "altgr": "",
        "kind": "key",
    },
    {
        "id": "exit",
        "x": 700.0,
        "y": 8.5,
        "w": 44.0,
        "h": 39.0,
        "label": "⌨",
        "shift": "",
        "altgr": "",
        "kind": "exit",
    },
]

# The strip's caps as duo-wc publishes them ([6, 118, 788, 36] panel):
# with several layouts the left cell (menu) carries the layout in force
# and opens the list; the IME button takes the room after it, the deck
# switch is before the voice dot's room, Exit at the right end. With one
# layout there is no menu cell and the IME button starts at the edge.
MENU_KEY = {
    "id": "menu",
    "x": 8.0,
    "y": 119.0,
    "w": 120.0,
    "h": 34.0,
    "label": "DE",
    "shift": "",
    "altgr": "",
    "kind": "menu",
}

STRIP_KEYS = [
    {
        "id": "ime",
        "x": 132.0,
        "y": 119.0,
        "w": 384.0,
        "h": 34.0,
        "label": "",
        "shift": "",
        "altgr": "",
        "kind": "ime",
    },
    {
        "id": "deck",
        "x": 524.0,
        "y": 119.0,
        "w": 94.0,
        "h": 34.0,
        "label": "Full",
        "shift": "",
        "altgr": "",
        "kind": "deck",
    },
]

# One layout: no menu cell, the freed room is the IME button's.
STRIP_KEYS_ONE = [
    dict(STRIP_KEYS[0], x=8.0, w=508.0),
    STRIP_KEYS[1],
]

MENU = {
    "rect": [100.0, 120.0, 500.0, 100.0],
    "items": [
        {
            "layout": "de",
            "variant": "",
            "configured": True,
            "active": True,
            "x": 106,
            "y": 126,
            "w": 120,
            "h": 40,
        },
        {
            "layout": "us",
            "variant": "",
            "configured": True,
            "active": False,
            "x": 230,
            "y": 126,
            "w": 120,
            "h": 40,
        },
        {
            "layout": "fr",
            "variant": "nodeadkeys",
            "configured": False,
            "active": False,
            "x": 354,
            "y": 126,
            "w": 120,
            "h": 40,
        },
    ],
}


def state(on=True, shift=False, caps=False, altgr=False, menu=None, strip=None, strip_keys=None):
    lt = {
        "on": on,
        "desk": "DSI-1" if on else None,
        "keys": "DSI-2" if on else None,
        "shift": shift,
        "caps": caps,
        "altgr": altgr,
        "latched": [],
        "menu": menu,
        "layout": {
            "w": 757.0,
            "h": 538.0,
            "group": "de",
            "iso": True,
            "keys": KEYS
            + ((strip_keys if strip_keys is not None else STRIP_KEYS) if strip else []),
            "strip": strip,
            "touchpad": [181.0, 307.0, 393.0, 221.0],
        }
        if on
        else None,
    }
    return {"laptop": lt, "lit": ["DSI-1", "DSI-2"]}


class Panels(unittest.TestCase):
    def test_panels_only_while_on(self):
        self.assertEqual(lm.keys_panel(state()), "DSI-2")
        self.assertEqual(lm.desk_panel(state()), "DSI-1")
        self.assertIsNone(lm.keys_panel(state(on=False)))
        self.assertIsNone(lm.keys_panel({}))
        self.assertIsNone(lm.keys_panel(None))
        self.assertEqual(lm.labels(state(on=False)), [])

    def test_a_suspended_deck_has_no_keys_panel(self):
        # A hardware keyboard is plugged: the panel is a workspace again.
        st = state()
        st["laptop"]["deck_suspended"] = True
        self.assertIsNone(lm.keys_panel(st))
        self.assertEqual(lm.desk_panel(st), "DSI-1")


class Effective(unittest.TestCase):
    """laptopmodel.effective / deck_present / keyboard_present: the
    resolved layout and the keyboard's availability as duo-wc reports
    them, with the older-state fallback."""

    def test_the_reported_effective_wins(self):
        st = state()
        st["laptop"]["effective"] = "dual_display"
        st["laptop"]["deck_suspended"] = False  # a stale flag loses
        self.assertEqual(lm.effective(st), "dual_display")
        self.assertFalse(lm.deck_present(st))
        st["laptop"]["effective"] = "virtual_input"
        self.assertEqual(lm.effective(st), "virtual_input")
        self.assertTrue(lm.deck_present(st))

    def test_off_is_mobile(self):
        self.assertEqual(lm.effective(state(on=False)), "mobile")
        self.assertEqual(lm.effective({}), "mobile")
        self.assertEqual(lm.effective(None), "mobile")
        self.assertFalse(lm.deck_present(state(on=False)))

    def test_an_older_duo_wc_derives_it_from_the_suspend(self):
        # No `effective` in the state (the fixture): the suspend was a
        # keyboard's — dual display then, the deck else.
        self.assertEqual(lm.effective(state()), "virtual_input")
        st = state()
        st["laptop"]["deck_suspended"] = True
        self.assertEqual(lm.effective(st), "dual_display")

    def test_the_keyboard_availability(self):
        st = state()
        st["laptop"]["keyboard"] = "present"
        self.assertTrue(lm.keyboard_present(st))
        st["laptop"]["keyboard"] = "absent"
        self.assertFalse(lm.keyboard_present(st))
        st["laptop"]["keyboard"] = "unknown"
        self.assertFalse(lm.keyboard_present(st))
        # The older-state fallback: the suspend was a keyboard's.
        st2 = state()
        self.assertFalse(lm.keyboard_present(st2))
        st2["laptop"]["deck_suspended"] = True
        self.assertTrue(lm.keyboard_present(st2))
        self.assertFalse(lm.keyboard_present(state(on=False)))


class Tile(unittest.TestCase):
    def test_the_quick_menu_tile(self):
        self.assertEqual(lm.tile(dict(state(), pose="dual")), (True, True, "On"))
        self.assertEqual(lm.tile(dict(state(on=False), pose="dual")), (True, False, "Off"))
        self.assertEqual(
            lm.tile(dict(state(on=False), pose="single DSI-1")), (False, False, "Needs both panels")
        )
        self.assertEqual(lm.tile({"pose": "dual"}), (False, False, "Not available"))
        self.assertEqual(lm.tile(None), (False, False, "Not available"))


class Labels(unittest.TestCase):
    def by_id(self, st):
        return {l.key_id: l for l in lm.labels(st)}

    def test_letters_follow_shift_and_caps(self):
        self.assertEqual(self.by_id(state())["ad01"].main, "q")
        self.assertEqual(self.by_id(state(shift=True))["ad01"].main, "Q")
        self.assertEqual(self.by_id(state(caps=True))["ad01"].main, "Q")
        # Shift with Caps Lock: lower case again, as xkb types it.
        self.assertEqual(self.by_id(state(shift=True, caps=True))["ad01"].main, "q")
        # The Hungarian letters on the digit row are letters too.
        self.assertEqual(self.by_id(state(shift=True))["ae10"].main, "Ö")
        self.assertEqual(self.by_id(state(caps=True))["ae10"].main, "Ö")

    def test_signs_show_both_the_shifted_one_big_with_shift(self):
        two = self.by_id(state())["ae02"]
        self.assertEqual((two.main, two.corner), ("2", '"'))
        two = self.by_id(state(shift=True))["ae02"]
        self.assertEqual((two.main, two.corner), ('"', "2"))
        # Caps Lock does not shift a digit.
        two = self.by_id(state(caps=True))["ae02"]
        self.assertEqual(two.main, "2")

    def test_the_altgr_symbol_small_and_big_with_altgr(self):
        v = self.by_id(state())["ab04"]
        self.assertEqual((v.main, v.third), ("v", "@"))
        v = self.by_id(state(altgr=True))["ab04"]
        self.assertEqual((v.main, v.third), ("@", ""))
        # A key with nothing on AltGr stays as it is.
        self.assertEqual(self.by_id(state(altgr=True))["esc"].main, "Esc")

    def test_a_tall_key_keeps_a_one_row_keys_text(self):
        tall = dict(KEYS[5], id="enter", label="Enter", kind="key", y=96.0, h=83.0)
        st = state()
        st["laptop"]["layout"]["keys"] = KEYS + [tall]
        by_id = {l.key_id: l for l in lm.labels(st)}
        self.assertAlmostEqual(
            by_id["enter"].h * by_id["enter"].size, by_id["shift_l"].h * by_id["shift_l"].size
        )

    def test_the_menu_cell_shows_the_layout_in_force(self):
        # With several layouts the strip's left cell is a key like the
        # others: its cap carries the group's name, the shell draws it.
        st = state(strip=STRIP, strip_keys=[MENU_KEY] + STRIP_KEYS)
        key = self.by_id(st)["menu"]
        self.assertEqual((key.main, key.kind), ("DE", "menu"))

    def test_words_are_smaller_than_signs(self):
        labels = self.by_id(state())
        self.assertLess(labels["esc"].size, labels["left"].size)
        self.assertEqual(labels["shift_l"].main, "Shift")
        self.assertEqual(labels["exit"].corner, "×")
        # At the cap's place.
        self.assertEqual(
            (labels["ad01"].x, labels["ad01"].y, labels["ad01"].w, labels["ad01"].h),
            (82.0, 96.0, 44.0, 39.0),
        )

    def test_the_signature_changes_with_what_is_shown(self):
        self.assertEqual(lm.signature(state()), lm.signature(state()))
        self.assertNotEqual(lm.signature(state()), lm.signature(state(shift=True)))
        self.assertNotEqual(lm.signature(state()), lm.signature(state(menu=MENU)))
        self.assertIsNone(lm.signature(state(on=False)))


class Menu(unittest.TestCase):
    def test_the_list_names_the_layouts_in_their_own_language(self):
        names = [(l.main, l.kind) for l in lm.menu_labels(state(menu=MENU))]
        self.assertEqual(
            names,
            [
                ("Deutsch", "menu-active"),
                ("English (US)", "menu"),
                ("+ Français (nodeadkeys)", "menu-add"),
            ],
        )
        self.assertEqual(lm.menu_labels(state()), [])
        self.assertEqual(lm.menu_rect(state(menu=MENU)), (100.0, 120.0, 500.0, 100.0))

    def test_the_keys_under_the_list_have_no_label(self):
        ids = {l.key_id for l in lm.labels(state(menu=MENU))}
        # ab04 (y 184) is under the list (120..220); esc and the arrows not.
        self.assertNotIn("ab04", ids)
        self.assertIn("esc", ids)
        self.assertIn("left", ids)


STRIP = [6.0, 118.0, 788.0, 36.0]


class Strip(unittest.TestCase):
    def test_nothing_without_a_strip_or_when_off(self):
        self.assertEqual(lm.strip_labels(state(), "IM", "ready"), [])
        self.assertEqual(lm.strip_labels(state(on=False, strip=STRIP), "IM", "ready"), [])

    def test_no_layout_cell_only_the_im_cell(self):
        # One layout has no selector: the strip's text cells are the input
        # method's and the voice dot's; the layout group is not repeated.
        by_id = {l.key_id: l for l in lm.strip_labels(state(strip=STRIP))}
        self.assertNotIn("strip:layout", by_id)
        # An engine name that has not come in yet still leaves a target.
        self.assertEqual(by_id["strip:im"].main, "IME")

    def test_one_layouts_im_cell_starts_at_the_edge(self):
        st = state(strip=STRIP, strip_keys=STRIP_KEYS_ONE)
        by_id = {l.key_id: l for l in lm.strip_labels(st, "WowType 拼音·EN")}
        self.assertEqual(by_id["strip:im"].x, 8.0)

    def test_the_input_method_on_its_button(self):
        labels = lm.strip_labels(state(strip=STRIP), "WowType 拼音·中", "ready")
        by_id = {l.key_id: l for l in labels}
        im = by_id["strip:im"]
        self.assertEqual(im.main, "WowType 拼音·中")
        # On the cap duo-wc hit-tests as the IME button.
        self.assertEqual((im.x, im.y, im.w, im.h), (132.0, 119.0, 384.0, 34.0))
        # The voice dot sits between the deck switch and the exit key.
        voice = by_id["strip:voice"]
        self.assertEqual(voice.main, "●")
        self.assertEqual(voice.kind, "voice-ready")
        self.assertGreaterEqual(voice.x, 524.0 + 94.0)
        self.assertLessEqual(voice.x + voice.w, 700.0)

    def test_the_deck_switch_is_a_cap_label(self):
        by_id = {l.key_id: l for l in lm.labels(state(strip=STRIP))}
        self.assertEqual((by_id["deck"].main, by_id["deck"].kind), ("Full", "deck"))

    def test_the_voice_dot_only_in_its_states(self):
        live = {l.key_id: l for l in lm.strip_labels(state(strip=STRIP), "", "listening")}
        self.assertEqual(live["strip:voice"].kind, "voice-live")
        self.assertNotIn(
            "strip:voice",
            {l.key_id for l in lm.strip_labels(state(strip=STRIP), "", "")},
        )
        self.assertNotIn(
            "strip:voice",
            {l.key_id for l in lm.strip_labels(state(strip=STRIP), "", "off")},
        )

    def test_an_error_is_amber_and_the_middle_cell_names_it(self):
        labels = lm.strip_labels(state(strip=STRIP), "WowType — no microphone", "error")
        by_id = {l.key_id: l for l in labels}
        self.assertEqual(by_id["strip:voice"].kind, "voice-error")
        self.assertEqual(by_id["strip:im"].main, "WowType — no microphone")


if __name__ == "__main__":
    unittest.main()
