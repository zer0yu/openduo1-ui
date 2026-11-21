import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from duoshell import keyboardmodel as km  # noqa: E402

# The image's default (90_duo2-os.gschema.override).
DEFAULT = [("xkb", "us"), ("ibus", "presage:en")]
# What a v1.3 install had: Hungarian first.
OLD = [("xkb", "hu"), ("ibus", "presage:en")]


class Layouts(unittest.TestCase):
    def test_the_system_list_as_xkb_layouts(self):
        self.assertEqual(km.layouts(DEFAULT), [("us", "")])
        self.assertEqual(
            km.layouts([("xkb", "de+nodeadkeys"), ("xkb", "us")]),
            [("de", "nodeadkeys"), ("us", "")],
        )
        # Word completion on the US layout next to the US layout: once.
        self.assertEqual(km.layouts([("xkb", "us"), ("ibus", "presage:en")]), [("us", "")])
        # Other input methods are no layouts; xkb has four groups.
        self.assertEqual(km.layouts([("ibus", "anthy"), ("xkb", "fr")]), [("fr", "")])
        five = [("xkb", n) for n in ("us", "de", "gb", "fr", "it")]
        self.assertEqual(len(km.layouts(five)), 4)
        self.assertEqual(km.layouts(None), [])
        self.assertEqual(km.layouts([("xkb",), "junk"]), [])

    def test_what_duo_wc_gets(self):
        self.assertEqual(km.request_args(OLD), {"layouts": "hu,us", "variants": ""})
        self.assertEqual(km.request_args(DEFAULT), {"layouts": "us", "variants": ""})
        self.assertEqual(
            km.request_args([("xkb", "de+nodeadkeys"), ("xkb", "us")]),
            {"layouts": "de,us", "variants": "nodeadkeys,"},
        )
        self.assertIsNone(km.request_args([]))

    def test_sent_only_when_duo_wc_differs(self):
        wc = {
            "keyboard": {
                "layouts": [{"layout": "us", "variant": ""}],
                "active": 0,
            }
        }
        self.assertFalse(km.needs_push(DEFAULT, wc))
        self.assertTrue(km.needs_push(OLD, wc))
        self.assertTrue(km.needs_push(DEFAULT, None))
        self.assertFalse(km.needs_push([], None))

    def test_a_picked_layout_is_added_once(self):
        self.assertEqual(km.with_added(DEFAULT, "de"), DEFAULT + [("xkb", "de")])
        self.assertEqual(
            km.with_added(DEFAULT, "de", "nodeadkeys"), DEFAULT + [("xkb", "de+nodeadkeys")]
        )
        # US is there already: the word completion's layout too.
        self.assertIsNone(km.with_added(DEFAULT, "us"))
        self.assertIsNone(km.with_added(DEFAULT, ""))
        self.assertIsNone(km.with_added(DEFAULT, "d e"))

    def test_names_in_their_own_language(self):
        self.assertEqual(km.name("de"), "Deutsch")
        self.assertEqual(km.name("de", "nodeadkeys"), "Deutsch (nodeadkeys)")
        self.assertEqual(km.name("hu"), "HU")
        self.assertEqual(km.name("xx"), "XX")


class Migrate(unittest.TestCase):
    def test_hungarian_goes_us_stays(self):
        # The v1.3 default drops Hungarian; no xkb layout is left then, so
        # `us` is inserted before the word-completion source.
        self.assertEqual(km.migrated(OLD), [("xkb", "us"), ("ibus", "presage:en")])
        self.assertEqual(km.layouts(km.migrated(OLD)), [("us", "")])
        # Nothing Hungarian: unchanged.
        self.assertEqual(km.migrated(DEFAULT), DEFAULT)
        self.assertEqual(km.migrated(None), [("xkb", "us")])

    def test_other_layouts_and_variants_survive(self):
        mixed = [("xkb", "hu"), ("xkb", "de+nodeadkeys"), ("xkb", "fr"), ("ibus", "presage:en")]
        self.assertEqual(
            km.migrated(mixed),
            [("xkb", "de+nodeadkeys"), ("xkb", "fr"), ("ibus", "presage:en")],
        )
        # Only Hungarian: US fills the emptied list; a variant goes too.
        self.assertEqual(km.migrated([("xkb", "hu")]), [("xkb", "us")])
        self.assertEqual(km.migrated([("xkb", "hu+nodeadkeys")]), [("xkb", "us")])
        # Word completion alone types US but is no xkb entry: `us` is
        # inserted before it.
        self.assertEqual(
            km.migrated([("ibus", "presage:en")]), [("xkb", "us"), ("ibus", "presage:en")]
        )


if __name__ == "__main__":
    unittest.main()
