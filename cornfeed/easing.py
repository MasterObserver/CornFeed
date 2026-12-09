"""Easing curves shared with the panel previews (ui/app.js) and the After Effects edition.

Every curve is an ease-out shape mapping 0..1 to 0..1 (Back and Elastic overshoot). The indices
match the AE expression helper ``E(k, t)`` so packs mean the same thing in every host.
"""

import math

EASINGS = ["Linear", "Ease Out Sine", "Ease Out Cubic", "Ease Out Quint", "Ease Out Expo", "Back (overshoot)", "Elastic", "Bounce"]
EASE_KEYS = {"linear": 1, "sine": 2, "cubic": 3, "quint": 4, "expo": 5, "back": 6, "elastic": 7, "bounce": 8}
DEFAULT_EASE = 3


def ease_index(name, default=DEFAULT_EASE):
    if isinstance(name, (int, float)) and 1 <= int(name) <= 8:
        return int(name)
    if not name:
        return default
    s = str(name).strip().lower()
    if s in EASE_KEYS:
        return EASE_KEYS[s]
    for i, label in enumerate(EASINGS):
        if label.lower() == s:
            return i + 1
    return default


def ease(k, t):
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    k = int(round(k))
    if k == 1:
        return t
    if k == 2:
        return math.sin(t * math.pi / 2)
    if k == 3:
        return 1 - (1 - t) ** 3
    if k == 4:
        return 1 - (1 - t) ** 5
    if k == 5:
        return 1 - 2 ** (-10 * t)
    if k == 6:
        c1 = 1.70158
        c3 = c1 + 1
        return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2
    if k == 7:
        return 2 ** (-10 * t) * math.sin((t * 10 - 0.75) * (2 * math.pi / 3)) + 1
    if k == 8:
        n, d = 7.5625, 2.75
        if t < 1 / d:
            return n * t * t
        if t < 2 / d:
            t -= 1.5 / d
            return n * t * t + 0.75
        if t < 2.5 / d:
            t -= 2.25 / d
            return n * t * t + 0.9375
        t -= 2.625 / d
        return n * t * t + 0.984375
    return 1 - (1 - t) ** 3


def amount_in(k, t, d):
    """Offset amount of an In animation: 1 at the clip's start, 0 once ``d`` seconds have passed."""
    if not d > 0:
        return 0.0
    p = min(1.0, max(0.0, t / d))
    return 1 - ease(k, p)


def amount_out(k, t, d, total):
    """Offset amount of an Out animation: 0 until ``total - d``, 1 at the clip's end."""
    if not d > 0:
        return 0.0
    p = min(1.0, max(0.0, (t - (total - d)) / d))
    return 1 - ease(k, 1 - p)


def amount_transition(k, p):
    """Transition progress over the whole transition (p 0..1) -> (h, k, s), as the AE ``TR`` helper."""
    p = min(1.0, max(0.0, p))
    h = 0 if p < 0.5 else 1
    kk = 1 - ease(k, 1 - 2 * p) if h == 0 else 1 - ease(k, 2 * p - 1)
    return h, kk, (kk if h == 0 else -kk)
