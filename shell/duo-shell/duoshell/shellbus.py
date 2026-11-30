"""org.duo2os.Shell on the SYSTEM bus: the administrator's remote for the
shell, for tests and screenshots that must not touch the screen.

  sudo busctl --system call org.duo2os.Shell /org/duo2os/Shell org.duo2os.Shell OpenQuickMenu s DSI-1
  sudo busctl --system call org.duo2os.Shell /org/duo2os/Shell org.duo2os.Shell CloseQuickMenu

OpenQuickMenu(output) opens that panel's quick menu the way the swipe down
from its top edge does (Shell.open_quick, the same call); CloseQuickMenu()
closes every open one the way its close arrow does.

Who may: root only. Every app runs as the GUI user, so the user's session
bus cannot tell an app from the administrator; the system bus can. Its
policy (dbus/org.duo2os.Shell.conf, installed by install.sh) lets only the
GUI user own the name and only root call it, and the shell checks the
caller's uid itself as well (`allowed`), the same rule as duo-wc's admin
socket (the administrator, duo2admin, goes through sudo). Without the
policy the name is never had: the remote is simply not there.

`decide` is pure (tests/test_shellbus.py).
"""

import os

try:
    from gi.repository import Gio, GLib
except ImportError:  # pure decision tests run without GTK
    Gio = GLib = None

NAME = "org.duo2os.Shell"
PATH = "/org/duo2os/Shell"
IFACE = "org.duo2os.Shell"
XML = """<node>
  <interface name="org.duo2os.Shell">
    <method name="OpenQuickMenu">
      <arg type="s" name="output" direction="in"/>
    </method>
    <method name="CloseQuickMenu"/>
    <method name="OpenDesktopSurface">
      <arg type="s" name="output" direction="in"/>
      <arg type="s" name="kind" direction="in"/>
    </method>
    <method name="CloseDesktopSurfaces"/>
    <method name="SetDockEdge">
      <arg type="s" name="edge" direction="in"/>
    </method>
  </interface>
</node>"""


def allowed(uid):
    """Root only (sudo for the administrator)."""
    return uid == 0


DESKTOP_ACTUATOR_FLAG = "/run/duo-shell-desktop-actuator"


def desktop_actuator_enabled(path=DESKTOP_ACTUATOR_FLAG):
    """Desktop actuation is a validation escape hatch, not release behavior.

    Root must deliberately create this runtime-only flag for a validation run.
    It is absent after reboot and is removed after captures, so release shells
    do not expose arbitrary surface opening even on the root-only system bus.
    """
    return os.path.isfile(path)


def decide(method, args, uid, outputs, actuator_enabled=None):
    """(action, output, error) for a call: action "open" / "close" or None,
    error a (D-Bus error name, message) or None."""
    if not allowed(uid):
        return None, None, ("org.freedesktop.DBus.Error.AccessDenied", "root only")
    if method == "OpenQuickMenu":
        output = args[0] if args else ""
        if output not in outputs:
            return (
                None,
                None,
                (
                    "org.freedesktop.DBus.Error.InvalidArgs",
                    "no output %r (outputs: %s)" % (output, ", ".join(sorted(outputs)) or "none"),
                ),
            )
        return "open", output, None
    if method == "CloseQuickMenu":
        return "close", None, None
    if method in ("OpenDesktopSurface", "CloseDesktopSurfaces", "SetDockEdge"):
        enabled = desktop_actuator_enabled() if actuator_enabled is None else actuator_enabled
        if not enabled:
            return (
                None,
                None,
                (
                    "org.freedesktop.DBus.Error.AccessDenied",
                    "desktop actuator disabled (missing %s)" % DESKTOP_ACTUATOR_FLAG,
                ),
            )
    if method == "OpenDesktopSurface":
        output, kind = (list(args) + ["", ""])[:2]
        if output not in outputs:
            return (
                None,
                None,
                (
                    "org.freedesktop.DBus.Error.InvalidArgs",
                    "no output %r (outputs: %s)" % (output, ", ".join(sorted(outputs)) or "none"),
                ),
            )
        if kind not in (
            "launcher",
            "control_center",
            "control_center_wifi",
            "control_center_bluetooth",
            "calendar",
            "window_preview",
        ):
            return (
                None,
                None,
                ("org.freedesktop.DBus.Error.InvalidArgs", "unknown desktop surface %r" % kind),
            )
        return "desktop", (output, kind), None
    if method == "CloseDesktopSurfaces":
        return "close_desktop", None, None
    if method == "SetDockEdge":
        edge = args[0] if args else ""
        if edge not in ("bottom", "left"):
            return (
                None,
                None,
                ("org.freedesktop.DBus.Error.InvalidArgs", "unknown dock edge %r" % edge),
            )
        return "dock_edge", edge, None
    return None, None, ("org.freedesktop.DBus.Error.UnknownMethod", method)


class ShellBus:
    """Owns the name, registers the object; `open_quick(output)`,
    `close_quicks()` and `outputs()` are the shell's."""

    def __init__(
        self,
        open_quick,
        close_quicks,
        outputs,
        log,
        open_desktop=None,
        close_desktop=None,
        set_dock_edge=None,
    ):
        if Gio is None or GLib is None:
            raise ImportError("PyGObject is required for the system bus remote")
        self.open_quick = open_quick
        self.close_quicks = close_quicks
        self.open_desktop = open_desktop
        self.close_desktop = close_desktop
        self.set_dock_edge = set_dock_edge
        self.outputs = outputs
        self.log = log
        self.reg = None
        self.node = Gio.DBusNodeInfo.new_for_xml(XML)
        self.owner = Gio.bus_own_name(
            Gio.BusType.SYSTEM, NAME, Gio.BusNameOwnerFlags.NONE, self._acquired, None, self._lost
        )

    def _acquired(self, conn, _name):
        try:
            self.reg = conn.register_object(PATH, self.node.interfaces[0], self._call, None, None)
        except GLib.Error as e:
            self.log("system bus %s: %s" % (PATH, e.message))

    def _lost(self, conn, _name):
        if conn is None:
            self.log("no system bus: no %s remote" % NAME)
        else:
            self.log("%s not owned on the system bus (no policy installed?): no remote" % NAME)

    def _call(self, conn, sender, _path, _iface, method, params, inv):
        def got_uid(c, result):
            try:
                uid = c.call_finish(result).unpack()[0]
            except GLib.Error as e:
                inv.return_dbus_error("org.freedesktop.DBus.Error.AccessDenied", e.message)
                return
            action, output, error = decide(method, params.unpack(), uid, set(self.outputs()))
            if error:
                self.log("%s %s from uid %d refused: %s" % (NAME, method, uid, error[1]))
                inv.return_dbus_error(*error)
                return
            shown = " ".join(output) if isinstance(output, tuple) else output
            self.log("%s %s%s (uid %d)" % (NAME, method, " " + shown if shown else "", uid))
            if action == "open":
                self.open_quick(output)
            elif action == "desktop" and self.open_desktop is not None:
                self.open_desktop(output[0], output[1])
            elif action == "close_desktop" and self.close_desktop is not None:
                self.close_desktop()
            elif action == "dock_edge" and self.set_dock_edge is not None:
                self.set_dock_edge(output)
            else:
                self.close_quicks()
            inv.return_value(None)

        conn.call(
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            "org.freedesktop.DBus",
            "GetConnectionUnixUser",
            GLib.Variant("(s)", (sender,)),
            GLib.VariantType("(u)"),
            Gio.DBusCallFlags.NONE,
            5000,
            None,
            got_uid,
        )
