"""Which panel shows the one global navigation handle (pure).

The handle is one logical object, rendered once. It never sits on the
keyboard-deck role, never on a dark panel, and it hides while the lock
screen or the dark screen is up (both own their bottom edge). Placement
follows duo-wc's posture roles; the active panel is only the fallback when
no role answers (the touch-ux contract, work-packages/ui/touch-ux-performance).
"""


def pick_output(state):
    """The connector the handle belongs on, or None when it hides."""
    if not state or state.get("blanked") or state.get("locked") or state.get("session_lock"):
        return None
    lit = list(state.get("lit") or [])
    if not lit:
        return None
    laptop = state.get("laptop") or {}
    roles = laptop.get("roles") or {}
    deck = roles.get("input_deck") or state.get("keyboard_output")
    lit = [name for name in lit if name != deck]
    if not lit:
        return None
    primary = roles.get("primary")
    if primary in lit:
        return primary
    active = state.get("active_output")
    if active in lit:
        return active
    return sorted(lit)[0]
