import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from duoshell.oskpolicy import (  # noqa: E402
    History,
    accessory,
    button_hides,
    button_lit,
    drive,
    mic_affordance,
    mic_presses,
    mic_releases,
    tile,
)


class Drive(unittest.TestCase):
    def test_a_focused_field_shows(self):
        self.assertTrue(drive(True, False, False, "mobile", "absent"))

    def test_no_field_hides(self):
        self.assertFalse(drive(False, False, False, "mobile", "absent"))
        self.assertFalse(drive(None, False, False, "mobile", "absent"))

    def test_put_away_locked_or_a_deck_stay_hidden(self):
        self.assertFalse(drive(True, True, False, "mobile", "absent"))
        self.assertFalse(drive(True, False, True, "mobile", "absent"))
        # The input deck types: no field summons a second keyboard.
        self.assertFalse(drive(True, False, False, "virtual_input", "absent"))

    def test_dual_display_with_a_keyboard_hides(self):
        # The physical keyboard types; the field's summon does not draw
        # an OSK over the desktops.
        self.assertFalse(drive(True, False, False, "dual_display", "present"))

    def test_dual_display_without_one_keeps_the_summon(self):
        # A forced dual display with no keyboard (or an unreadable one)
        # keeps the way to type.
        self.assertTrue(drive(True, False, False, "dual_display", "absent"))
        self.assertTrue(drive(True, False, False, "dual_display", "unknown"))

    def test_mobile_with_a_keyboard_keeps_the_platform_rule(self):
        # duo-wc does not gate the mobile OSK on a physical keyboard —
        # the keyboard folds it client-side, the drive stays the field's.
        self.assertTrue(drive(True, False, False, "mobile", "present"))


class Lit(unittest.TestCase):
    def test_lit_on_its_panel_only(self):
        self.assertTrue(button_lit(True, False, "DSI-1", "DSI-1", False))
        self.assertFalse(button_lit(True, False, "DSI-1", "DSI-2", False))

    def test_hidden_is_not_lit(self):
        self.assertFalse(button_lit(False, False, "DSI-1", "DSI-1", False))
        self.assertFalse(button_lit(None, False, None, "DSI-1", False))

    def test_put_away_or_held_back_is_lit_nowhere(self):
        # squeekboard says visible (its start-up blink, or a tap beside the
        # field), duo-wc shows nothing: osk_away, no osk_output.
        self.assertFalse(button_lit(True, True, None, "DSI-1", False))
        self.assertFalse(button_lit(True, True, None, "DSI-2", False))

    def test_overview_open_lights_every_panel(self):
        self.assertTrue(button_lit(True, False, None, "DSI-1", False))
        self.assertTrue(button_lit(True, False, None, "DSI-2", False))

    def test_the_input_deck_is_lit_nowhere(self):
        # The laptop deck types: duo-wc shows no OSK (osk_output None, same
        # as the task overview's), the keyboard still says visible; the
        # greyed button does not claim it.
        self.assertFalse(button_lit(True, False, None, "DSI-1", True))
        self.assertFalse(button_lit(True, False, None, "DSI-2", True))
        self.assertFalse(button_lit(False, False, None, "DSI-1", True))

    def test_dual_display_lights_the_overlay(self):
        # The deck gone, a summoned OSK on this panel lights the button
        # again (deck=False: dual display or laptop off alike).
        self.assertTrue(button_lit(True, False, "DSI-2", "DSI-2", False))


class Tile(unittest.TestCase):
    def test_the_input_deck_greys_and_says_why(self):
        self.assertEqual(tile(True, True), (False, "Laptop mode"))
        self.assertEqual(tile(True, False), (False, "Laptop mode"))

    def test_off_the_deck_the_osk_state_shows(self):
        # Outside laptop mode and in dual display alike: the manual entry.
        self.assertEqual(tile(False, True), (True, "Shown"))
        self.assertEqual(tile(False, False), (True, "Hidden"))


class Button(unittest.TestCase):
    def test_shown_here_hides(self):
        h = History()
        h.note(10.0, True, "DSI-1")
        self.assertTrue(button_hides(h, 20.0, "DSI-1"))
        self.assertFalse(button_hides(h, 20.0, "DSI-2"))

    def test_the_tap_moving_the_keyboard_here_does_not_count(self):
        # Shown on DSI-2; the tap on DSI-1's bar moved the focus, and the
        # keyboard with it, 0.1 s before the click: it was not shown here.
        h = History()
        h.note(10.0, True, "DSI-2")
        h.note(20.0, True, "DSI-1")
        self.assertFalse(button_hides(h, 20.1, "DSI-1"))

    def test_the_tap_bringing_it_up_does_not_count(self):
        # Hidden; the tap focused a terminal, which brought it up just now.
        h = History()
        h.note(10.0, False, None)
        h.note(20.05, True, "DSI-1")
        self.assertFalse(button_hides(h, 20.15, "DSI-1"))

    def test_nothing_known_shows(self):
        self.assertFalse(button_hides(History(), 5.0, "DSI-1"))

    def test_repeats_are_not_stored(self):
        h = History()
        h.note(1.0, True, "DSI-1")
        h.note(2.0, True, "DSI-1")
        self.assertEqual(len(h.items), 1)


class MicAffordance(unittest.TestCase):
    """oskpolicy.mic_affordance -> (visible, sensitive, lit)."""

    def test_shows_and_works_where_the_osk_is(self):
        self.assertEqual(mic_affordance(True, False, "ready", True), (True, True, False))

    def test_hidden_without_the_osk(self):
        self.assertEqual(mic_affordance(False, False, "ready", True), (False, False, False))

    def test_hidden_while_the_deck_presents(self):
        # The deck's own voice key and strip dot cover it there (44.6);
        # in dual display (deck=False) the OSK's mic button is back.
        self.assertEqual(mic_affordance(True, True, "ready", True), (False, False, False))

    def test_a_voice_error_greys_it(self):
        self.assertEqual(mic_affordance(True, False, "error", True), (True, False, False))

    def test_a_helper_that_never_spawned_greys_it(self):
        self.assertEqual(mic_affordance(True, False, "ready", False), (True, False, False))

    def test_listening_lights_it(self):
        self.assertEqual(mic_affordance(True, False, "listening", True), (True, True, True))

    def test_no_state_is_just_ready(self):
        self.assertEqual(mic_affordance(True, False, "", True), (True, True, False))

    def test_a_secure_fields_im_greys_it(self):
        # A password field's keyboard-* cannot capture: no dead button.
        self.assertEqual(mic_affordance(True, False, "", True, "keyboard-us"), (True, False, False))

    def test_wowtype_and_no_im_stay_sensitive(self):
        # No IC reported yet is not a secure field (the affordance would
        # flicker at startup).
        self.assertEqual(mic_affordance(True, False, "", True, "wowtype"), (True, True, False))
        self.assertEqual(mic_affordance(True, False, "", True, ""), (True, True, False))


class MicRelease(unittest.TestCase):
    """oskpolicy.mic_releases: when the held helper key lets go."""

    def test_a_hidden_osk_releases(self):
        self.assertTrue(mic_releases(False, False, False))

    def test_the_input_deck_releases_the_osk_hold(self):
        # The watcher stays on for the deck's strip, but an OSK-owned
        # duo-vk-mic hold belongs to the typing surface the deck replaced.
        self.assertTrue(mic_releases(True, True, False, "osk"))

    def test_the_input_deck_keeps_its_own_hold(self):
        # V3.1's dedicated deck microphone uses the same helper: the gate
        # must not release it just because the deck is present.
        self.assertFalse(mic_releases(True, True, False, "deck"))

    def test_hiding_the_deck_releases_its_hold(self):
        self.assertTrue(mic_releases(True, False, False, "deck"))

    def test_the_lock_screen_releases(self):
        self.assertTrue(mic_releases(True, False, True))
        self.assertTrue(mic_releases(True, True, True))

    def test_a_visible_osk_keeps_the_hold(self):
        self.assertFalse(mic_releases(True, False, False))


class MicPress(unittest.TestCase):
    """oskpolicy.mic_presses: which IM a mic tap may hold Alt_R for."""

    def test_wowtype_presses(self):
        self.assertTrue(mic_presses("wowtype"))

    def test_a_secure_fields_im_does_not(self):
        # fcitx5 keeps IMs out of password fields; Alt_R there is dead.
        self.assertFalse(mic_presses("keyboard-us"))

    def test_no_im_does_not(self):
        self.assertFalse(mic_presses(""))


class Accessory(unittest.TestCase):
    """oskpolicy.accessory -> (shown, margin_bottom)."""

    def test_parks_above_the_measured_osk(self):
        # A 300 px OSK on an 800 px panel: the strip's bottom margin is
        # the OSK's whole height — its own exclusive zone is on top.
        self.assertEqual(accessory("DSI-1", "DSI-1", [0, 500, 800, 300], 800, None), (True, 300))

    def test_only_where_the_osk_is(self):
        self.assertEqual(accessory("DSI-2", "DSI-1", [0, 500, 800, 300], 800, None), (False, 0))
        self.assertEqual(accessory(None, "DSI-1", [0, 500, 800, 300], 800, None), (False, 0))

    def test_no_rect_measured_no_strip(self):
        # Never a guessed offset: the first frame the rect is missing,
        # there is nothing to park on.
        self.assertEqual(accessory("DSI-1", "DSI-1", None, 800, None), (False, 0))

    def test_a_missing_rect_keeps_the_last_margin(self):
        # The frame the keyboard remaps on a rotation is not a hide.
        self.assertEqual(accessory("DSI-1", "DSI-1", None, 800, 300), (True, 300))

    def test_a_negative_gap_clamps(self):
        self.assertEqual(accessory("DSI-1", "DSI-1", [0, 900, 800, 50], 800, None), (True, 0))


if __name__ == "__main__":
    unittest.main()
