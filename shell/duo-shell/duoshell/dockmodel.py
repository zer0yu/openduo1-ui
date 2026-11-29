"""What the dock shows: pinned apps, then running apps that are not pinned.
Pure (tests/test_dockmodel.py); dock.py draws it.

Apps are named by their desktop file id (`foot.desktop`). A window's
Wayland app id (`foot`, `org.gnome.TextEditor`) is matched to a desktop file
by id, then by StartupWMClass, then by the executable's name; a window
nothing matches still shows (by its app id, with a generic icon).

The pinned list lives in ~/.config/duo-shell/dock.json ({"pinned": [...]}).
"""

import json
import os

from . import posematrix

# Pinned when the user has not chosen yet: the first of these that exist.
DEFAULT_PINNED = [
    "foot.desktop",
    "org.gnome.Console.desktop",
    "org.gnome.TextEditor.desktop",
    "org.gnome.Nautilus.desktop",
    "firefox-esr.desktop",
    "firefox.desktop",
    "org.gnome.Epiphany.desktop",
]
MAX_DEFAULT = 4


def config_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "duo-shell", "dock.json")


def default_pinned(available):
    return [d for d in DEFAULT_PINNED if d in available][:MAX_DEFAULT]


def load_pinned(path, available):
    """The saved list (apps no longer installed dropped), else the defaults."""
    try:
        with open(path) as f:
            data = json.load(f)
        pinned = data.get("pinned")
        if isinstance(pinned, list):
            return [d for d in pinned if isinstance(d, str) and d in available]
    except (OSError, ValueError, AttributeError):
        pass
    return default_pinned(available)


def save_pinned(path, pinned):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {}
    try:
        with open(path) as f:
            old = json.load(f)
        if isinstance(old, dict):
            data = old
    except (OSError, ValueError):
        pass
    data["pinned"] = list(pinned)
    tmp = path + ".new"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def load_visibility(path):
    """The desktop Dock visibility mode saved beside the pins; auto by default."""
    try:
        with open(path) as f:
            data = json.load(f)
        mode = data.get("visibility")
        if mode in ("auto", "always", "hidden"):
            return mode
    except (OSError, ValueError, AttributeError):
        pass
    return "auto"


def save_visibility(path, mode):
    """Persist the desktop Dock visibility mode without dropping the pins."""
    if mode not in ("auto", "always", "hidden"):
        mode = "auto"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {}
    try:
        with open(path) as f:
            old = json.load(f)
        if isinstance(old, dict):
            data = old
    except (OSError, ValueError):
        pass
    data["visibility"] = mode
    tmp = path + ".new"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def _load_key(path, key, allowed, default):
    try:
        with open(path) as f:
            data = json.load(f)
        value = data.get(key)
        if value in allowed:
            return value
    except (OSError, ValueError, AttributeError):
        pass
    return default


def _save_key(path, key, value, allowed, default):
    if value not in allowed:
        value = default
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {}
    try:
        with open(path) as f:
            old = json.load(f)
        if isinstance(old, dict):
            data = old
    except (OSError, ValueError):
        pass
    data[key] = value
    tmp = path + ".new"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def load_edge(path):
    """The desktop Dock edge, bottom unless the owner chose left."""
    return _load_key(path, "edge", ("bottom", "left"), "bottom")


def save_edge(path, edge):
    _save_key(path, "edge", edge, ("bottom", "left"), "bottom")


def load_target(path):
    """The Dock output target: auto (the default), dsi2, dsi1 or dp1."""
    return _load_key(path, "target", ("auto", "dsi2", "dsi1", "dp1"), "auto")


def save_target(path, target):
    _save_key(path, "target", target, ("auto", "dsi2", "dsi1", "dp1"), "auto")


def toggle_pin(pinned, desktop_id):
    """The list with `desktop_id` pinned (at the end) or unpinned."""
    if desktop_id in pinned:
        return [d for d in pinned if d != desktop_id]
    return list(pinned) + [desktop_id]


def match_app(app_id, index):
    """The desktop id for a window's app id. `index` maps desktop id ->
    (StartupWMClass or None, executable basename or None)."""
    if not app_id:
        return None
    want = app_id.lower()
    for desktop_id in index:
        if desktop_id.lower() == want + ".desktop":
            return desktop_id
    for desktop_id, (wm_class, _exe) in index.items():
        if wm_class and wm_class.lower() == want:
            return desktop_id
    for desktop_id, (_wm, exe) in index.items():
        if exe and exe.lower() == want:
            return desktop_id
    return None


class Item:
    def __init__(self, desktop_id, app_id, pinned, running):
        self.desktop_id = desktop_id
        self.app_id = app_id
        self.pinned = pinned
        self.running = running

    def key(self):
        return self.desktop_id or "app:" + (self.app_id or "")

    def __repr__(self):
        return "Item(%r, %r, pinned=%r, running=%r)" % (
            self.desktop_id,
            self.app_id,
            self.pinned,
            self.running,
        )


def signature(items):
    """What a dock row shows, to compare: the same signature means the
    buttons on screen are still right (a window's title or the stacking of
    windows of one app changed nothing the dock shows)."""
    return tuple((i.desktop_id, i.app_id, i.pinned, i.running) for i in items)


def items(pinned, windows, index):
    """Dock items: every pinned app (running or not), then the running ones
    that are not pinned, newest window first. `windows` is duo-wc's list
    (back to front, dicts with app_id)."""
    running = []  # (desktop_id or None, app_id), newest first, unique
    seen = set()
    for w in reversed(windows or []):
        app_id = w.get("app_id")
        desktop_id = match_app(app_id, index)
        key = desktop_id or "app:" + (app_id or "")
        if key in seen or not app_id:
            continue
        seen.add(key)
        running.append((desktop_id, app_id))
    running_by_desktop = {d: a for d, a in running if d}
    out = [Item(d, running_by_desktop.get(d), True, d in running_by_desktop) for d in pinned]
    for desktop_id, app_id in running:
        if desktop_id and desktop_id in pinned:
            continue
        out.append(Item(desktop_id, app_id, False, True))
    return out


def is_external(output):
    """An external display (a monitor or a TV on the USB-C port), not one of
    the phone's panels (DSI-1, DSI-2)."""
    return bool(output) and not output.startswith("DSI-")


def _laptop(state):
    lt = (state or {}).get("laptop")
    return lt if isinstance(lt, dict) and lt.get("on") else None


def _mirrors(state, output):
    """Whether duo-wc uses this display as a mirror of the phone (not a
    desk: displaymodel.py)."""
    d = (state or {}).get("displays")
    for c in (d.get("connected") or []) if isinstance(d, dict) else []:
        if isinstance(c, dict) and c.get("output") == output:
            return c.get("use") == "mirror"
    return False


def is_desk(state, output):
    """A desk (windows float there, a taskbar stands): an external display
    in use as a desk (not one that mirrors the phone), or a laptop-mode
    desktop panel. With a physical keyboard the keys panel is a desktop too;
    only the deck's virtual-input presentation excludes it."""
    lt = _laptop(state)
    laptop_desk = lt is not None and lt.get("desk") == output
    laptop_keys_desktop = (
        lt is not None
        and lt.get("keys") == output
        and (lt.get("keyboard") == "present" or bool(lt.get("deck_suspended")))
    )
    return (
        (is_external(output) and not _mirrors(state, output)) or laptop_desk or laptop_keys_desktop
    )


def is_laptop_keys(state, output):
    """Laptop mode's keyboard panel: duo-wc shows its keys there, no dock.
    While a hardware keyboard is plugged the deck is suspended and the
    panel is a normal workspace — a dock may stand on it then."""
    lt = _laptop(state)
    return lt is not None and lt.get("keys") == output and not lt.get("deck_suspended")


def windows_on(windows, output, state=None):
    """The windows a dock lists: on a desk only its own (the desk's
    taskbar), on a panel all of them."""
    windows = windows or []
    if not (is_external(output) or is_desk(state, output)):
        return windows
    return [
        w
        for w in windows
        if isinstance(w.get("placement"), dict) and w["placement"].get("output") == output
    ]


def wanted(state, output):
    """The dock a panel shows on its own, from duo-wc's state: "overview"
    while the task overview is open there (lit), "home" while the panel shows
    the home screen (no window on it), else None. In span there is no
    standing taskbar any more (the owner, 2026-11-07): the dock peeks on a
    short swipe up, as on every other pose. A desk (an external display,
    laptop mode's desk panel) has it standing as a taskbar while it is lit,
    except under a fullscreen window and while the phone is locked; laptop
    mode's keyboard panel has none."""
    state = state or {}
    if output not in (state.get("lit") or []):
        return None
    if is_laptop_keys(state, output) or _mirrors(state, output):
        return None  # duo-wc draws its keys there / the phone's panels there
    if output == state.get("osk_output"):
        return None  # the on-screen keyboard and its accessory strip are there
    if is_desk(state, output):
        if state.get("locked") or output in (state.get("fullscreen") or []):
            return None
        return "taskbar"
    if posematrix.role(state, output) == "upper":
        # Stacked dual landscape (spec 9.3, P3): one Dock, on the lower
        # panel's outer bottom edge - never duplicated on both panels.
        return None
    if state.get("overview"):
        return "overview"
    if output in (state.get("home") or []) and not state.get("locked"):
        return "home"
    return None


def _layout_positions(state):
    """Output name -> (x, y) from the cached get_outputs geometry."""
    outputs = (state or {}).get("outputs")
    if isinstance(outputs, dict):
        outputs = outputs.get("outputs")
    pos = {}
    for out in outputs or []:
        if isinstance(out, dict) and out.get("name"):
            pos[out["name"]] = (out.get("x") or 0, out.get("y") or 0)
    return pos


def selected_desk(state, outputs):
    """The one output the floating desktop Dock may use.

    Laptop mode's explicit desk wins. Otherwise the first desk in layout
    order (left to right, then top to bottom) is a deterministic fallback;
    the caller still applies wanted()'s lit/lock/fullscreen exclusions.
    """
    names = [n for n in outputs or [] if n]
    lt = _laptop(state)
    if lt is not None:
        keyboard = lt.get("keyboard") == "present" or bool(lt.get("deck_suspended"))
        if keyboard and lt.get("keys") in names:
            return lt.get("keys")
        if lt.get("desk") in names:
            return lt.get("desk")
    pos = _layout_positions(state)
    desks = [n for n in names if is_desk(state, n)]
    desks.sort(key=lambda n: (pos.get(n, (0, 0))[0], pos.get(n, (0, 0))[1], n))
    return desks[0] if desks else None


def may_peek(state, output):
    """Whether a short swipe may show the dock on a panel: lit, and no
    fullscreen window (a video) in front there; then the dock never shows.
    Not where the keyboard is either — a peek would land on the accessory
    strip and the OSK's own keys."""
    state = state or {}
    if (
        output not in (state.get("lit") or [])
        or is_laptop_keys(state, output)
        or _mirrors(state, output)
        or output == state.get("osk_output")
    ):
        return False
    return output not in (state.get("fullscreen") or [])
