"""Blur-effect geometry helpers for the Atrium Dock. Pure: no GTK/Wayland."""

from . import atriummath


def capsule_scanlines(x, y, width, height, radius):
    """Axis-aligned wl_region rectangles approximating the G3 capsule.

    One rectangle per pixel row, including pixels whose centres are at least
    half covered. Wayland regions cannot express curved edges; 37 small rows
    are a bounded, close approximation at the Dock's prototype size.
    """
    x = int(round(x))
    y = int(round(y))
    width = int(round(width))
    height = int(round(height))
    if width <= 0 or height <= 0:
        return []
    profile = atriummath.corner_for(width, height, radius)
    rects = []
    for row in range(height):
        start = None
        end = None
        for col in range(width):
            inside = atriummath.corner_coverage(col + 0.5, row + 0.5, width, height, profile) >= 0.5
            if inside and start is None:
                start = col
            if inside:
                end = col + 1
        if start is not None:
            rects.append((x + start, y + row, end - start, 1))
    return rects


def shifted_scanlines(rects, dy, surface_width, surface_height, dx=0):
    """Move scanline rectangles down by the render-only slide and clip them
    to the layer surface. The GTK Dock moves its body inside a fixed surface,
    so the helper must move the same shape inside its matching surface.
    """
    dx = int(round(dx))
    dy = int(round(dy))
    out = []
    for x, y, w, h in rects:
        x += dx
        y += dy
        x0 = max(0, int(round(x)))
        y0 = max(0, int(round(y)))
        x1 = min(int(round(surface_width)), int(round(x)) + int(round(w)))
        y1 = min(int(round(surface_height)), int(round(y)) + int(round(h)))
        if x1 > x0 and y1 > y0:
            out.append((x0, y0, x1 - x0, y1 - y0))
    return out


def pack_rects(rects):
    """The helper protocol's compact rectangle text: `x,y,w,h;...`."""
    return ";".join("%d,%d,%d,%d" % tuple(map(int, r)) for r in rects)


def unpack_rects(text):
    """Parse pack_rects' text, dropping malformed entries (pure)."""
    out = []
    for part in (text or "").split(";"):
        try:
            x, y, w, h = [int(v) for v in part.split(",")]
        except ValueError:
            continue
        if w > 0 and h > 0:
            out.append((x, y, w, h))
    return out
