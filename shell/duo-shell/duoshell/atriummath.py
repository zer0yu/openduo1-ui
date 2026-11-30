"""Atrium's small motion and geometry vocabulary, ported to pure Python.

No GTK, Wayland or compositor imports belong here: tests can exercise every
formula without a display. The reference is Atrium's native/core/motion.h,
render/hover_wave.cpp and render/corner_profile.h, read at
5a1b6ff68053fac4f392f79cb9442667eee17f01.

Portions adapted from Atrium Desktop:

MIT License

Copyright (c) 2026 wynter-yaxley and Atrium Desktop contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import math
from dataclasses import dataclass

HOVER_IN = 20.0
HOVER_OUT = 11.0
WAVE_RATE = 13.0
SLIDE_RATE = 14.0


def clamp(value, low, high):
    return max(low, min(high, value))


def ease_out(t):
    """Cubic ease-out over t in 0..1: fast start, soft landing."""
    t = clamp(t, 0.0, 1.0)
    u = 1.0 - t
    return 1.0 - u * u * u


def raised_cosine_ease(t):
    """Finite-duration raised-cosine ease used by fixed-length morphs."""
    t = clamp(t, 0.0, 1.0)
    return 0.5 - 0.5 * math.cos(math.pi * t)


def ease_out_back(t, overshoot):
    """Ease-out that passes the end by a little before settling."""
    t = clamp(t, 0.0, 1.0) - 1.0
    return 1.0 + (overshoot + 1.0) * t * t * t + overshoot * t * t


def approach(value, target, dt_ms, rate):
    """Move value towards target by `rate` per second, whatever the frame time."""
    return value + (target - value) * (1.0 - math.exp(-dt_ms / 1000.0 * rate))


def approach_snap(value, target, dt_ms, rate, epsilon):
    value = approach(value, target, dt_ms, rate)
    return target if abs(target - value) < epsilon else value


def frame_interval_stats(times_us):
    """Frame-clock interval statistics in milliseconds for validation logs."""
    times = list(times_us or [])
    deltas = [(b - a) / 1000.0 for a, b in zip(times, times[1:]) if b >= a]
    if not deltas:
        return {"frames": len(times), "mean_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
    ordered = sorted(deltas)
    p95 = ordered[min(len(ordered) - 1, int((len(ordered) - 1) * 0.95))]
    return {
        "frames": len(times),
        "mean_ms": sum(deltas) / len(deltas),
        "p95_ms": p95,
        "max_ms": ordered[-1],
    }


class Follow:
    """A 0..1 state that follows a flag from frame to frame."""

    def __init__(self):
        self.value = 0.0
        self.last_ms = 0.0
        self.moving = False

    def step(self, on, now_ms):
        dt = clamp(now_ms - self.last_ms, 0.0, 100.0) if self.last_ms > 0 else 0.0
        self.last_ms = now_ms
        target = 1.0 if on else 0.0
        self.value = approach(self.value, target, dt, HOVER_IN if on else HOVER_OUT)
        self.moving = abs(target - self.value) >= 0.01
        if not self.moving:
            self.value = target
        return self.value


@dataclass(frozen=True)
class Spring:
    """Closed-form spring state step, parameterized Apple-style.

    response is the undamped period in seconds; damping is the damping ratio.
    The state is (position, velocity), so retargeting can preserve both.
    """

    response: float = 0.4
    damping: float = 1.0

    def step(self, x, v, target, dt):
        w0 = 2.0 * math.pi / max(self.response, 0.01)
        z = max(self.damping, 0.0)
        y0 = x - target
        v0 = v
        if abs(z - 1.0) < 1e-3:
            e = math.exp(-w0 * dt)
            b = v0 + w0 * y0
            y = e * (y0 + b * dt)
            vy = e * (v0 - w0 * dt * b)
        elif z < 1.0:
            a = z * w0
            wd = w0 * math.sqrt(1.0 - z * z)
            e = math.exp(-a * dt)
            c = math.cos(wd * dt)
            s = math.sin(wd * dt)
            y = e * (y0 * c + (v0 + a * y0) / wd * s)
            vy = e * (v0 * c - (a * v0 + w0 * w0 * y0) / wd * s)
        else:
            q = w0 * math.sqrt(z * z - 1.0)
            r1 = -z * w0 + q
            r2 = -z * w0 - q
            c2 = (v0 - r1 * y0) / (r2 - r1)
            c1 = y0 - c2
            e1 = math.exp(r1 * dt)
            e2 = math.exp(r2 * dt)
            y = c1 * e1 + c2 * e2
            vy = c1 * r1 * e1 + c2 * r2 * e2
        return target + y, vy

    @staticmethod
    def at_rest(x, v, target, eps=0.002):
        return abs(x - target) < eps and abs(v) < eps * 5.0


K_POP = Spring(0.36, 0.62)
K_SMOOTH = Spring(0.48, 0.77)


def wave_area(x):
    """Integral of the raised cosine over [-1, 1], from zero to x."""
    if x >= 1.0:
        return 0.5
    if x <= -1.0:
        return -0.5
    return x / 2.0 + math.sin(math.pi * x) / (2.0 * math.pi)


def wave_map_x(x, centre, magnify, amount, wave_range):
    """Horizontal displacement of the hover wave at x."""
    k = (magnify - 1.0) * amount
    if k <= 0.0:
        return x
    return x + k * wave_range * wave_area((x - centre) / wave_range)


def wave_scale(x, width, centre, magnify, amount, wave_range):
    width = max(1.0, width)
    return (
        wave_map_x(x + width / 2.0, centre, magnify, amount, wave_range)
        - wave_map_x(x - width / 2.0, centre, magnify, amount, wave_range)
    ) / width


def plate_hit_rect(apps_left, index, pitch, plate, gap, hit_top, hit_bottom):
    """The unmagnified hit cell of one plate, matching Atrium's half-gap split.

    Integer geometry keeps adjacent cells contiguous: the right half-gap of
    one cell and the left half-gap of the next meet exactly. Hover-wave
    transforms are render-only and must never be applied to this rectangle.
    """
    apps_left = int(apps_left)
    pitch = int(pitch)
    plate = int(plate)
    gap = int(gap)
    left = apps_left + index * pitch - gap // 2
    right = apps_left + index * pitch + plate + (gap - gap // 2)
    return left, int(hit_top), right, int(hit_bottom)


class HoverWave:
    """CPU state shared by glass and icon drawing; hit layout is outside it."""

    def __init__(self):
        self.amount = 0.0
        self.centre = 0.0
        self.magnify = 1.0
        self.range = 1.0
        self.rise = 0.0

    def update(
        self,
        dt_ms,
        pointer_x=-1.0,
        pointer_y=-1.0,
        bar_top=0.0,
        dragging=False,
        magnify=1.0,
        magnify_range=1.0,
        early_magnify=False,
        early_rise=False,
        near_x=-1.0,
        near_magnify=False,
        near_rise=False,
    ):
        hovering = pointer_x >= 0.0 and not dragging and magnify > 1.001
        above = pointer_y < bar_top
        hover_magnify = hovering and not (above and early_magnify)
        hover_rise = hovering and not (above and early_rise)
        self.magnify = max(1.0, magnify)
        self.range = max(1.0, magnify_range)
        if hover_magnify or hover_rise:
            self.centre = pointer_x
        elif near_x >= 0.0:
            self.centre = near_x
        amount = approach_snap(
            self.amount, 1.0 if hover_magnify or near_magnify else 0.0, dt_ms, WAVE_RATE, 0.002
        )
        rise = approach_snap(
            self.rise, 1.0 if hover_rise or near_rise else 0.0, dt_ms, WAVE_RATE, 0.002
        )
        moving = amount != self.amount or rise != self.rise
        self.amount = amount
        self.rise = rise
        return moving

    def map_x(self, x):
        return wave_map_x(x, self.centre, self.magnify, self.amount, self.range)

    def scale(self, x, width):
        return wave_scale(x, width, self.centre, self.magnify, self.amount, self.range)

    def width(self):
        return self.range * (1.0 + (self.magnify - 1.0) * self.rise / 2.0)

    def height(self, lift):
        return lift * self.rise


@dataclass(frozen=True)
class CornerProfile:
    reach: float = 0.0
    a: float = 0.02


def corner_for(width, height, radius):
    """The analytic G3 corner family for one rectangle."""
    half = max(0.0, min(width, height) * 0.5)
    radius = clamp(radius, 0.0, half)
    reach = min(radius * 1.6, half)
    if reach <= 0.0:
        return CornerProfile()
    v = 1.0 - (1.0 - 1.0 / math.sqrt(2.0)) * radius / reach
    v2 = v * v
    if width == height and radius == half:
        return CornerProfile(reach, 0.0)
    return CornerProfile(reach, max(0.02, (2.0 * v2 * v2 - v2) / (1.0 - v2)))


def corner_f(t, a):
    t2 = t * t
    return t2 * t2 / (a + (1.0 - a) * t2)


def corner_df(t, a):
    t2 = t * t
    den = a + (1.0 - a) * t2
    return 2.0 * t * t2 * (2.0 * a + (1.0 - a) * t2) / (den * den)


def corner_edge(qx, qy, profile):
    """First-order pixel distance to the exact implicit contour."""
    if profile.reach <= 0.0 or min(qx, qy) <= 0.0:
        return max(qx, qy) - profile.reach
    x = qx / profile.reach
    y = qy / profile.reach
    f = corner_f(x, profile.a) + corner_f(y, profile.a) - 1.0
    derivative = math.hypot(corner_df(x, profile.a), corner_df(y, profile.a))
    return f * profile.reach / max(derivative, 1e-12)


def continuous_corner_point(theta, a):
    """One point of the analytic boundary at angle theta, scaled to reach.

    theta 0 is the start of the right-top corner at its top end; pi/2 is its
    right end. This is the same Newton iteration Atrium uses for its input
    region; renderers may use it for a polygon/path fallback.
    """
    x = math.sin(theta)
    y = -math.cos(theta)
    if a == 0:
        return x, y
    n = 1.0
    for _ in range(8):
        vx = x / n
        vy = y / n
        xx = vx * vx
        yy = vy * vy
        dx = a + (1.0 - a) * xx
        dy = a + (1.0 - a) * yy
        fx = 2.0 * vx * xx * (2.0 * a + (1.0 - a) * xx) / (dx * dx)
        fy = 2.0 * vy * yy * (2.0 * a + (1.0 - a) * yy) / (dy * dy)
        n *= 1.0 + (xx * xx / dx + yy * yy / dy - 1.0) / (vx * fx + vy * fy)
    return x / n, y / n


def corner_coverage(x, y, width, height, profile):
    """Pixel coverage at pixel centre (x, y), clamped to 0..1."""
    qx = abs(x - width * 0.5) - width * 0.5 + profile.reach
    qy = abs(y - height * 0.5) - height * 0.5 + profile.reach
    return clamp(0.5 - corner_edge(qx, qy, profile), 0.0, 1.0)
