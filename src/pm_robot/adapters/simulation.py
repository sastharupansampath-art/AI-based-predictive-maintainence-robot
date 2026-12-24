import math

import numpy as np

from pm_robot.domain.contracts import packet


def vibration(samples):
    ac = np.array(samples) - np.mean(samples)
    return float(np.sqrt(np.mean(ac**2))), float(np.max(abs(ac)))


def sample(i, n, scenario, rng, distance=1.0):
    amp = 5 if scenario == "vibration" else 0.35
    rms, peak = vibration(rng.normal(0, amp, 64))
    temp, current, volts = rng.normal(
        [
            85 if scenario == "overheating" else 38,
            4 if scenario == "load" else 0.8,
            7.4,
        ],
        [0.65, 0.06, 0.08],
    )
    p = packet(
        i,
        n,
        [rms, peak, None if scenario == "missing" else temp, current, volts, distance],
    )
    if scenario == "invalid":
        p["measurements"]["motor_voltage"] = dict(value=-1, quality="invalid")
    return p


class Rover:
    x = y = yaw = 0.0

    def step(self, left, right, dt, distance):
        if distance < 0.35:
            left = right = 0.0
        self.wheels = (left, right, left, right)
        self.yaw += (right - left) * dt / 0.32
        self.x += math.cos(self.yaw) * (left + right) * dt / 2
        self.y += math.sin(self.yaw) * (left + right) * dt / 2
        return self.x
