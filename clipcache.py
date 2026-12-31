"""MS52 input-size copies. Never resize an original in place."""

from pathlib import Path
from PIL import Image, ImageOps
from imageio_ffmpeg import get_ffmpeg_exe
import subprocess, shutil


def native_copy(source, target, prepared=False, padding="clear"):
    source = Path(source)
    if prepared:
        # The timeline encoder has already produced a 672-square 20 fps MP4.
        shutil.copyfile(source, target)
        return
    if source.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        with Image.open(source) as raw:
            image = ImageOps.exif_transpose(raw).convert("RGBA")
            image = ImageOps.contain(image, (672, 672), Image.Resampling.LANCZOS)
            bg = Image.new(
                "RGBA", (672, 672), (0, 0, 0, 0) if padding == "clear" else padding
            )
            bg.alpha_composite(
                image, ((672 - image.width) // 2, (672 - image.height) // 2)
            )
            bg.save(target, "WEBP", quality=92, method=5)
        return
    color = "black" if padding == "clear" else padding
    vf = (
        "fps=20,scale=672:672:force_original_aspect_ratio=decrease:force_divisible_by=2,"
        f"format=rgba,pad=672:672:(ow-iw)/2:(oh-ih)/2:{color},setsar=1,split[base][top];"
        f"[base]drawbox=color={color}:t=fill:replace=1[bg];[bg][top]overlay=shortest=1,format=yuv420p"
    )
    subprocess.run(
        [
            get_ffmpeg_exe(),
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            str(source),
            "-an",
            "-sn",
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-crf",
            "19",
            "-preset",
            "fast",
            "-movflags",
            "+faststart",
            "-f",
            "mp4",
            str(target),
        ],
        check=True,
        timeout=900,
    )
