"""Clip motion shared by the editor, scrubber, playback and publishing."""

from layer_filters import FILTERS, DISSOLVE, COLOR_DISSOLVE, valid_filter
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
    "Motion Path",
)
MOTION_PATH = 24
MAX_POINTS = 24


def start_time(effect):
    if effect[0] == COLOR_DISSOLVE:
        return effect[3]
    return effect[5] if len(effect) >= 6 else 0


def path_points(effect):
    return [tuple(effect[i : i + 4]) for i in range(6, len(effect), 4)]


def path_axis(points, axis, curved):
    # Evaluate a cubic Bézier in Horner form. Each knot has a mirrored pair
    # of handles, so its arriving and departing tangents agree.
    terms = []
    for i, (a, b) in enumerate(zip(points, points[1:])):
        delta = b[axis] - a[axis]
        if curved:
            u, v = a[2 + axis], b[2 + axis]
            c1 = 3 * u
            c2 = 3 * delta - 6 * u - 3 * v
            c3 = -2 * delta + 3 * (u + v)
            slope = f"({c1}+ld(9)*({c2}+ld(9)*{c3}))"
        else:
            slope = str(delta)
        terms.append(f"if(eq(ld(8),{i}),{a[axis]}+ld(9)*{slope},0)")
    return "(" + "+".join(terms) + ")"


def defaults(index):
    if index == MOTION_PATH:
        # Seconds, curved, playback, count, start, then x/y and tangent dx/dy.
        return (
            index,
            3,
            0,
            0,
            3,
            0,
            0,
            0,
            50,
            -45,
            140,
            -110,
            36,
            12,
            180,
            90,
            -16,
            65,
        )
    if index == COLOR_DISSOLVE:
        # RGB, tolerance, seconds before starting, seconds to complete.
        return (index, FILTERS[index][3], 12, 0, 1)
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
    if values and values[0] == MOTION_PATH:
        return (
            len(values) >= 14
            and type(values[0]) is int
            and type(values[4]) is int
            and 2 <= values[4] <= MAX_POINTS
            and len(values) == 6 + 4 * values[4]
            and all(type(x) in (int, float) for x in values)
            and 0.05 <= values[1] <= 3600
            and 0 <= values[5] <= 3600
            and type(values[2]) is int
            and values[2] in (0, 1)
            and type(values[3]) is int
            and values[3] in (0, 1, 2)
            and all(type(x) is int and -672 <= x <= 672 for x in values[6:])
        )
    if len(values) not in (5, 6) or not all(type(x) in (int, float) for x in values):
        return False
    if len(values) == 6 and (values[0] == COLOR_DISSOLVE or not 0 < values[5] <= 3600):
        return False
    values = values[:5]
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


def displacement(values, t):
    _, freq, _, _, accel = values
    half, v, ramp, travel = profile(values)
    # Fold the full period into a forward and a reverse leg. FFmpeg's
    # perspective filter counts input frames from one.
    t = f"({half}-abs(mod({t},{2 * half})-{half}))"
    return (
        f"({accel * 0.5}*{t}*{t}-{accel * 0.5}*pow(max(0,{t}-{ramp}),2)"
        f"-{accel * 0.5}*pow(max(0,{t}-{half - ramp}),2))"
    )


def motions(values):
    """Decode five-value effects, optional delay prefixes and variable-size paths."""
    rows = []
    i = 0
    while i < len(values):
        if values[i] == MOTION_PATH:
            if (
                i + 6 > len(values)
                or type(values[i + 4]) is not int
                or not 2 <= values[i + 4] <= MAX_POINTS
            ):
                raise ValueError("Invalid motion path")
            end = i + 6 + 4 * values[i + 4]
            if end > len(values):
                raise ValueError("Incomplete motion path")
            rows.append(tuple(values[i:end]))
            i = end
            continue
        delayed = values[i] == 0
        end = i + (7 if delayed else 5)
        if end > len(values):
            raise ValueError("Incomplete animation timing")
        row = tuple(values[end - 5 : end])
        rows.append((*row, values[i + 1]) if delayed else row)
        i = end
    return rows


def pack(effects):
    """Keep legacy timing unchanged for effects starting at zero."""
    result = []
    for row in effects:
        if row[0] == MOTION_PATH:
            result.extend(row)
            continue
        if len(row) == 6:
            result.extend((0, row[5]))
        result.extend(row[:5])
    return tuple(result)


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

    for row in motions(values):
        effect = row[:5]
        delay = start_time(row)
        if delay >= duration:
            continue
        t = f"((in-1)/{fps})"
        if delay:
            t = f"max(0,{t}-{delay})"
        kind = effect[0]
        if kind == MOTION_PATH:
            _, seconds, curved, repeat, count = effect
            progress = f"({t}/{seconds})"
            if repeat == 1:
                progress = f"mod({progress},1)"
            elif repeat == 2:
                progress = f"(1-abs(mod({progress},2)-1))"
            else:
                progress = f"min(1,{progress})"
            store(9, f"({count - 1}*{progress})")
            store(8, f"min({count - 2},floor(ld(9)))")
            store(9, "ld(9)-ld(8)")
            points = path_points(row)
            for axis in (0, 1):
                value = path_axis(points, axis, curved)
                if delay:
                    value = f"if(gte((in-1)/{fps},{delay}),{value},0)"
                store(2 + axis, f"ld({2 + axis})+{value}*{size}/672")
            continue
        if kind >= ROTATE:
            _, seconds, turns, radius, rpm = effect
            if rpm:
                rotate(f"{t}*{rpm * 2 / 60}*PI")
            if kind == ROTATE:
                continue
            last = max(1, ceil(duration * fps - 1e-8) - 1) / fps
            last = max(1 / fps, last - delay)
            span = min(seconds, last / (2 if kind == SPIRAL_BOTH else 1))
            if delay and kind == SPIRAL_OUT:
                last = span
            store(
                4, f"0.5+0.5*cos(PI*min(1,{t}/{span}))" if kind != SPIRAL_OUT else "0"
            )
            store(
                5,
                f"0.5+0.5*cos(PI*clip(({last}-{t})/{span},0,1))"
                if kind != SPIRAL_IN
                else "0",
            )
            if delay:
                store(4, f"ld(4)*gte((in-1)/{fps},{delay})")
            store(6, f"(ld(5)-ld(4))*{turns * 2}*PI")
            store(7, f"(ld(4)+ld(5))*{radius * size / 672}")
            store(2, "ld(2)+ld(7)*cos(ld(6))")
            store(3, "ld(3)+ld(7)*sin(ld(6))")
            scale("1-0.92*(ld(4)+ld(5))", "1-0.92*(ld(4)+ld(5))")
            continue
        store(4, displacement(effect, t))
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
