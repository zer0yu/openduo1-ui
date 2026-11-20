import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from duoshell import voicemodel as vs  # noqa: E402

# A source-outputs list as `pactl -f json list source-outputs` sends it.
OUTPUTS = [
    {
        "index": 88,
        "properties": {
            "application.name": "pw-record",
            "node.name": "pw-record",
            "media.class": "Stream/Input/Audio",
        },
    }
]


class Names(unittest.TestCase):
    def test_the_strip_names_what_fcitx5_reports(self):
        self.assertEqual(vs.im_display("wowtype"), "WowType 拼音")
        self.assertEqual(vs.im_display("wowtype", "zh"), "WowType 拼音·中")
        self.assertEqual(vs.im_display("wowtype", "en"), "WowType 拼音·EN")
        self.assertEqual(vs.im_display("wowtype", "??"), "WowType 拼音")
        self.assertEqual(vs.im_display("rime"), "rime")
        # A plain keyboard engine repeats the strip's layout cell: nothing.
        self.assertEqual(vs.im_display("keyboard-us"), "")
        self.assertEqual(vs.im_display(""), "")

    def test_a_capture_is_fcitx5s_when_named_so(self):
        self.assertFalse(vs.listening(OUTPUTS))
        fcitx = OUTPUTS + [
            {
                "index": 90,
                "properties": {
                    "application.name": "fcitx5",
                    "node.name": "alsa_capture.fcitx5",
                    "media.class": "Stream/Input/Audio",
                },
            }
        ]
        self.assertTrue(vs.listening(fcitx))
        self.assertFalse(vs.listening([]))
        self.assertFalse(vs.listening(None))

    def test_voice_state_needs_wowtype_and_its_model(self):
        self.assertEqual(vs.voice_state("keyboard-us", False, True), "")
        self.assertEqual(vs.voice_state("wowtype", True, False), "listening")
        self.assertEqual(vs.voice_state("wowtype", False, True), "ready")
        self.assertEqual(vs.voice_state("wowtype", True, True), "listening")
        self.assertEqual(vs.voice_state("wowtype", False, False), "")


if __name__ == "__main__":
    unittest.main()
