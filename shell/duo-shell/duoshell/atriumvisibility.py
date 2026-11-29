"""Desktop Dock visibility policy. Pure: tests need no GTK."""

MODES = ("auto", "always", "hidden")
DEFAULT_MODE = "auto"


def normalize_mode(value):
    return value if value in MODES else DEFAULT_MODE


def covers_output(window, output_width, output_height):
    """Whether a desk window is maximized/full-screen enough to auto-hide.

    duo-wc's window snapshot has no desk-frame snap field. A maximized desk
    window is therefore detected from the compositor-reported geometry; an
    explicitly fullscreen window always counts.
    """
    if not isinstance(window, dict) or window.get("minimized"):
        return False
    if window.get("fullscreen"):
        return True
    try:
        x = float(window.get("x"))
        y = float(window.get("y"))
        w = float(window.get("w"))
        h = float(window.get("h"))
    except (TypeError, ValueError):
        return False
    return x <= 2 and y <= 2 and w >= output_width - 2 and h >= output_height - 2


def any_covers_output(windows, output_width, output_height):
    return any(covers_output(w, output_width, output_height) for w in windows or [])


def should_hide(mode, covered, revealed=False, pointer_inside=False, popover_open=False):
    """The baseline visibility state, without animation or output eligibility."""
    if pointer_inside or popover_open:
        return False
    mode = normalize_mode(mode)
    if mode == "always":
        return False
    if mode == "hidden":
        return not revealed
    return bool(covered) and not revealed
