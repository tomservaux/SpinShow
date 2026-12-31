"""Encode MS52 JPEG frames and append a new entry through the two fan sockets."""

import io, os, socket, struct, secrets, subprocess, tempfile, time
from pathlib import Path
from PIL import Image, ImageStat
from imageio_ffmpeg import get_ffmpeg_exe
from display import Display, packet, remove_entries


def prepare(source, seconds, fit, output, prepared=False, progress=None, comment=b""):
    still = Path(source).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp")
    side = 450 if fit else 638
    vf = (
        f"scale={side}:{side}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
        "format=rgba,pad=672:672:(ow-iw)/2:(oh-ih)/2:black,setsar=1"
    )
    if prepared:
        vf = "format=rgba"
    if not still:
        vf += ",fps=20"
    args = [
        get_ffmpeg_exe(),
        "-loglevel",
        "error",
        "-nostdin",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(source),
        "-an",
        "-sn",
        "-vf",
        vf,
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "pipe:1",
    ]
    idx = bytearray(b"\xa5" + bytes(7))
    count = 0
    bright = 0
    with subprocess.Popen(
        args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as proc:
        try:
            while True:
                data = proc.stdout.read(672 * 672 * 4)
                if not data:
                    break
                if count >= 12000:
                    raise ValueError("Choose a clip up to 10 minutes long.")
                rgba = Image.frombytes("RGBA", (672, 672), data)
                im = Image.new("RGB", rgba.size)
                im.paste(rgba, mask=rgba.getchannel("A"))
                bright = max(bright, round(ImageStat.Stat(im.convert("L")).mean[0]))
                jpeg = io.BytesIO()
                im.save(
                    jpeg, "JPEG", quality=88, subsampling=2,
                    comment=comment if count == 0 else b"",
                )
                length = jpeg.tell()
                idx.extend(struct.pack("<II", 512 + output.tell(), length))
                output.write(jpeg.getbuffer())
                output.write(bytes(-length % 4))
                count += 1
                if progress:
                    progress(count)
                if still:
                    break
            if not still and proc.wait():
                raise ValueError("Could not decode video.")
        finally:
            if proc.poll() is None:
                proc.kill()
    if count == 0:
        raise ValueError("No frames found")
    size = output.tell()
    output.write(idx)
    output.seek(0)
    duration = round(seconds * 1000000) if still else 50000
    header = struct.pack(
        "<4sB3x5I2B6xIIH",
        b"FTLV",
        1,
        512 + size + len(idx),
        512,
        size,
        0,
        len(idx),
        bright,
        bright,
        duration,
        count,
        (count * duration + 999999) // 1000000,
    )
    return header, 0 if still else 2


def check_display(d, expected, expected_state):
    if d.params[69] != 0 or struct.unpack_from("<HHH", d.params, 70) != (
        638,
        672,
        672,
    ):
        raise ValueError("Unsupported display format")
    before = d.playlist()
    if expected is not None and before != expected:
        raise ValueError("Fan playlist changed. Refresh before publishing.")
    if expected_state is not None:
        mode, number = d.playback()
        if mode != expected_state[0] or (mode and number != expected_state[1]):
            raise ValueError(
                "Live show changed. Review it before publishing again."
            )
    return before


def trim_playlist(entries, state, keep, report):
    with Display() as d:
        check_display(d, entries, state)
        if keep < len(entries):
            remove_entries(d, entries, report, keep=keep)
    return entries[:keep]


def upload(
    source,
    seconds,
    fit,
    name=None,
    report=lambda x: None,
    prepared=False,
    *,
    expected=None,
    expected_state=None,
    removing=None,
    encoded=None,
    sent=None,
    stage=None,
    payload=None,
    required_bytes=0,
    keep=0,
):
    def notify(key, message):
        report(message)
        if stage:
            stage(key, message)

    name = name or Path(source).stem
    name = name.encode()[:95].decode(errors="ignore").strip()
    if not name:
        raise ValueError("A name is required")
    with payload[0].open("rb") if payload else tempfile.TemporaryFile() as f:
        header, kind = (
            payload[1:]
            if payload
            else prepare(source, seconds, fit, f, prepared, encoded)
        )
        ident = secrets.token_hex(4).upper().encode()
        notify("check", "Checking the display…")
        with Display() as d:
            before = check_display(d, expected, expected_state)
            if any(
                (n == name and removing is None) or key == ident for n, key, _ in before
            ):
                raise ValueError("Already on the fan. Choose another name.")
            size = os.fstat(f.fileno()).st_size
            if (
                max(size + 512, required_bytes)
                >= struct.unpack_from("<I", d.params, 4)[0] * 1024**2
            ):
                raise ValueError("Not enough space on the fan.")
            if removing is not None and before:
                if expected is None:
                    raise ValueError("Review the playlist before removing files.")
                remove_entries(d, expected, removing, keep=keep)
                before = before[:keep]
            meta = struct.pack("<101sB9sBH", name.encode(), 1, ident, kind, 512)
            with socket.create_connection(
                ("10.10.10.1", 50115), 15, source_address=(d.s.getsockname()[0], 0)
            ) as data:
                time.sleep(0.5)
                d.s.sendall(packet(48, meta))
                response = d.receive(48, 15)
                if response != b"\x00":
                    raise ValueError(f"Upload declined ({response.hex()})")
                notify("send", "Sending frames…")
                beat = time.monotonic()
                while chunk := f.read(16384):
                    data.sendall(chunk)
                    if sent:
                        sent(f.tell(), size)
                    if time.monotonic() - beat > 2:
                        d.s.sendall(packet(20))
                        beat = time.monotonic()
                time.sleep(1)
                d.s.sendall(packet(54, header))
                notify("verify", "Checking transfer…")
                response = d.receive(48, 30)
                if response != b"\xff":
                    raise ValueError(
                        f"Upload unconfirmed ({response.hex()}). Refresh before retrying."
                    )
            after = d.playlist()
            if removing is not None and len(after) != len(before) + 1:
                raise ValueError(
                    "Unexpected playlist after publishing. Refresh the display."
                )
            if not all(x in after for x in before) or not any(
                key == ident for _, key, _ in after
            ):
                raise ValueError(
                    "Refresh and verify the fan playlist before sending again."
                )
            return after, None
