from pathlib import Path
from functools import lru_cache
from math import pi, sin, cos
import regex
from PIL import Image, ImageFont, ImageDraw
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import (
    QPainter,
    QColor,
    QFontMetricsF,
    QImage,
    QPainterPath,
    QTextCursor,
)
from PySide6.QtWidgets import QPlainTextEdit

font = ImageFont.truetype(str(Path(__file__).with_name("NotoColorEmoji.ttf")), 109)


@lru_cache(maxsize=256)
def icon(s):
    pic = Image.new("RGBA", (136, 128))
    ImageDraw.Draw(pic).text((0, 0), s, font=font, embedded_color=True)
    return QImage(pic.tobytes(), 136, 128, QImage.Format_RGBA8888).copy()


class Layout:
    def __init__(self, dlg):
        self.lines = []
        for line in dlg.text.toPlainText().split("\n"):
            self.lines.append(
                [
                    (
                        s,
                        bool(
                            regex.search(
                                r"\p{Extended_Pictographic}|\p{Regional_Indicator}|\u20e3",
                                s,
                            )
                        ),
                    )
                    for s in regex.findall(r"\X", line)
                ]
            )
        self.font = dlg.fonts.currentFont()
        self.font.setBold(dlg.bold.isChecked())
        self.color = dlg.color
        self.motion = dlg.motion.currentText()
        lo, hi, best = 6, dlg.size.value(), 0
        while lo <= hi:
            size = (lo + hi) // 2
            self.font.setPixelSize(size)
            fm = QFontMetricsF(self.font)
            widths = [
                [size * 1.18 if e else fm.horizontalAdvance(s) for s, e in line]
                for line in self.lines
            ]
            height = max(size * 1.22, fm.height())
            if max(map(sum, widths)) <= 976 and height * len(widths) <= 976:
                best = size
                self.widths = widths
                self.height = height
                lo = size + 1
            else:
                hi = size - 1
        self.valid = bool(best and dlg.text.toPlainText().strip())
        self.cells = []
        self.stops = []
        if not best:
            return
        self.font.setPixelSize(best)
        y = 24 + (976 - self.height * len(self.lines)) * dlg.vertical.currentIndex() / 2
        pos = 0
        for line, widths in zip(self.lines, self.widths):
            x = 24 + (976 - sum(widths)) * dlg.horizontal.currentIndex() / 2
            self.stops.append((x, y, pos))
            for (s, emoji), w in zip(line, widths):
                self.cells.append((x, y, w, s, emoji, pos))
                x += w
                pos += len(s.encode("utf-16-le")) // 2
                self.stops.append((x, y, pos))
            y += self.height
            pos += 1

    def render(self, t=0, cursor=None):
        out = QImage(1024, 1024, QImage.Format_ARGB32)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setFont(self.font)
        p.setPen(self.color)
        fm = QFontMetricsF(self.font)
        for x, y, w, s, e, pos in self.cells:
            h = self.height
            if cursor and cursor.selectionStart() <= pos < cursor.selectionEnd():
                p.fillRect(QRectF(x, y, w, h), QColor("#235983"))
            if not e:
                p.drawText(QPointF(x, y + (h + fm.ascent() - fm.descent()) / 2), s)
                continue
            p.save()
            p.translate(x + w / 2, y + h / 2)
            a = 2 * pi * t
            if cursor is None:
                if self.motion == "Bounce":
                    p.translate(0, -0.18 * h * abs(sin(a)))
                if self.motion == "Wiggle":
                    p.rotate(18 * sin(2 * a))
                if self.motion == "Spin":
                    p.rotate(t * 360)
                if self.motion == "Pulse":
                    p.scale(0.87 + 0.13 * cos(a), 0.87 + 0.13 * cos(a))
                if self.motion == "Wave":
                    p.translate(0, 0.16 * h * sin(a + pos))
                if self.motion == "Twinkle":
                    p.setOpacity(0.62 + 0.38 * cos(2 * a + pos))
            p.drawImage(QRectF(-w * 0.48, -w * 0.45, w * 0.96, w * 0.90), icon(s))
            p.restore()
        if cursor:
            for x, y, pos in self.stops:
                if cursor.position() == pos:
                    p.fillRect(QRectF(x, y, 6, self.height), QColor("#7fffd4"))
        p.end()
        return out


class Canvas(QPlainTextEdit):
    def __init__(self, dlg):
        super().__init__(dlg)
        self.dlg = dlg
        self.setFixedSize(638, 638)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet("border:none;background:#151b25")
        self.setTabChangesFocus(True)
        self.cursorPositionChanged.connect(self.viewport().update)
        self.setAccessibleName("Circular text preview")

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.viewport().update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.viewport().update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.position(e, False)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self.position(e, True)

    def mouseReleaseEvent(self, e):
        pass

    def position(self, e, keep):
        self.setFocus()
        model = self.dlg.model
        if not model.stops:
            return
        x, y = e.position().toTuple()
        x = (x - self.start) * 1024 / self.width_px
        y = (y - self.start) * 1024 / self.width_px
        pos = min(
            model.stops,
            key=lambda v: (
                abs(
                    int((y - model.stops[0][1]) // model.height)
                    - round((v[1] - model.stops[0][1]) / model.height)
                )
                * 2000
                + abs(v[0] - x)
            ),
        )[2]
        c = self.textCursor()
        c.setPosition(pos, QTextCursor.KeepAnchor if keep else QTextCursor.MoveAnchor)
        self.setTextCursor(c)

    def paintEvent(self, e):
        d = self.dlg
        if not hasattr(d, "model"):
            return
        p = QPainter(self.viewport())
        p.fillRect(self.rect(), QColor("#151b25"))
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        mask = QPainterPath()
        mask.addEllipse(0, 0, 638, 638)
        p.setClipPath(mask)
        p.fillRect(self.rect(), Qt.black)
        self.width_px = 450 if d.fit.currentIndex() == 0 else 638
        self.start = (638 - self.width_px) / 2
        if not self.toPlainText() and not self.hasFocus():
            p.setPen(Qt.white)
            p.drawText(self.rect(), Qt.AlignCenter, "Click here to type")
            p.end()
            return
        pic = d.model.render(cursor=self.textCursor()) if self.hasFocus() else d.preview
        p.drawImage(QRectF(self.start, self.start, self.width_px, self.width_px), pic)
        p.end()
