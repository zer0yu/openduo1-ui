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
        # The plain keyboard engine still shows while a password field
        # reports it.
        self.assertEqual(vs.im_display("keyboard-us"), "English")
        self.assertEqual(vs.im_display("keyboard-hu"), "Keyboard HU")
        self.assertEqual(vs.im_display(""), "")

    def test_the_strip_button_toggles_the_mode(self):
        self.assertEqual(vs.next_mode("zh"), "en")
        self.assertEqual(vs.next_mode("en"), "zh")
        # A lost or unknown mode enters at EN — the deterministic
        # default; the IM itself stays wowtype.
        self.assertEqual(vs.next_mode(""), "en")
        self.assertEqual(vs.next_mode("??"), "en")

    def test_the_accessory_strip_names_the_mode(self):
        # The approved bar's left cell: the long mode names, not the
        # laptop strip's 中/EN halves.
        self.assertEqual(vs.accessory_mode("wowtype", "zh"), "WowType · 中文")
        self.assertEqual(vs.accessory_mode("wowtype", "en"), "WowType · EN")
        self.assertEqual(vs.accessory_mode("wowtype", "??"), "WowType · …")
        # A field's own IM shows as itself; Mode means nothing to it.
        self.assertEqual(vs.accessory_mode("keyboard-us", ""), "English")
        self.assertEqual(vs.accessory_mode("", ""), "…")

    def test_the_accessory_strip_switches_the_mode(self):
        # The action names the target mode (SetMode, same engine).
        self.assertEqual(vs.accessory_action("wowtype", "zh"), "切换到 EN")
        self.assertEqual(vs.accessory_action("wowtype", "en"), "切换到中文")
        self.assertEqual(vs.accessory_action("wowtype", ""), "切换到 EN")
        # keyboard-us and friends have no Mode: no button to promise one.
        self.assertEqual(vs.accessory_action("keyboard-us", ""), "")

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
