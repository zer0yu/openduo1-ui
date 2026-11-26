"""Which panel is which in a stacked dual-landscape arrangement (pure).

The interaction spec's P3 posture (both panels landscape, one above the
other): one logical status area at the arrangement's outer top edge - the
UPPER panel's top, since the lower panel's top edge is the hinge side -
and one Dock on the outer bottom edge of the LOWER panel. Neither is
duplicated on both panels.

The geometry comes from duo-wc's authoritative state (output positions and
rotations); nothing is hardcoded to DSI-1/DSI-2.
"""

LANDSCAPE_ROTATIONS = ("90", "270", 90, 270)


def lit_landscape_panels(state):
    """The lit internal panels in a landscape rotation, as (name, x, y)."""
    state = state or {}
    lit = state.get("lit") or []
    panels = []
    for out in state.get("outputs") or []:
        name = out.get("name")
        if name not in lit:
            continue
        if out.get("rotation") not in LANDSCAPE_ROTATIONS:
            continue
        if out.get("kind") not in (None, "internal") and str(name).startswith("DP"):
            continue  # an external display is never part of the phone's stack
        panels.append((name, out.get("x") or 0, out.get("y") or 0))
    return panels


def stacked_upper_lower(state):
    """(upper, lower) output names when the two panels are stacked landscape:
    same x, one above the other. None in every other arrangement."""
    panels = lit_landscape_panels(state)
    if len(panels) != 2:
        return None
    (a_name, a_x, a_y), (b_name, b_x, b_y) = panels
    if a_x != b_x or a_y == b_y:
        return None
    upper, lower = (a_name, b_name) if a_y < b_y else (b_name, a_name)
    return (upper, lower)


def role(state, output):
    """ "upper" / "lower" in the stacked arrangement, else None."""
    pair = stacked_upper_lower(state)
    if pair is None:
        return None
    if output == pair[0]:
        return "upper"
    if output == pair[1]:
        return "lower"
    return None
