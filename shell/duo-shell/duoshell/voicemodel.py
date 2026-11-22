"""The pure rules for the voice input state on laptop mode's toolbar
(voicestatus.py has the PipeWire and fcitx5 watching)."""

import glob
import os

# What the strip names the engines it knows. `keyboard-us` is not a
# state of its own any more; it still shows while a password field
# reports it (fcitx5 keeps IMs out of those).
IM_NAMES = {"keyboard-us": "English", "wowtype": "WowType 拼音"}

# An engine's language mode (WowType's org.wowtype.Input1.Mode): the
# "中/EN" half of the input state — the XKB layout cell is the other.
MODES = {"zh": "中", "en": "EN"}


def im_display(name, mode=""):
    """The strip's text for an input method's unique name and mode."""
    if not name:
        return ""
    if name.startswith("keyboard-") and name != "keyboard-us":
        text = "Keyboard %s" % name[len("keyboard-") :].upper()
    else:
        text = IM_NAMES.get(name, name)
    if mode in MODES:
        text = "%s·%s" % (text, MODES[mode])
    return text


def next_mode(mode=""):
    """The strip button's toggle: WowType 中 <-> WowType EN. The input
    method stays wowtype; only its Mode flips. A lost or unknown mode
    enters at EN — the deterministic default."""
    return "zh" if mode == "en" else "en"


# The OSK accessory strip's mode cell (accessory.py): the engine's name
# and the long form of its mode, the approved bar's text.
ACCESSORY_MODES = {"zh": "中文", "en": "EN"}


def accessory_mode(im, mode=""):
    """The strip's left cell: "WowType · 中文" / "WowType · EN"; the
    engine's own display name for a field's non-WowType IM."""
    if im == "wowtype":
        return "WowType · %s" % ACCESSORY_MODES.get(mode, "…")
    return im_display(im, mode) or "…"


def accessory_action(im, mode=""):
    """The strip's mode button: the WowType mode a tap switches to
    (next_mode, SetMode — the engine never changes). Hidden while a
    field's own IM is not WowType's: Mode means nothing to it."""
    if im not in ("", "wowtype"):
        return ""
    return "切换到中文" if next_mode(mode) == "zh" else "切换到 EN"


def listening(outputs):
    """True when any capture stream belongs to fcitx5 (the voice mic)."""
    for out in outputs or []:
        props = out.get("properties") or {}
        names = (props.get("application.name") or "", props.get("node.name") or "")
        if any("fcitx5" in n for n in names):
            return True
    return False


def model_present(data_dir):
    """WowType's speech model downloaded (XDG_DATA_HOME/wowtype/wtlocal)."""
    root = os.path.join(data_dir or "", "wowtype", "wtlocal")
    return bool(glob.glob(os.path.join(root, "*.onnx*")))


def mic_present(sources):
    """A real capture device exists: a source that is not an output's
    monitor (this PipeWire reports monitor_of_sink as null for both)."""
    return any(not (s.get("name") or "").endswith(".monitor") for s in sources or [])


def voice_state(im, is_listening, has_model, wow_up=True, mic=True, fcitx_ok=True):
    """(state, reason) for the strip's dot: '' shows nothing, 'ready' a
    dim dot, 'listening' red while fcitx5 captures, 'error' amber with
    the reason for the middle cell. Transcribing and recognition
    failures never leave WowType — there is no signal to show them."""
    if not fcitx_ok:
        return "error", "ime"
    if im != "wowtype":
        return "", ""
    if is_listening:
        return "listening", ""
    if not wow_up:
        return "error", "service"
    if not has_model:
        return "error", "model"
    if not mic:
        return "error", "mic"
    return "ready", ""


__all__ = [
    "accessory_action",
    "accessory_mode",
    "im_display",
    "listening",
    "mic_present",
    "model_present",
    "next_mode",
    "voice_state",
]
