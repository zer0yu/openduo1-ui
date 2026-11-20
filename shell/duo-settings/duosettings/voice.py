"""The Laptop page's voice rows' text — pure (translated in the page).

The same signals the shell's strip reads, asked the same way:
`org.fcitx.Fcitx5` and `org.wowtype.Input` owned on the session bus
(`busctl status` does not activate), WowType's `Mode` while it answers,
and an `fcitx5` capture stream in PipeWire while it listens.

WowType's bus surface has no transcribing or recognition-failed signal:
what the page can say is what the bus shows — the strip's README section
says why.
"""

# WowType's Mode values to what its own UI calls them (the deck's strip
# shows "拼音·中"/"·EN" likewise).
MODES = {"zh": "中", "en": "EN"}


def status(fcitx_owned, wow_owned, wow_mode, capturing):
    """(value, detail): the WowType row's short state text — 'listening',
    'ready', or 'off' — and the language mode to annotate it with."""
    if capturing and wow_owned:
        return "listening", ""
    if not fcitx_owned or not wow_owned:
        return "off", ""
    return "ready", MODES.get(wow_mode or "", wow_mode or "")


def source_names(sources, default):
    """(labels, names, selected) for the Microphone combo: the real
    microphones' descriptions, their node names, the default's index.
    No sources: empty lists; the page hides the row."""
    labels = [desc for _name, desc in sources]
    names = [name for name, _desc in sources]
    selected = names.index(default) if default in names else 0
    return labels, names, selected
