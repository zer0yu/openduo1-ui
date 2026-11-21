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
        # The plain keyboard engine is a strip button state now.
        self.assertEqual(vs.im_display("keyboard-us"), "English")
        self.assertEqual(vs.im_display("keyboard-hu"), "Keyboard HU")
        self.assertEqual(vs.im_display(""), "")

    def test_the_strip_button_cycle(self):
        self.assertEqual(vs.next_im("keyboard-us"), ("wowtype", "zh"))
        self.assertEqual(vs.next_im("keyboard-hu"), ("wowtype", "zh"))
        self.assertEqual(vs.next_im("wowtype", "zh"), ("wowtype", "en"))
        self.assertEqual(vs.next_im("wowtype", "en"), ("keyboard-us", ""))
        # An engine outside the cycle enters it at WowType 中; a lost mode
        # is treated like EN (back to the keyboard).
        self.assertEqual(vs.next_im("rime"), ("wowtype", "zh"))
        self.assertEqual(vs.next_im("wowtype", ""), ("keyboard-us", ""))

    def test_the_input_language_keys_compact_tag(self):
        # WowType modes take over the cap; a keyboard engine leaves it to
        # the layout's own name.
        self.assertEqual(vs.lang_tag("wowtype", "zh"), "中")
        self.assertEqual(vs.lang_tag("wowtype", "en"), "EN")
        self.assertEqual(vs.lang_tag("wowtype"), "中")
        self.assertEqual(vs.lang_tag("keyboard-us"), "")
        self.assertEqual(vs.lang_tag(""), "")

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

    def test_a_real_mic_is_a_source_that_is_not_a_monitor(self):
        # This PipeWire leaves monitor_of_sink null for both kinds, so the
        # name tells them apart (device finding, documented in the code).
        self.assertTrue(vs.mic_present([{"name": "alsa_input.HiFi__Mic__source"}]))
        self.assertTrue(
            vs.mic_present(
                [
                    {"name": "alsa_output.HiFi__Speaker__sink.monitor"},
                    {"name": "alsa_input.HiFi__Mic__source"},
                ]
            )
        )
        self.assertFalse(vs.mic_present([{"name": "duo_speaker_tuned.monitor"}]))
        self.assertFalse(vs.mic_present([]))
        self.assertFalse(vs.mic_present(None))

    def test_voice_state_needs_wowtype_and_its_model(self):
        self.assertEqual(vs.voice_state("keyboard-us", False, True), ("", ""))
        self.assertEqual(vs.voice_state("wowtype", True, False), ("listening", ""))
        self.assertEqual(vs.voice_state("wowtype", False, True), ("ready", ""))
        self.assertEqual(vs.voice_state("wowtype", True, True), ("listening", ""))
        self.assertEqual(vs.voice_state("wowtype", False, False), ("error", "model"))

    def test_errors_report_the_broken_part(self):
        # A capture stream wins: it means the path already works.
        self.assertEqual(
            vs.voice_state("wowtype", True, False, wow_up=False, mic=False),
            ("listening", ""),
        )
        self.assertEqual(
            vs.voice_state("wowtype", False, True, wow_up=False),
            ("error", "service"),
        )
        self.assertEqual(
            vs.voice_state("wowtype", False, True, mic=False),
            ("error", "mic"),
        )
        self.assertEqual(
            vs.voice_state("wowtype", False, True),
            ("ready", ""),
        )

    def test_fcitx5_down_is_an_error_not_silence(self):
        # When the input method call itself fails the strip must explain,
        # even with no IM name in hand (device-observed behaviour).
        self.assertEqual(
            vs.voice_state("", False, True, fcitx_ok=False),
            ("error", "ime"),
        )
        self.assertEqual(
            vs.voice_state("keyboard-us", False, True, fcitx_ok=False),
            ("error", "ime"),
        )


if __name__ == "__main__":
    unittest.main()
