import math


class Wheels:
    """Unsigned four-channel counters. No inferred direction."""

    def __init__(self, resolution, gear_ratio, radius_m, max_ticks_s):
        if not all(
            type(v) in (float, int) and math.isfinite(v) and v > 0
            for v in (resolution, gear_ratio, radius_m, max_ticks_s)
        ):
            raise ValueError("uncalibrated geometry")
        self.scale = math.tau / (resolution * gear_ratio)
        self.radius = radius_m
        self.limit = max_ticks_s
        self.previous = None
        self.rotation = [0.0] * 4

    def update(self, ticks, t, now):
        if (
            len(ticks) != 4
            or not all(type(v) is int and 0 <= v < 2**32 for v in ticks)
            or not 0 <= now - t <= 0.5
        ):
            raise ValueError("invalid or stale counts")
        prev = self.previous
        self.previous = (tuple(ticks), t)
        if prev is None:
            return None
        dt = t - prev[1]
        steps = [(a - b) % 2**32 for a, b in zip(ticks, prev[0], strict=True)]
        if not 0 < dt <= 0.5 or max(steps) > self.limit * dt + 1:
            self.previous = None
            raise ValueError("counter reset, gap or implausible velocity")
        radians = [x * self.scale for x in steps]
        self.rotation = [a + b for a, b in zip(self.rotation, radians, strict=True)]
        return dict(
            rotation_rad=self.rotation,
            angular_speed=[x / dt for x in radians],
            speed_m_s=[x * self.radius / dt for x in radians],
        )
