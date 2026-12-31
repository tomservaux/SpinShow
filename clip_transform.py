"""Shared geometry for the Qt editor and the FFmpeg renderer."""

from layer_filters import filters, FILTERS
from motion import valid_motion, animated_corner, motions, pack, zoom_visibility
from math import cos, sin, radians, isfinite
from PySide6.QtGui import QTransform

# Scale, center offsets in display pixels, shear factors, clockwise degrees.
DEFAULT = (1, 0, 0, 0, 0, 0)


def geometry(values):
    return tuple(values[:6]) + DEFAULT[len(values) :]


def valid_timing(times):
    if not (
        len(times) in (4, 5, 6) or len(times) >= 11
    ) or not all(isinstance(x, (int, float)) and isfinite(x) for x in times):
        return False
    try:
        effects = motions(times[11:])
    except ValueError:
        return False
    scale, x, y, h, v, a = geometry(times[5:])
    return (
        all(valid_motion(effect) for effect in effects)
        and times[0] >= 0.15
        and all(0 <= x <= 3600 for x in times[:5])
        and 0.1 <= scale <= 2.5
        and max(abs(x), abs(y)) <= 300
        and max(abs(h), abs(v)) <= 0.85
        and abs(a) <= 180
    )


def transform(values):
    _, x, y, h, v, a = geometry(values)
    c, s = cos(radians(a)), sin(radians(a))
    return QTransform(c - s * v, s + c * v, c * h - s, s * h + c, x, y)


def spatial_filter(side, size, values, fps=20, *, frame=None, skip=0, duration=1, pivot=(0, 0)):
    """Use a transparent border so FFmpeg never extends visible edge pixels."""
    scale, *pose = geometry(values)
    base = round(side * scale / 2) * 2
    effects = motions(values[6:])
    motion = pack(effect for effect in effects if effect[0] not in FILTERS)
    visual = filters(effects, size, duration, fps, skip if frame is None else frame)
    if not any(pose) and not motion:
        return (
            f"scale={base}:{base}:force_original_aspect_ratio=decrease:force_divisible_by=2{visual},"
            f"format=rgba,crop=w='min(iw,{size})':h='min(ih,{size})',pad={size}:{size}:(ow-iw)/2:(oh-ih)/2:black@0,setsar=1"
        )
    base = min(base, size - 4)
    m = transform(values)
    factor = size / 672
    m.scale(scale * side / base, scale * side / base)
    half = size / 2
    coords = []
    for i, (x, y) in enumerate(
        [(-half, -half), (half, -half), (-half, half), (half, half)]
    ):
        u, v = m.map(x, y)
        cx, cy = half + factor * m.dx(), half + factor * m.dy()
        if motion:
            xx, yy = animated_corner(
                motion,
                fps,
                size,
                cx + pivot[0] * factor,
                cy + pivot[1] * factor,
                round(u - m.dx() - pivot[0] * factor, 7),
                round(v - m.dy() - pivot[1] * factor, 7),
                duration,
            )
        else:
            xx, yy = u - m.dx() + cx, v - m.dy() + cy
        coords.extend([f"x{i}='{xx}'", f"y{i}='{yy}'"])
    if motion:
        if frame is None:
            coords.append("eval=frame")
        if skip or frame is not None:
            index = str(frame) if frame is not None else f"(in-1+{skip})"
            coords = [part.replace("(in-1)", index) for part in coords]
    return (
        f"scale={base}:{base}:force_original_aspect_ratio=decrease:force_divisible_by=2{visual},"
        f"format=gbrap,pad={size}:{size}:(ow-iw)/2:(oh-ih)/2:black@0,setsar=1,"
        "perspective=sense=destination:" + ":".join(coords) + ",format=rgba"
        + zoom_visibility(effects, fps, skip if frame is None else frame)
    )
