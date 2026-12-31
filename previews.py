"""Silent timeline previews rendered on demand without blocking the GUI."""

from pathlib import Path
import re
from PySide6.QtGui import QImageReader
from backdrop import fill_filter
from clip_transform import spatial_filter
from composition import preview_args, split_stack, palette
from PySide6.QtCore import Qt, QObject, QProcess, QTimer
from PySide6.QtWidgets import QFrame, QVBoxLayout, QLabel, QApplication
from PySide6.QtGui import QColor, QImage, QPixmap, QCursor, QPainter, QPainterPath

HOVER = 144
from imageio_ffmpeg import get_ffmpeg_exe


def args(path, offset, size, animate, color, duration, values=(), fit=False):
    if split_stack(values)[1]:
        return preview_args(path, offset, size, animate, color, duration, values, fit)
    side = round(size * (450 if fit else 638) / 672)
    vf = (
        f"fps=12,{spatial_filter(side, size, values, 12, duration=duration)},"
        f"split[a][b];[a]{fill_filter(color, size)}[bg];[bg][b]overlay=shortest=1,format=rgb24"
    )
    if not animate:
        vf = vf.removeprefix("fps=12,")
    return (
        [
            "-v",
            "error",
            "-nostdin",
            "-threads",
            "1",
            "-filter_complex_threads",
            "1",
            "-protocol_whitelist",
            "file,pipe",
        ]
        + (
            ["-re", "-loop", "1", "-framerate", "12"]
            if animate
            and Path(path).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp")
            else ["-re", "-stream_loop", "-1"]
            if animate
            else []
        )
        + (["-ss", str(offset)] if offset else [])
        + ["-i", path, "-an", "-sn", "-vf", vf]
        + (["-t", str(duration)] if animate else ["-frames:v", "1"])
        + ["-threads", "1", "-f", "rawvideo", "pipe:1"]
    )


def picture(data, side):
    return QPixmap.fromImage(
        QImage(bytes(data), side, side, side * 3, QImage.Format_RGB888).copy()
    )


def rounded(pix):
    out = QPixmap(HOVER, HOVER)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(0, 0, HOVER, HOVER, 8, 8)
    p.setClipPath(clip)
    p.setOpacity(0.91)
    p.drawPixmap(out.rect(), pix)
    p.end()
    return out


class ClipHover(QFrame):
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor(160, 204, 221, 125))
        painter.setBrush(QColor(22, 33, 47, 218))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 13, 13)
        painter.end()


class Previews(QObject):
    def __init__(self, strip):
        super().__init__(strip)
        self.strip = strip
        self.frames = {}
        self.sizes = {}
        self.keys = []
        self.pending = []
        self.process = QProcess(self)
        self.process.finished.connect(self.next_frame)
        self.hover = -1
        self.decoder = None
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.open)
        self.popup = ClipHover(strip, Qt.ToolTip | Qt.FramelessWindowHint)
        self.popup.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.popup.setAttribute(Qt.WA_TranslucentBackground)
        self.popup.setWindowOpacity(0.91)
        self.popup.setObjectName("clipHover")
        self.popup.setStyleSheet("""
            QFrame#clipHover {background:transparent;border:none;}
            QFrame#clipHover QLabel {background:transparent;color:#f2f6fa;border:none;padding:0;font-size:11px;}
        """)
        col = QVBoxLayout(self.popup)
        col.setContentsMargins(7, 7, 7, 6)
        col.setSpacing(4)
        self.image = QLabel()
        self.image.setFixedSize(HOVER, HOVER)
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setWordWrap(True)
        self.title = QLabel()
        self.title.setFixedWidth(HOVER)
        self.title.setWordWrap(False)
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setTextFormat(Qt.PlainText)
        col.addWidget(self.image)
        col.addWidget(self.title)
        QApplication.instance().aboutToQuit.connect(self.shutdown)

    def sync(self, paths, offsets, color, scales):
        self.hide()
        self.keys = []
        for i, path in enumerate(paths):
            if not path or path.startswith("ms52://"):
                self.keys.append(None)
                continue
            try:
                stamp = Path(path).stat().st_mtime_ns
            except OSError:
                self.keys.append(None)
                continue
            still = Path(path).suffix.lower() in (
                ".png",
                ".jpg",
                ".jpeg",
                ".bmp",
                ".webp",
            )
            pose, bg = palette(scales[i], color)
            self.keys.append(
                (
                    path,
                    0 if still else offsets[i],
                    bg,
                    stamp,
                    still,
                    pose,
                    self.strip.fit,
                )
            )
        self.frames = {k: v for k, v in self.frames.items() if k in self.keys}
        self.sizes = {k: self.sizes[k] for k in self.keys if k in self.sizes}
        self.pending = list(
            dict.fromkeys(k for k in self.keys if k and k not in self.frames)
        )
        self.pump()

    def pump(self):
        if self.process.state() != QProcess.NotRunning or not self.pending:
            return
        self.current = self.pending.pop(0)
        path, offset, color, *_ = self.current
        command = args(path, offset, 80, False, color, 1, *self.current[-2:])
        if not self.strip.remote and not self.current[4] and "-vf" in command:
            # Reuse the thumbnail decoder for oriented video/GIF dimensions.
            command[1] = "info"
            vf = command.index("-vf") + 1
            command[vf] = "showinfo," + command[vf]
        self.process.start(get_ffmpeg_exe(), command)

    def source_size(self, key):
        if key not in self.sizes and key[4]:
            reader = QImageReader(key[0])
            size = reader.size()
            if size.isValid() and not size.isEmpty():
                if reader.transformation().value & 4:
                    size.transpose()
                self.sizes[key] = (size.width(), size.height())
        return self.sizes.get(key)

    def next_frame(self, *_):
        data = self.process.readAllStandardOutput()
        log = bytes(self.process.readAllStandardError())
        if self.current in self.keys and not self.current[4]:
            match = re.search(rb"Parsed_showinfo[^\n]* s:(\d+)x(\d+)", log)
            if match:
                self.sizes[self.current] = tuple(map(int, match.groups()))
        if len(data) == 80 * 80 * 3 and self.current in self.keys:
            self.frames[self.current] = picture(data, 80)
            self.strip.update()
        self.pump()

    def get(self, i):
        return self.frames.get(self.keys[i]) if i < len(self.keys) else None

    def point(self, i):
        if i == self.hover:
            return
        self.hide()
        self.hover = i
        self.delay.start(260)

    def open(self):
        i = self.hover
        if i < 0 or i >= len(self.keys) or not self.strip.isVisible():
            return
        path, _, duration, *_ = self.strip.items[i]
        name = (
            path
            if self.strip.remote
            else (
                path.split("/", 3)[-1]
                if path.startswith("ms52://")
                else Path(path).name
            )
        )
        self.title.setText(
            self.title.fontMetrics().elidedText(name, Qt.ElideMiddle, HOVER - 2)
            + f"\n{duration:g} s"
        )
        self.image.setText("Only on the MS52\nLink an original to preview this clip.")
        self.popup.adjustSize()
        cursor = QCursor.pos()
        screen = QApplication.screenAt(cursor) or QApplication.primaryScreen()
        bounds = screen.availableGeometry()
        y = cursor.y() - self.popup.height() - 18
        if y < bounds.top():
            y = cursor.y() + 22
        self.popup.move(
            max(
                bounds.left(),
                min(
                    cursor.x() - self.popup.width() // 2,
                    bounds.right() - self.popup.width(),
                ),
            ),
            y,
        )
        self.popup.show()
        key = self.keys[i]
        if not key:
            return
        self.image.setText("Loading preview…")
        if self.get(i):
            self.image.setPixmap(rounded(self.get(i)))
        path, offset, color, _, still, scale, fit = key
        still = still and len(scale) <= 6 and not split_stack(scale)[1]
        self.decoder = proc = QProcess(self)
        buf = bytearray()

        def update():
            if self.decoder != proc:
                return
            buf.extend(bytes(proc.readAllStandardOutput()))
            n = HOVER * HOVER * 3
            while len(buf) >= n:
                self.image.setPixmap(rounded(picture(buf[:n], HOVER)))
                del buf[:n]

        proc.readyReadStandardOutput.connect(update)

        def play():
            if self.decoder == proc:
                proc.start(
                    get_ffmpeg_exe(),
                    args(path, offset, HOVER, not still, color, duration, scale, fit),
                )

        def end(code, status):
            if self.decoder != proc:
                return
            if code:
                self.image.setText("Preview unavailable")
            elif not still:
                QTimer.singleShot(30, play)

        proc.finished.connect(end)
        play()

    def hide(self):
        self.delay.stop()
        self.hover = -1
        self.popup.hide()
        if self.decoder:
            proc = self.decoder
            self.decoder = None
            if proc.state() != QProcess.NotRunning:
                proc.finished.connect(proc.deleteLater)
                proc.kill()
                proc.waitForFinished(300)
            else:
                proc.deleteLater()

    def shutdown(self):
        self.hide()
        self.pending.clear()
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()
            self.process.waitForFinished(1000)
