"""Clip motion shared by the editor, scrubber, playback and publishing."""

from layer_filters import FILTERS, DISSOLVE, COLOR_DISSOLVE, valid_filter, valid_fade, FADE_MODES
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
    "Zoom · In", "Zoom · Out", "Zoom · Both",
)
MOTION_PATH = 24
MAX_POINTS = 24
ZOOM_IN, ZOOM_OUT, ZOOM_BOTH = range(25, 28)
ONE_SHOT = (ZOOM_IN, ZOOM_OUT, ZOOM_BOTH)
ZOOMS = (*ONE_SHOT, 1, 2)
MAX_SIZE = 10000
MAX_RATE = 100000


def direct_zoom(row):
    # A negative rate distinguishes new records from legacy positive frequencies.
    # Stored fields: mode, -rate, minimum size, maximum size, hide, optional start.
    return row[0] in ZOOMS and row[1] < 0


def zoom_limits(row):
    if direct_zoom(row):
        return row[2], row[3], -row[1], bool(row[4])
    half, _, _, distance = profile(row[:5])
    low, high = ((100-distance, 100) if row[0] in (2, ZOOM_OUT)
                 else (100, 100+distance))
    return low, high, distance/half, False


def zoom_expression(row, time):
    """Percent of placed size, evaluated at the clip clock in seconds."""
    kind, rate, low, high, _ = row[:5]
    delay = start_time(row)
    span = high-low
    distance = f"(max(0,{time}-{delay})*{-rate})"
    if kind in (1, 2):
        distance = f"mod({distance},{2*span})"
    if kind in (1, 2, ZOOM_BOTH):
        distance = f"max(0,{span}-abs({distance}-{span}))"
    else:
        distance = f"min({span},{distance})"
    value = f"({high}-{distance})" if kind in (ZOOM_OUT, 2) else f"({low}+{distance})"
    return f"if(lt({time},{delay}),100,{value})" if delay else value


def zoom_visibility(effects, fps, offset):
    # A zero-sized perspective quad is singular, so suppress its alpha instead.
    hide = []
    for row in effects:
        if not direct_zoom(row):
            continue
        low, high, rate, disappear = zoom_limits(row)
        if disappear:
            end = start_time(row)+(high-low)/rate*(2 if row[0] == ZOOM_BOTH else 1)
            hide.append(f"gte(n+{offset},{ceil(end*fps-1e-8)})")
        if low == 0:
            size = zoom_expression(row, f"((n+{offset})/{fps})")
            hide.append(f"lte({size},0.000001)")
    if not hide:
        return ""
    return ",colorchannelmixer=aa=0:enable='" + "+".join(hide) + "'"


# Retain all serialized IDs. Each family has a single picker entry.
FAMILIES = {
    "Zoom": {ZOOM_IN: "In", ZOOM_OUT: "Out", ZOOM_BOTH: "Both", 1: "Pulse", 2: "Pulse"},
    "Pan": {3: "Right", 4: "Left", 5: "Up", 6: "Diagonal"},
    "Rotate": {ROTATE: "Continuous", 7: "Rock", 8: "Turn and return"},
    "Stretch": {9: "Horizontal", 10: "Vertical", 11: "Squash and stretch"},
    "Spiral": {SPIRAL_IN: "In", SPIRAL_OUT: "Out", SPIRAL_BOTH: "Both"},
}
FAMILY = {k: family for family, modes in FAMILIES.items() for k in modes}
CHOICES = [(next(iter(modes)), title) for title, modes in FAMILIES.items()]
CHOICES += [(MOTION_PATH, NAMES[MOTION_PATH]), *((k, info[0]) for k, info in FILTERS.items())]
NAMES = tuple(
    f"{FAMILY[i]} · {FAMILIES[FAMILY[i]][i]}" + (" out first" if i == 2 else "")
    if i in FAMILY else name for i, name in enumerate(NAMES)
)


def parameters(index):
    if index in ONE_SHOT:
        index = 2 if index == ZOOM_OUT else 1
    return EFFECTS[index]


def effect_label(row):
    name = NAMES[row[0]]
    if len(row) in (8, 9) and row[0] in FILTERS:
        return f"{name} · {FADE_MODES[row[6]-1]}"
    return name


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
    if index in ZOOMS:
        if index == ZOOM_IN:
            return (index, -200, 100, 500, 0)
        if index in (ZOOM_OUT, 2):
            return (index, -50, 50, 100, 0)
        return (index, -50, 100, 150, 0)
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
    _, _, amount, _, speed, accel = parameters(index)
    return (index, 0.4, amount, speed, accel)


def valid_motion(values):
    if len(values) in (8, 9):
        return valid_fade(values)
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
    if direct_zoom(values):
        return (0.01 <= -f <= MAX_RATE and 0 <= d < v <= MAX_SIZE
                and type(a) is int and (a == 0 or (a == 1 and k in ONE_SHOT)))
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
        and (0 < k < len(EFFECTS) or k in ONE_SHOT)
        and 0.05 <= f <= 3
        and 0.1 <= d <= parameters(k)[3]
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
    if values[0] in (ZOOM_IN, ZOOM_OUT):
        t = f"min({half},{t})"
    elif values[0] == ZOOM_BOTH:
        t = f"max(0,{half}-abs({t}-{half}))"
    else:
        t = f"({half}-abs(mod({t},{2 * half})-{half}))"
    return (
        f"({accel * 0.5}*{t}*{t}-{accel * 0.5}*pow(max(0,{t}-{ramp}),2)"
        f"-{accel * 0.5}*pow(max(0,{t}-{half - ramp}),2))"
    )


def motions(values):
    """Decode legacy effects, timed filters (-1 shared, -2 independent durations) and variable-size paths."""
    rows = []
    i = 0
    while i < len(values):
        if values[i] in (-1, -2):
            length = 8 if values[i] == -1 else 9
            row = tuple(values[i+1:i+1+length])
            if len(row) != length or row[0] not in FILTERS:
                raise ValueError("Invalid timed visual effect")
            rows.append(row)
            i += 1 + length
            continue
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
        if len(row) in (8, 9) and row[0] in FILTERS:
            result.extend((-1 if len(row) == 8 else -2, *row))
            continue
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
        if ROTATE <= kind <= SPIRAL_BOTH:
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
        if direct_zoom(row):
            value = zoom_expression(row, f"((in-1)/{fps})")
            store(4, f"max(0.0001,{value}/100)")
            scale("ld(4)", "ld(4)")
            continue
        store(4, displacement(effect, t))
        if kind in (1, 2, 9, 10, 11, *ONE_SHOT):
            factor = "1-ld(4)/100" if kind in (2, ZOOM_OUT) else "1+ld(4)/100"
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
