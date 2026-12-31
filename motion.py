"""Clip motion shared by the editor, scrubber, playback and publishing."""

from layer_filters import FILTERS, DISSOLVE, valid_filter
from math import sqrt, ceil

# Name, units, initial travel, max travel, initial speed and acceleration
EFFECTS = (
    ("None", "%", 0, 0, 0, 0),
    ("Zoom in and out", "%", 35, 200, 60, 180),
    ("Zoom out and in", "%", 30, 90, 60, 180),
    ("Pan right and back", "px", 90, 300, 150, 450),
    ("Pan left and back", "px", 90, 300, 150, 450),
    ("Float up and down", "px", 64, 300, 120, 360),
    ("Diagonal drift", "px", 90, 300, 140, 420),
    ("Rock", "°", 18, 180, 36, 120),
    ("Turn and return", "°", 180, 360, 270, 900),
    ("Horizontal stretch", "%", 30, 150, 60, 180),
    ("Vertical stretch", "%", 30, 150, 60, 180),
    ("Squash and stretch", "%", 20, 75, 50, 160),
)


# Append new IDs so legacy shows retain their original effect numbers.
ROTATE, SPIRAL_IN, SPIRAL_OUT, SPIRAL_BOTH = range(len(EFFECTS), len(EFFECTS) + 4)
NAMES = tuple(row[0] for row in EFFECTS) + (
    "Rotate",
    "Spiral in",
    "Spiral out",
    "Spiral in and out",
    *(info[0] for info in FILTERS.values()),
)


def defaults(index):
    if index in FILTERS:
        return (
            (index, FILTERS[index][3], 3, 1, 6)
            if index == DISSOLVE
            else (index, FILTERS[index][3], 0, 0, 0)
        )
    # Seconds per transition, signed orbit turns, radius in pixels, signed RPM.
    if index == ROTATE:
        return (index, 0, 0, 0, 15)
    if index in (SPIRAL_IN, SPIRAL_OUT, SPIRAL_BOTH):
        return (index, 2, 1.5, 250, 0)
    _, _, amount, _, speed, accel = EFFECTS[index]
    return (index, 0.4, amount, speed, accel)


def valid_motion(values):
    k, f, d, v, a = values
    if not isinstance(k, int):
        return False
    if k in FILTERS:
        return valid_filter(values)
    if k == ROTATE:
        return f == d == v == 0 and 0.1 <= abs(a) <= 180
    if k in (SPIRAL_IN, SPIRAL_OUT, SPIRAL_BOTH):
        return (
            0.1 <= f <= 3600
            and 0.1 <= abs(d) <= 20
            and 1 <= v <= 638
            and (a == 0 or 0.1 <= abs(a) <= 180)
        )
    return (
        isinstance(k, int)
        and 0 < k < len(EFFECTS)
        and 0.05 <= f <= 3
        and 0.1 <= d <= EFFECTS[k][3]
        and 0.1 <= v <= 3000
        and 0.1 <= a <= 12000
    )


def profile(values):
    _, freq, amount, speed, accel = values
    duration = 0.5 / freq
    peak = min(speed, accel * duration / 2)
    distance = min(amount, peak * (duration - peak / accel))
    # Solve for the lowest peak speed that reaches the distance in half a cycle.
    peak = 2 * distance / (duration + sqrt(max(0, duration**2 - 4 * distance / accel)))
    return duration, peak, peak / accel, distance


def displacement(values, fps):
    _, freq, _, _, accel = values
    half, v, ramp, travel = profile(values)
    # Fold the full period into a forward and a reverse leg. FFmpeg's
    # perspective filter counts input frames from one.
    t = f"({half}-abs(mod((in-1)/{fps},{2 * half})-{half}))"
    return (
        f"({accel * 0.5}*{t}*{t}-{accel * 0.5}*pow(max(0,{t}-{ramp}),2)"
        f"-{accel * 0.5}*pow(max(0,{t}-{half - ramp}),2))"
    )


def motions(values):
    """Every animation uses five numbers. Old single-effect clips are one row."""
    return [tuple(values[i : i + 5]) for i in range(0, len(values), 5)]


def animated_corner(values, fps, size, x, y, u, v, duration):
    # Keep the center and corner vector separate. Rotate/stretch the vector
    # in list order while pan and spiral paths move its center. FFmpeg's local
    # registers avoid copying ever larger expressions for every added rotation.
    steps = [f"st(0,{u})", f"st(1,{v})", f"st(2,{x})", f"st(3,{y})"]

    def store(index, expr):
        steps.append(f"st({index},{expr})")

    def rotate(theta):
        store(4, theta)
        store(5, "ld(0)*cos(ld(4))-ld(1)*sin(ld(4))")
        store(1, "ld(0)*sin(ld(4))+ld(1)*cos(ld(4))")
        store(0, "ld(5)")

    def scale(horizontal, vertical):
        if horizontal:
            store(0, f"ld(0)*({horizontal})")
        if vertical:
            store(1, f"ld(1)*({vertical})")

    t = f"((in-1)/{fps})"
    for effect in motions(values):
        kind = effect[0]
        if kind >= ROTATE:
            _, seconds, turns, radius, rpm = effect
            if rpm:
                rotate(f"{t}*{rpm * 2 / 60}*PI")
            if kind == ROTATE:
                continue
            last = max(1, ceil(duration * fps - 1e-8) - 1) / fps
            span = min(seconds, last / (2 if kind == SPIRAL_BOTH else 1))
            store(
                4, f"0.5+0.5*cos(PI*min(1,{t}/{span}))" if kind != SPIRAL_OUT else "0"
            )
            store(
                5,
                f"0.5+0.5*cos(PI*clip(({last}-{t})/{span},0,1))"
                if kind != SPIRAL_IN
                else "0",
            )
            store(6, f"(ld(5)-ld(4))*{turns * 2}*PI")
            store(7, f"(ld(4)+ld(5))*{radius * size / 672}")
            store(2, "ld(2)+ld(7)*cos(ld(6))")
            store(3, "ld(3)+ld(7)*sin(ld(6))")
            scale("1-0.92*(ld(4)+ld(5))", "1-0.92*(ld(4)+ld(5))")
            continue
        store(4, displacement(effect, fps))
        if kind in (1, 2, 9, 10, 11):
            factor = "1-ld(4)/100" if kind == 2 else "1+ld(4)/100"
            scale(
                None if kind == 10 else factor,
                None if kind == 9 else "1-ld(4)/100" if kind == 11 else factor,
            )
        elif kind in (3, 4, 5, 6):
            distance = f"ld(4)*{size}/672" + ("/sqrt(2)" if kind == 6 else "")
            if kind != 5:
                store(2, "ld(2)" + ("-" if kind == 4 else "+") + distance)
            if kind in (5, 6):
                store(3, "ld(3)-" + distance)
        else:
            rotate("ld(4)*PI/180")
    expr = ";".join(steps)
    return expr + ";ld(2)+ld(0)", expr + ";ld(3)+ld(1)"
