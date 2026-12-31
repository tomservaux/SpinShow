from pathlib import Path
import subprocess, tempfile, os
from imageio_ffmpeg import get_ffmpeg_exe
from PySide6.QtCore import QStandardPaths
from PySide6.QtGui import QImage


def render(sources, seconds, fit, preview=False, padding="black"):
    root = (
        Path(QStandardPaths.writableLocation(QStandardPaths.MoviesLocation))
        / "SpinShow"
    )
    root.mkdir(parents=True, exist_ok=True)
    # Inscribed square keeps every corner inside the circular blade path.
    side = 450 if fit else 638
    filt = (
        f"scale={side}:{side}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
        f"format=rgba,pad=672:672:(ow-iw)/2:(oh-ih)/2:{padding},setsar=1,"
        f"split[base][top];[base]drawbox=color={padding}:t=fill:replace=1[bg];"
        "[bg][top]overlay=shortest=1,format=yuv420p"
    )

    def run(args):
        p = subprocess.run(
            [get_ffmpeg_exe(), "-v", "error", "-nostdin", "-y", *args],
            capture_output=True,
        )
        if p.returncode:
            raise ValueError(p.stderr.decode(errors="replace")[-500:])
        return p.stdout

    with tempfile.TemporaryDirectory(dir=root) as temp:
        work = Path(temp)
        for i, path in enumerate(sources):
            still = Path(path).suffix.lower() in (
                ".png",
                ".jpg",
                ".jpeg",
                ".webp",
                ".bmp",
            )
            args = (
                ["-protocol_whitelist", "file,pipe"]
                + (["-loop", "1", "-framerate", "25"] if still else [])
                + ["-i", path, "-an", "-sn", "-vf", filt]
            )
            if preview:
                img = QImage.fromData(
                    run(
                        args
                        + [
                            "-frames:v",
                            "1",
                            "-f",
                            "image2pipe",
                            "-vcodec",
                            "png",
                            "pipe:1",
                        ]
                    )
                )
                if img.isNull():
                    raise ValueError("No video frame found.")
                return img
            run(
                args
                + (["-t", str(seconds)] if still else [])
                + [
                    "-r",
                    "25",
                    "-c:v",
                    "libx264",
                    "-crf",
                    "18",
                    "-preset",
                    "veryfast",
                    str(work / f"{i}.mp4"),
                ]
            )
        manifest = work / "playlist.txt"
        manifest.write_text("".join(f"file {i}.mp4\n" for i in range(len(sources))))
        result = work / "show.mp4"
        run(
            [
                "-f",
                "concat",
                "-i",
                str(manifest),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(result),
            ]
        )
        for n in range(1, 100000):
            dest = root / f"Show {n:03}.mp4"
            try:
                os.link(result, dest)
            except FileExistsError:
                continue
            return dest
        raise RuntimeError("No unused show name available.")
