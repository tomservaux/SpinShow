"""Ordered layer sources and shared compositing for all SpinShow renderers."""

from pathlib import Path
from dataclasses import dataclass
from backdrop import fill_filter
from clip_transform import spatial_filter
from motion import pack

STILLS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def extra_rows(project, index):
    return project["layers"][index] if project.get("layers") else []


def all_rows(project):
    for i, row in enumerate(project["items"]):
        yield row
        yield from extra_rows(project, i)


@dataclass(frozen=True)
class Extras:
    layers: tuple
    background: str | None
    effects: tuple = ()
    group: tuple = ()
    groups: tuple = ()


def layer_groups(values):
    return values[-1].groups if values and isinstance(values[-1], Extras) else ()


def group_center(rows):
    from clip_transform import geometry
    poses = [geometry(tail[1:]) for _, tail in rows]
    return tuple((min(p[i] for p in poses)+max(p[i] for p in poses))/2 for i in (1,2))


def group_pose(values):
    return values[-1].group if values and isinstance(values[-1], Extras) else ()


def clip_fx(values):
    return values[-1].effects if values and isinstance(values[-1], Extras) else ()


def layered(values):
    return bool(group_pose(values) or clip_fx(values) or split_stack(values)[1])


def background(doc, i):
    return doc["backgrounds"][i] if doc.get("backgrounds") else None


def palette(values, default):
    if values and isinstance(values[-1], Extras):
        default = values[-1].background or default
        if not layered(values):
            values = values[:-1]
    return values, default


def sequence_item(path, timing, extras, background=None, clip_data=None):
    effects = pack(effect for _, effect in (clip_data or {}).get("stack", []))
    group = tuple((clip_data or {}).get("pose", []))
    groups = tuple((g["members"][0], g["members"][-1]+1, pack(e for _, e in g["stack"]))
                   for g in (clip_data or {}).get("groups", []))
    if not extras and background is None and not effects and not group and not groups:
        return (path, *timing)
    stack = tuple((file, tuple(tail)) for file, tail, _ in extras or [])
    return (
        path,
        *timing,
        *(() if len(timing) > 4 else (0,)),
        Extras(stack, background, effects, group, groups),
    )


def split_stack(values):
    if values and isinstance(values[-1], Extras):
        return values[:-1], values[-1].layers
    return values, ()


def sources(item):
    pose, extra = split_stack(item[6:])
    return ((item[0], (item[5] if len(item) > 5 else 0, *pose)), *extra)


def composite(
    rows,
    side,
    size,
    color,
    duration,
    *,
    fps=20,
    skip=0,
    first=0,
    tag="m",
    single=False,
    effects=(),
    group_pose_values=(),
    groups=(),
):
    """Composite transparent transformed inputs bottom first, before clip fades."""
    from timeline import length

    args = []
    filters = []
    for j, (path, tail) in enumerate(rows):
        still = Path(path).suffix.lower() in STILLS
        offset = (tail[0] if tail else 0) + skip
        args += ["-threads", "1", "-protocol_whitelist", "file,pipe"]
        if not single:
            args += (
                ["-loop", "1", "-framerate", str(fps)]
                if still
                else ["-stream_loop", "-1"]
            )
        if offset and not still:
            args += ["-ss", str(offset % length(path))]
        if not single:
            args += ["-t", str(duration - skip)]
        args += ["-i", path]
        frame = round(skip * fps)
        pose = spatial_filter(
            side,
            size,
            tail[1:],
            fps,
            skip=frame,
            frame=frame if single else None,
            duration=duration,
        )
        prefix = "" if single else f"fps={fps},"
        filters.append(
            f"[{first + j}:v]{prefix}{pose},setpts=PTS-STARTPTS,format=rgba[{tag}src{j}]"
        )

    from clip_transform import DEFAULT
    from itertools import groupby
    from layer_filters import FILTERS
    from motion import motions

    def apply_stack(source, packed, output, pose=(), pivot=(0,0)):
        stages = []
        for _, group in groupby(motions(packed), lambda row: row[0] in FILTERS):
            stages.append(spatial_filter(
                size, size, DEFAULT + pack(group), fps, skip=frame,
                frame=frame if single else None, duration=duration, pivot=pivot,
            ))
        if pose:
            stages.append(spatial_filter(size, size, pose, fps, duration=duration))
        if not stages:
            return source
        filters.append(f"{source}{','.join(stages)},format=rgba[{tag}{output}]")
        return f"[{tag}{output}]"

    def overlay(inputs, prefix):
        left = inputs[0]
        for i, right in enumerate(inputs[1:]):
            result = f"[{tag}{prefix}{i}]"
            filters.append(f"{left}{right}overlay=format=rgb:shortest=1{result}")
            left = result
        return left

    filters.append(f"[{tag}src0]split[{tag}fill][{tag}base]")
    filters.append(f"[{tag}fill]{fill_filter(color, size)}[{tag}bg]")
    sources = [f"[{tag}base]", *(f"[{tag}src{i}]" for i in range(1,len(rows)))]
    # Keep original layer slots stable while collapsing children before parents.
    for key, (lo, hi, packed) in sorted(enumerate(groups), key=lambda e: e[1][1]-e[1][0]):
        if packed:
            combined = overlay([s for s in sources[lo:hi] if s], f"g{key}mix")
            sources[lo] = apply_stack(combined, packed, f"g{key}fx",
                                      pivot=group_center(rows[lo:hi]))
            sources[lo+1:hi] = [None] * (hi-lo-1)
    sources = [s for s in sources if s]
    if effects or group_pose_values:
        combined = overlay(sources, "mix")
        sources = [apply_stack(combined, effects, "fx", group_pose_values)]
    out = overlay([f"[{tag}bg]", *sources], "result")
    return args, filters, out


def preview_args(
    path, offset, size, animate, color, duration, values, fit, *, skip=0, fps=12
):
    pose, extra = split_stack(values)
    rows = ((path, (offset, *pose)), *extra)
    side = round(size * (450 if fit else 638) / 672)
    args, filters, output = composite(
        rows,
        side,
        size,
        color,
        duration,
        fps=fps,
        skip=skip,
        single=not animate,
        effects=clip_fx(values),
        group_pose_values=group_pose(values),
        groups=layer_groups(values),
    )
    filters.append(
        output + "format=rgb24" + (",realtime" if animate else "") + "[screen]"
    )
    return [
        "-v",
        "error",
        "-nostdin",
        "-filter_complex_threads",
        "1",
        *args,
        "-filter_complex",
        ";".join(filters),
        "-map",
        "[screen]",
        "-an",
        *([] if animate else ["-frames:v", "1"]),
        "-threads",
        "1",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
