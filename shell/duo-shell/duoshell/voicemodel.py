"""The pure rules for the voice input state on laptop mode's toolbar
(voicestatus.py has the PipeWire and fcitx5 watching)."""

import glob
import os

# What the strip names the engines it knows; a keyboard-* engine only
# repeats what the strip's own layout cell says, so it shows nothing.
IM_NAMES = {"wowtype": "WowType 拼音"}

# An engine's language mode (WowType's org.wowtype.Input1.Mode): the
# "中/EN" half of the input state — the XKB layout cell is the other.
MODES = {"zh": "中", "en": "EN"}


def im_display(name, mode=""):
    """The strip's text for an input method's unique name and mode."""
    if not name or name.startswith("keyboard-"):
        return ""
    text = IM_NAMES.get(name, name)
    if mode in MODES:
        text = "%s·%s" % (text, MODES[mode])
    return text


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


def voice_state(im, is_listening, has_model):
    """'' (nothing to show), 'ready' or 'listening' for the strip's dot."""
    if im == "wowtype":
        return "listening" if is_listening else ("ready" if has_model else "")
    return ""


__all__ = ["im_display", "listening", "model_present", "voice_state"]
