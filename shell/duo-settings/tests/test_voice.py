"""duosettings/voice.py — the Laptop page's voice rows' pure text."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from duosettings import voice  # noqa: E402


class Status(unittest.TestCase):
    def test_capturing_with_wowtype_is_listening(self):
        self.assertEqual(voice.status(True, True, "zh", True), ("listening", ""))

    def test_wowtype_ready_carries_its_mode(self):
        self.assertEqual(voice.status(True, True, "zh", False), ("ready", "中"))
        self.assertEqual(voice.status(True, True, "en", False), ("ready", "EN"))

    def test_a_mode_we_do_not_know_shows_as_is(self):
        self.assertEqual(voice.status(True, True, "ja", False), ("ready", "ja"))

    def test_no_fcitx_or_no_wowtype_is_off(self):
        self.assertEqual(voice.status(False, True, "zh", False), ("off", ""))
        self.assertEqual(voice.status(True, False, None, False), ("off", ""))
        self.assertEqual(voice.status(False, False, None, False), ("off", ""))

    def test_a_stray_capture_without_wowtype_is_not_listening(self):
        self.assertEqual(voice.status(True, False, None, True), ("off", ""))


class SourceNames(unittest.TestCase):
    SOURCES = [
        ("alsa_input.mic1", "Built-in microphone"),
        ("alsa_input.mic2", "Headset microphone"),
    ]

    def test_labels_names_and_the_default(self):
        labels, names, selected = voice.source_names(self.SOURCES, "alsa_input.mic2")
        self.assertEqual(labels, ["Built-in microphone", "Headset microphone"])
        self.assertEqual(names, ["alsa_input.mic1", "alsa_input.mic2"])
        self.assertEqual(selected, 1)

    def test_no_sources(self):
        self.assertEqual(voice.source_names([], None), ([], [], 0))

    def test_a_default_not_in_the_list_selects_the_first(self):
        _l, _n, selected = voice.source_names(self.SOURCES, "gone")
        self.assertEqual(selected, 0)


if __name__ == "__main__":
    unittest.main()
