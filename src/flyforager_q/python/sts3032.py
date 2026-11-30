"""Wheel speeds for the STS3032 drive, in servo steps per second.

Ported from flycar.sts3032: the shared body got the STS3032 swap on
fly-car (2026-11-29), and this app follows. Replaces pulse.py on the
drive path. The servo runs its own speed closed loop (mode 1), so the
conversion is a plain unit change with no hinge correction and no
deadband shifting: forward and reverse use the same law, which the
2026-11-28 bench measurements support (L/R difference 0.9% at 48 RPM,
forward/reverse within ~1%).

Wheel diameter is the kit's 60 mm; the encoder is 4096 steps per
revolution, so steps/s = v / (pi * 0.060) * 4096 = v * 21728.6.
At the usual operating top of 0.05 m/s this gives 1086 steps/s
(about 16 RPM), the point the bench verified has no deadband.
"""

from __future__ import annotations

import math

WHEEL_DIAMETER_M = 0.060
STEPS_PER_REV = 4096
STEPS_PER_MPS = STEPS_PER_REV / (math.pi * WHEEL_DIAMETER_M)

# No-load speed at 6 V is 111 RPM = 7578 steps/s. Keep a margin.
MAX_STEPS = 7000


def wheel_step(v: float) -> int:
    steps = round(v * STEPS_PER_MPS)
    return max(-MAX_STEPS, min(MAX_STEPS, steps))


def wheel_steps(v_left: float, v_right: float) -> tuple[int, int]:
    """Return ``(right, left)`` in the order ``setMotorSpeed`` expects."""
    return wheel_step(v_right), wheel_step(v_left)
