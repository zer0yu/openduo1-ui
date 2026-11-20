"""The Laptop page under GTK 4 + libadwaita (tests/run-gtk.sh): a made-up
compositor and voice-path state, laid out at one panel's size (538 x 757),
its rows checked and a picture saved to $OUT. Exit code 0 when everything
is there. (Broadway draws no icon cache here: icons show as missing.)"""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gsk, Gtk  # noqa: E402

OUT = os.environ.get("OUT", "/tmp")

WC_STATE = {
    "laptop": {
        "on": True,
        "auto": False,
        "deck": "full",
        "desk": "DSI-2",
        "keys": "DSI-1",
        "keys_pref": "DSI-2",
    },
    "keyboard": {
        "active": 1,
        "layouts": [
            {"layout": "hu", "variant": ""},
            {"layout": "us", "variant": ""},
        ],
    },
}

SOURCES = [
    ("alsa_input.platform-sound.voice", "Internal microphone"),
    ("alsa_input.usb.headset", "Headset microphone"),
]


def render(widget, path, background=None):
    for _ in range(20):
        w, h = widget.get_width(), widget.get_height()
        paintable = Gtk.WidgetPaintable.new(widget)
        snap = Gtk.Snapshot()
        if background:
            bg = Gdk.RGBA()
            bg.parse(background)
            snap.append_color(bg, Graphene.Rect().init(0, 0, w, h))
        paintable.snapshot(snap, w, h)
        node = snap.to_node()
        if node is not None:
            break
        spin(200)
    r = Gsk.CairoRenderer()
    r.realize_for_display(Gdk.Display.get_default())
    tex = r.render_texture(node, None)
    tex.save_to_png(path)
    r.unrealize()


def texts(widget, out=None):
    out = [] if out is None else out
    if isinstance(widget, Gtk.Label):
        out.append(widget.get_label())
    if isinstance(widget, Adw.PreferencesRow):
        out.append(widget.get_title())
        if isinstance(widget, Adw.ActionRow) and widget.get_subtitle():
            out.append(widget.get_subtitle())
    child = widget.get_first_child()
    while child is not None:
        texts(child, out)
        child = child.get_next_sibling()
    return out


def spin(ms):
    end = time.monotonic() + ms / 1000.0
    ctx = GLib.MainContext.default()
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.01)


def main():
    from duosettings import laptoppage
    from duosettings import main as dmain

    # The compositor's and the voice path's state, made up: the page reads
    # them through system.*, patched on the shared module.
    laptoppage.system.wc_state = lambda: WC_STATE
    laptoppage.system.bus_name_owned = lambda name: True
    laptoppage.system.wowtype_mode = lambda: "zh"
    laptoppage.system.capturing = lambda: False
    laptoppage.system.sources = lambda: SOURCES
    laptoppage.system.default_source = lambda: SOURCES[0][0]
    laptoppage.system.set_default_source = lambda name: True
    ran = []
    laptoppage.run_async = lambda argv, done=None: ran.append(argv)

    app = Adw.Application(
        application_id="org.duo2os.SettingsTest", flags=Gio.ApplicationFlags.NON_UNIQUE
    )
    failures = []
    state = {}

    def activate(a):
        css = Gtk.CssProvider()
        css.load_from_string(dmain.CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        win = dmain.Window(a)
        win.set_default_size(538, 757)
        win.present()
        state["win"] = win

    app.connect("activate", activate)
    app.register(None)
    app.activate()
    spin(800)
    win = state["win"]
    page = next(p for p in win.pages if p.get_tag() == "LaptopPage")
    win.open(page)
    spin(1500)
    render(win, os.path.join(OUT, "laptop-page.png"))
    t = texts(win)
    for want in (
        "Laptop mode",
        "Turn on in the laptop posture",
        "Input deck",
        "Keyboard",
        "Layout",
        "English (US)",
        "Key feedback",
        "Haptic feedback",
        "Voice input",
        "Voice key",
        "Right Alt",
        "WowType",
        "Ready · 中",
        "Microphone",
        "Internal microphone",
        "Now",
        "Desktop on the right screen, keyboard on the left",
    ):
        if want not in t:
            failures.append("missing text: %r" % want)
    if page.haptic.get_active() or page.haptic.get_sensitive():
        failures.append("the haptic switch should be off and insensitive")
    if ran:
        failures.append("refresh must not send commands: %r" % (ran,))
    for f in failures:
        print("FAIL:", f, file=sys.stderr)
    if not failures:
        print("laptop-page.png: all rows rendered and no command sent")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
