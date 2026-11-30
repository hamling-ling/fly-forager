"""Send wheel speeds to the sketch: setMotorSpeed(right, left).

Speeds are STS3032 steps per second (see sts3032.py), clamped to
+-7000, positive forward; the servo's own speed closed loop holds
them, so there is no hinge correction and no deadband table here.
The sketch holds the last command until the next one arrives and
stops the wheels after 3 s without one (watchdog). A Bridge failure
is reported once per distinct message, like proboscis.
"""

from __future__ import annotations

import time

from arduino.app_utils import Bridge

from sts3032 import MAX_STEPS

_error: str | None = None


def send(right: int, left: int) -> bool:
    global _error
    right = max(-MAX_STEPS, min(MAX_STEPS, int(right)))
    left = max(-MAX_STEPS, min(MAX_STEPS, int(left)))
    try:
        Bridge.call("setMotorSpeed", right, left)
    except Exception as exc:
        text = f"setMotorSpeed failed: {exc}"
        if text != _error:
            print(text)
            _error = text
        return False
    if _error is not None:
        _error = None
    return True


def wait_until_bridge(attempts: int = 50, pause_s: float = 0.1) -> bool:
    """Stop the wheels, retrying while the sketch's Bridge comes up."""
    for _ in range(attempts):
        if send(0, 0):
            return True
        time.sleep(pause_s)
    return False
