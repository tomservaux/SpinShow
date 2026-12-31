"""Decode just the visible clip(s) at a requested show time, away from the GUI."""

from functools import lru_cache
from pathlib import Path
import subprocess
from imageio_ffmpeg import get_ffmpeg_exe
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QColor
from backdrop import fill_filter
from clip_transform import spatial_filter
from timeline import length
from composition import preview_args, split_stack, palette


@lru_cache(maxsize=48)
def duration(path, stamp):
    return length(path)


@lru_cache(maxsize=20)
def decode(path, stamp, side, padding, values, frame, offset, clip_duration):
    image = QImage(672, 672, QImage.Format_RGB32)
    if path.startswith("ms52://") or stamp is None:
        image.fill(Qt.black)
        painter = QPainter(image)
        painter.setPen(QColor("#8ae2ce"))
        font = painter.font()
        font.setPixelSize(28)
        painter.setFont(font)
        painter.drawText(
            image.rect().adjusted(116, 110, -116, -110),
            Qt.AlignCenter | Qt.TextWrapAnywhere,
            "Link original to preview\n" + path.split("/")[-1],
        )
        painter.end()
        return image
    if split_stack(values)[1]:
        args = [
            get_ffmpeg_exe(),
            *preview_args(
                path,
                offset,
                672,
                False,
                padding,
                clip_duration,
                values,
                side == 450,
                skip=frame / 20,
                fps=20,
            ),
        ]
    else:
        layout = spatial_filter(side, 672, values, frame=frame, duration=clip_duration)
        vf = (
            f"{layout},split[a][b];[a]{fill_filter(padding, 672)}[bg];"
            "[bg][b]overlay=shortest=1,format=rgb24"
        )
        args = [
            get_ffmpeg_exe(),
            "-v",
            "error",
            "-nostdin",
            "-threads",
            "2",
            "-filter_threads",
            "2",
            "-protocol_whitelist",
            "file,pipe",
        ]
        if offset:
            args.extend(["-ss", str(offset)])
        args.extend(
            [
                "-i",
                path,
                "-vf",
                vf,
                "-frames:v",
                "1",
                "-an",
                "-threads",
                "1",
                "-f",
                "rawvideo",
                "pipe:1",
            ]
        )
    data = subprocess.check_output(args, timeout=5, stderr=subprocess.PIPE)
    if len(data) != 672 * 672 * 3:
        raise ValueError("No frame at this position")
    return QImage(data, 672, 672, 2016, QImage.Format_RGB888).copy()


def render_frame(items, plan, t, fit, padding):
    # A crossfade can contain two clips. Clip durations already include both
    # overlaps, while the ruler assigns each overlap to the incoming clip.
    end = plan[-1][1] + plan[-1][2]
    t = min(max(0, t), max(0, end - 0.001))
    layers = []
    for i, (_, start, d, fade_in, fade_out, cross) in enumerate(plan):
        if not start <= t < start + d:
            continue
        path = items[i][0]
        local = t - start
        frame = int(local * 20 + 1e-6)
        values, bg = palette(tuple(items[i][6:]), padding)
        try:
            stamp = Path(path).stat().st_mtime_ns
        except OSError:
            stamp = None
        offset = 0
        stacked = bool(split_stack(values)[1])
        if stacked:
            offset = items[i][5]
        if (
            not stacked
            and stamp
            and Path(path).suffix.lower()
            not in (
                ".png",
                ".jpg",
                ".jpeg",
                ".webp",
                ".bmp",
            )
        ):
            trim = items[i][5] if len(items[i]) > 5 else 0
            offset = round((trim + frame / 20) % duration(path, stamp), 5)
        image = decode(
            path,
            stamp,
            450 if fit else 638,
            bg,
            values,
            frame if stacked or len(values) > 6 else 0,
            offset,
            d,
        )
        opacity = min(
            1,
            local / fade_in if fade_in else 1,
            (d - local) / fade_out if fade_out else 1,
        )
        weight = min(1, local / plan[i - 1][5]) if layers and plan[i - 1][5] else 1
        layers.append((image, opacity, weight))
    if not layers:
        raise ValueError("No clip here")
    canvas = QImage(672, 672, QImage.Format_RGB32)
    canvas.fill(Qt.black)
    p = QPainter(canvas)
    for image, opacity, weight in layers:
        # Apply fades before the dissolve.
        if opacity < 1:
            image = image.copy()
            shade = QPainter(image)
            shade.setOpacity(1 - opacity)
            shade.fillRect(image.rect(), Qt.black)
            shade.end()
        p.setOpacity(weight)
        p.drawImage(0, 0, image)
    p.end()
    return canvas
