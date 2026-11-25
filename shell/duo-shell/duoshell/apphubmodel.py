"""The one global App Hub's state (pure).

The touch-ux contract: the App Hub is one overlay and one state owner with
two views - Running (duo-wc's task overview) and All Apps (the launcher
grid). The views never show at once, a second panel never grows a second
independent hub, and opening one view settles the other. This module is
the state machine; main.py performs the actual compositor requests and
window visibility.
"""

CLOSED = "closed"
RUNNING = "running"
ALL_APPS = "all_apps"

VIEWS = (RUNNING, ALL_APPS)

# The entries the contract wires (INTERACTION-STATE-MACHINE.md section 1):
#   tap navigation handle        -> RUNNING
#   bottom swipe + hold          -> RUNNING (duo-wc opens its overview)
#   bottom swipe from home       -> ALL_APPS
#   tab tap / select in a view   -> the other view
#   Escape / close / home swipe  -> CLOSED


def open_view(state, view):
    """Opening a view is idempotent; opening the other view replaces."""
    assert view in VIEWS
    return view


def toggle_running(state):
    """The navigation handle's tap toggles: a second tap on the handle while
    the Running view is open closes the hub (the spec's close affordance);
    from All Apps it switches to Running; from closed it opens Running."""
    if state == RUNNING:
        return CLOSED
    return RUNNING


def close(state):
    return CLOSED


def follows_overview(state, overview_on):
    """Reality check against duo-wc's state: the compositor's overview can
    go away on its own (a card tapped, a window focused). The Running view
    is that overview: when it is gone the hub is closed - unless the user
    already switched to All Apps, which replaces it."""
    if state == RUNNING and not overview_on:
        return CLOSED
    return state


def follows_grid(state, grid_open):
    """Same for the launcher's grid: if the All Apps view's grid is gone
    (a window came to the front, the user swiped home) the hub is closed."""
    if state == ALL_APPS and not grid_open:
        return CLOSED
    return state
