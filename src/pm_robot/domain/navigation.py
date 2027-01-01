"""Guard a single surveyed simulated lane, independent of the ROS executor."""

import math

from .station import matches_station


def lane_safe(x, y, clearance, scan_age, odom_age, stopped, connected):
    return (
        not stopped
        and connected
        and 0 <= scan_age < 0.75
        and 0 <= odom_age < 0.75
        and -0.04 <= x <= 0.46
        and matches_station(x, y, clearance)
    )


def arrived(x, y, clearance, rest, target=0.52):
    return (
        matches_station(x, y, clearance)
        and abs(x - (0.89 - target)) <= 0.04
        and abs(clearance - target) <= 0.04
        and rest >= 3
    )


def route_safe(points, goal):
    return (
        bool(points)
        and all(
            math.isfinite(x)
            and math.isfinite(y)
            and -0.04 <= x <= goal + 0.04
            and abs(y) < 0.09
            for x, y in points
        )
        and abs(points[-1][0] - goal) <= 0.04
    )


def wait_action(future, allowed, clock, deadline, pause):
    while allowed():
        if clock() >= deadline:
            raise TimeoutError("navigation deadline")
        if future.done():
            return future.result()
        pause(0.025)
    return None
