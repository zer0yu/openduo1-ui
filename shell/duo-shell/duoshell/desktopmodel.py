"""Desktop-shell policy that does not need GTK.

The laptop desktop is not the mobile shell with another menu on top. These
pure rules own surface exclusivity, Dock output ownership, launcher search,
window actions, calendar shaping and the contrast hysteresis. GTK surfaces
and the compositor-facing code consume them; tests run without a display.
"""

import calendar
import datetime
import os
import subprocess

from . import dockmodel, laptopmodel

PRIMARY_SURFACES = ("launcher", "control_center", "calendar", "overflow")
TRANSIENT_SURFACES = ("window_preview", "context_menu")
DOCK_EDGES = ("bottom", "left")
DOCK_TARGETS = ("auto", "dsi2", "dsi1", "dp1")


def normalize_edge(value):
    return value if value in DOCK_EDGES else "bottom"


def next_edge(value):
    return "left" if normalize_edge(value) == "bottom" else "bottom"


def normalize_target(value):
    return value if value in DOCK_TARGETS else "auto"


def dock_output(state, outputs, target="auto"):
    """The one output the global Dock may use.

    Auto is the laptop contract: without a typing keyboard the Input Deck is
    on DSI-1 and the Dock is on laptop mode's desk (DSI-2); when a physical
    keyboard resolves the layout to dual-display, the Dock migrates to the
    keys/input-deck panel (DSI-1). Pointer devices never enter this rule.
    Outside laptop mode the first real desk in layout order is deterministic
    fallback. A manual target is honoured only while it is actually a desk.
    """
    names = [n for n in outputs or [] if n]
    target = normalize_target(target)
    manual = {"dsi2": "DSI-2", "dsi1": "DSI-1", "dp1": "DP-1"}.get(target)
    if manual in names and dockmodel.is_desk(state, manual):
        return manual
    lt = laptopmodel.summary(state)
    if lt is not None:
        if laptopmodel.keyboard_present(state) and lt.get("keys") in names:
            return lt.get("keys")
        if lt.get("desk") in names:
            return lt.get("desk")
    return dockmodel.selected_desk(state, names)


def centered_margin(trigger, surface_len, output_len, margin=8):
    """Margin for centering a surface on a trigger while keeping it on screen."""
    trigger = float(trigger or 0)
    surface_len = max(1, int(surface_len or 1))
    output_len = max(surface_len + 2 * margin, int(output_len or surface_len + 2 * margin))
    wanted = round(trigger - surface_len / 2.0)
    return max(margin, min(wanted, output_len - surface_len - margin))


class SurfaceController:
    """One output's desktop surfaces: one primary surface at a time, with
    transient or nested surfaces popped before it."""

    def __init__(self):
        self.open = None
        self.stack = []
        self.preview = None

    def is_open(self, kind=None):
        if kind is None:
            return self.open is not None or bool(self.stack) or self.preview is not None
        return self.open == kind or kind in self.stack or self.preview == kind

    def open_surface(self, kind):
        if kind in TRANSIENT_SURFACES:
            self.preview = kind
            return "preview"
        if kind not in PRIMARY_SURFACES:
            raise ValueError("unknown desktop surface")
        if self.open in ("launcher", "control_center", "calendar") and kind in (
            "overflow",
            "context_menu",
        ):
            self.stack = [s for s in self.stack if s != kind] + [kind]
        else:
            self.open = kind
            self.stack = []
        self.preview = None
        return "opened"

    def toggle(self, kind):
        if self.open == kind and not self.stack and self.preview is None:
            self.close_all()
            return "closed"
        self.open_surface(kind)
        return "opened"

    def escape(self):
        """Two-stage dismissal: nested/transient first, primary second."""
        if self.preview is not None:
            self.preview = None
            return "preview"
        if self.stack:
            self.stack.pop()
            return "nested"
        if self.open is not None:
            self.open = None
            return "primary"
        return "none"

    def outside_click(self):
        had = self.is_open()
        self.close_all()
        return had

    def close_all(self):
        self.open = None
        self.stack = []
        self.preview = None

    def state(self):
        return {"open": self.open, "stack": list(self.stack), "preview": self.preview}


def launcher_matches(query, name, desktop_id):
    q = " ".join((query or "").lower().split())
    if not q:
        return True
    text = ("%s %s" % (name or "", desktop_id or "")).lower()
    return all(part in text for part in q.split())


def filter_launcher(query, entries):
    return [
        desktop_id
        for desktop_id, name in entries or []
        if launcher_matches(query, name, desktop_id)
    ]


def new_instance_action(info):
    """The desktop-file action that really means another top-level window.

    Freedesktop has no generic New Instance verb. Only explicit well-known
    actions are offered; otherwise the menu item must not exist.
    """
    if info is None or not hasattr(info, "list_actions"):
        return None
    try:
        actions = info.list_actions() or []
    except Exception:
        return None
    for want in ("new-window", "new-instance", "NewWindow", "new_window"):
        if want in actions:
            return want
    return None


def desktop_file_actions(info):
    """Additional non-default desktop actions as (action-id, label)."""
    if info is None or not hasattr(info, "list_actions"):
        return []
    out = []
    try:
        actions = info.list_actions() or []
    except Exception:
        return []
    new_instance = new_instance_action(info)
    for action in actions:
        if action == new_instance:
            continue
        try:
            label = info.get_action_name(action) or action
        except Exception:
            label = action
        out.append((action, str(label)))
    return out


def app_actions(info, desktop_id, running, pinned):
    """Context actions for one app. Unsupported actions are omitted rather
    than shown as dead controls."""
    actions = [
        {
            "id": "open",
            "label": "Open" if not running else "Activate",
            "enabled": info is not None or running,
        }
    ]
    new_action = new_instance_action(info)
    if new_action:
        actions.append(
            {
                "id": "new_window",
                "label": "New window",
                "enabled": True,
                "desktop_action": new_action,
            }
        )
    actions.extend(
        [
            {
                "id": "pin" if not pinned else "unpin",
                "label": "Pin to Dock" if not pinned else "Unpin from Dock",
                "enabled": bool(desktop_id),
            },
            {"id": "windows", "label": "Window list", "enabled": bool(running)},
            {"id": "close_all", "label": "Close windows", "enabled": bool(running)},
        ]
    )
    return actions


def windows_for_app(windows, item, index):
    if item is None:
        return []
    out = []
    for w in reversed(windows or []):
        if item.desktop_id and dockmodel.match_app(w.get("app_id"), index) == item.desktop_id:
            out.append(w)
        elif not item.desktop_id and w.get("app_id") == item.app_id:
            out.append(w)
    return out


def tap_window_action(windows, item, index):
    """Launch / activate / minimize / cycle for one Dock app.

    `windows` is duo-wc's back-to-front list. `matches` is front-to-back.
    A background or minimized window activates. When the app is already in
    front, a multi-window app cycles to its next shown window; a one-window
    app minimizes.
    """
    matches = windows_for_app(windows, item, index)
    if not matches:
        return "launch", None
    ids = {w.get("id") for w in matches}
    front = next((w for w in reversed(windows or []) if not w.get("minimized")), None)
    if front is not None and front.get("id") in ids:
        shown = [w for w in matches if not w.get("minimized")]
        if len(shown) > 1:
            pos = next((i for i, w in enumerate(shown) if w.get("id") == front.get("id")), 0)
            return "activate", shown[(pos + 1) % len(shown)].get("id")
        return "minimize", front.get("id")
    target = next((w for w in matches if not w.get("minimized")), matches[0])
    return "activate", target.get("id")


def seconds_until_next_local_day(now=None):
    """Seconds until just after the next local midnight (bounded timer use)."""
    now = now or datetime.datetime.now().astimezone()
    tomorrow = (now + datetime.timedelta(days=1)).date()
    midnight = datetime.datetime.combine(tomorrow, datetime.time.min, tzinfo=now.tzinfo)
    return max(1, int((midnight - now).total_seconds()) + 1)


def _locale_k_time(lang=None):
    env = os.environ.copy()
    if lang:
        env["LC_ALL"] = lang
    try:
        proc = subprocess.run(
            ["locale", "-k", "LC_TIME"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=0.8,
            env=env,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return proc.stdout or ""


def locale_firstweekday(lang=None, runner=None):
    """System LC_TIME week start as calendar's Monday=0.

    glibc exposes the week origin (`week-1stday`) and the 1-based offset
    `first_weekday`; adding offset-1 days to that date gives the actual
    weekday. Do not infer territory behaviour from a language prefix. If the
    platform has no usable LC_TIME data, Monday is the explicit fallback.
    """
    text = runner(lang) if runner is not None else _locale_k_time(lang)
    values = {}
    for line in (text or "").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    try:
        origin_raw = int(values.get("week-1stday", ""))
        offset = int(values.get("first_weekday", ""))
        origin = datetime.date(origin_raw // 10000, (origin_raw // 100) % 100, origin_raw % 100)
        if not 1 <= offset <= 7:
            raise ValueError("first_weekday out of range")
        return (origin + datetime.timedelta(days=offset - 1)).weekday()
    except (ValueError, OverflowError):
        return 0


def calendar_month(year, month, today=None, firstweekday=0):
    today = today or datetime.date.today()
    cal = calendar.Calendar(firstweekday=firstweekday)
    weeks = []
    for week in cal.monthdatescalendar(year, month):
        weeks.append(
            [
                {
                    "date": day.isoformat(),
                    "day": day.day,
                    "in_month": day.month == month,
                    "today": day == today,
                }
                for day in week
            ]
        )
    while len(weeks) < 6:
        last = datetime.date.fromisoformat(weeks[-1][-1]["date"])
        row = []
        for i in range(7):
            day = last + datetime.timedelta(days=i + 1)
            row.append({"date": day.isoformat(), "day": day.day, "in_month": False, "today": False})
        weeks.append(row)
    return weeks[:6]


def month_step(year, month, delta):
    month0 = month - 1 + delta
    return year + month0 // 12, month0 % 12 + 1


def contrast_variant(luminance, current="dark"):
    if luminance is None:
        return current if current in ("light", "dark") else "dark"
    if luminance > 0.50:
        return "dark"
    if luminance < 0.42:
        return "light"
    return current if current in ("light", "dark") else "dark"


def error_state(service, detail=None):
    return {"service": service, "state": "error", "detail": detail or "unavailable"}
