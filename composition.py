"""Ordered layer sources and shared compositing for all SpinShow renderers."""

from pathlib import Path
from dataclasses import dataclass
from backdrop import fill_filter
from clip_transform import spatial_filter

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


def background(doc, i):
    return doc["backgrounds"][i] if doc.get("backgrounds") else None


def palette(values, default):
    if values and isinstance(values[-1], Extras):
        default = values[-1].background or default
        if not values[-1].layers:
            values = values[:-1]
    return values, default


def sequence_item(path, timing, extras, background=None):
    if not extras and background is None:
        return (path, *timing)
    stack = tuple((file, tuple(tail)) for file, tail, _ in extras or [])
    return (
        path,
        *timing,
        *(() if len(timing) > 4 else (0,)),
        Extras(stack, background),
    )


def split_stack(values):
    if values and isinstance(values[-1], Extras):
        return values[:-1], values[-1].layers
    return values, ()


def sources(item):
    pose, extra = split_stack(item[6:])
    return ((item[0], (item[5] if len(item) > 5 else 0, *pose)), *extra)


def composite(
    rows, side, size, color, duration, *, fps=20, skip=0, first=0, tag="m", single=False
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
        if j == 0:
            filters.append(f"[{tag}src0]split[{tag}fill][{tag}base]")
            filters.append(
                f"[{tag}fill]{fill_filter(color, size)}[{tag}bg]"
            )
            left, right = f"{tag}bg", f"{tag}base"
        else:
            left, right = f"{tag}mix{j - 1}", f"{tag}src{j}"
        filters.append(f"[{left}][{right}]overlay=format=rgb:shortest=1[{tag}mix{j}]")
    return args, filters, f"[{tag}mix{len(rows) - 1}]"


def preview_args(
    path, offset, size, animate, color, duration, values, fit, *, skip=0, fps=12
):
    pose, extra = split_stack(values)
    rows = ((path, (offset, *pose)), *extra)
    side = round(size * (450 if fit else 638) / 672)
    args, filters, output = composite(
        rows, side, size, color, duration, fps=fps, skip=skip, single=not animate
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
