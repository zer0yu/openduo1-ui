"""The desktop Dock's base layout. Pure: tests need no GTK.

The approved Gemini desktop mock shows a floating bottom-centred capsule.
Its browser mock is contextual and non-interactive, so Atrium's small-display
metrics supply touchable production sizes; the mock's 4% bottom offset is
kept at the 800x600 design canvas and capped for larger outputs.
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Metrics:
    height: int = 52
    radius: int = 26
    icon: int = 26
    plate: int = 40
    gap: int = 2
    padding_x: int = 12
    separator: int = 1
    launcher: int = 40
    tray: int = 148
    overflow: int = 40
    side_margin: int = 8
    max_bottom_margin: int = 8


METRICS = Metrics()


def bottom_margin(output_height, metrics=METRICS):
    """The user-reviewed close floating gap: about 1.3% at 800x600, capped."""
    return max(0, min(metrics.max_bottom_margin, round(output_height * 0.013)))


def wave_stretch(metrics=METRICS, magnify=1.5):
    """Horizontal room magnification needs outside the capsule."""
    return (
        int(math.ceil((magnify - 1.0) * (metrics.plate + metrics.gap) * 2.3))
        if magnify > 1.001
        else 0
    )


def side_room(metrics=METRICS, magnify=1.5):
    return metrics.side_margin + (wave_stretch(metrics, magnify) + 1) // 2 + 2


def max_capsule_width(output_width, metrics=METRICS, magnify=1.5):
    return output_width - 2 * side_room(metrics, magnify)


def content_width(app_count, overflow=False, metrics=METRICS):
    """Capsule content length before padding (width for Bottom, height for Left).

    The user-approved desktop chrome is part of the capsule: launcher on the
    left and tray on the right. App plates keep their unmagnified hit width;
    separators and row gaps receive explicit width so icons never shrink.
    """
    chrome_cells = 2 + (1 if app_count or overflow else 0)
    cells = chrome_cells + app_count + (1 if overflow else 0)
    width = metrics.launcher + metrics.tray + 2 * metrics.separator
    width += app_count * metrics.plate
    if overflow:
        width += metrics.overflow
    width += max(0, cells - 1) * metrics.gap
    return width


def capsule_width(app_count, output_width, overflow=False, metrics=METRICS):
    return min(
        max_capsule_width(output_width, metrics),
        content_width(app_count, overflow, metrics) + 2 * metrics.padding_x,
    )


def fit_apps(app_count, output_width, metrics=METRICS):
    """(visible app count, overflow): explicit overflow, never shrunk icons."""
    limit = max_capsule_width(output_width, metrics)
    for count in range(app_count, -1, -1):
        overflow = count < app_count
        width = content_width(count, overflow, metrics) + 2 * metrics.padding_x
        if width <= limit:
            return count, overflow
    return 0, app_count > 0


def surface_geometry(capsule, output_height, metrics=METRICS, magnify=1.5):
    """(surface width, surface height, bottom layer margin).

    The surface is wider/taller than the capsule so magnification can paint
    outside the glass without moving the base layout. Eight pixels at the
    bottom are surface padding, so the layer margin is the visual margin less
    that padding.
    """
    side = side_room(metrics, magnify)
    top = 8
    bottom = 8
    height = metrics.height + top + bottom
    margin = max(0, bottom_margin(output_height, metrics) - bottom)
    return capsule + 2 * side, height, margin


def surface_geometry_left(capsule_length, output_width, metrics=METRICS, magnify=1.5):
    """(surface width, surface height, left layer margin) for a left-edge Dock.

    The capsule axis is vertical. The visible floating gap uses the same 8 DIP
    edge token as Bottom; width includes cross-axis magnification headroom.
    """
    side = side_room(metrics, magnify)
    thickness = metrics.height + 16
    margin = max(0, min(8, round(output_width * 0.013)) - 8)
    return thickness, capsule_length + 2 * side, margin


def plate_positions(first_left, count, metrics=METRICS):
    """Base plate centres along the capsule axis."""
    pitch = metrics.plate + metrics.gap
    return [first_left + i * pitch + metrics.plate / 2.0 for i in range(count)]
