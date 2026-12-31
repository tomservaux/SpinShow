"""Render one normalized loop, with identical transforms in preview and export."""

from math import pi, sin, cos, exp
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QImage, QPainter, QColor, QLinearGradient, QPainterPath

EFFECTS = [
    "Still",
    "Breathe",
    "Fade",
    "Heartbeat",
    "Bounce",
    "Float",
    "Rock",
    "Spin",
    "Pendulum",
    "Zoom in",
    "Elastic pop",
    "Flip horizontal",
    "Flip vertical",
    "Orbit",
    "Slide left",
    "Slide up",
    "Marquee",
    "Credits",
    "Wipe right",
    "Wipe down",
    "Iris",
    "Curtains",
    "Venetian blinds",
    "Wave",
    "Ripple",
    "Rainbow",
    "Color cycle",
    "Shimmer",
    "Glitch",
    "Echo",
    "Zoom out",
    "Zoom both",
]

# The settings file stores the original effect index for each text preset.
TEXT_MODES = {
    "Zoom": {"Zoom in":"In", "Zoom out":"Out", "Zoom both":"Both", "Breathe":"Pulse"},
    "Rotate": {"Spin":"Continuous", "Rock":"Rock", "Pendulum":"Pendulum"},
    "Flip": {"Flip horizontal":"Horizontal", "Flip vertical":"Vertical"},
    "Slide": {"Slide left":"Left", "Slide up":"Up"},
    "Scroll": {"Marquee":"Marquee", "Credits":"Credits"},
    "Wipe": {"Wipe right":"Right", "Wipe down":"Down", "Iris":"Iris",
             "Curtains":"Curtains", "Venetian blinds":"Venetian blinds"},
}
TEXT_FAMILY = {preset: title for title, modes in TEXT_MODES.items() for preset in modes}


def frame(src, kind, t, side=1024):
    out = QImage(side, side, QImage.Format_ARGB32)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHints(QPainter.SmoothPixmapTransform | QPainter.Antialiasing)
    p.scale(side / 1024, side / 1024)
    a = 2 * pi * t
    wave = sin(a)
    pulse = (1 - cos(a)) / 2
    reveal = min(1, t * 3, (1 - t) * 6)
    reveal = reveal * reveal * (3 - 2 * reveal)

    def draw(x=0, y=0, s=1, r=0, alpha=1, sy=None):
        p.save()
        p.setOpacity(alpha)
        p.translate(512 + x, 512 + y)
        p.rotate(r)
        p.scale(s, s if sy is None else sy)
        p.drawImage(-512, -512, src)
        p.restore()

    if kind == "Breathe":
        draw(s=0.83 + 0.17 * pulse)
    elif kind == "Fade":
        draw(alpha=pulse)
    elif kind == "Heartbeat":
        draw(
            s=0.8
            + 0.2 * exp(-(((t - 0.28) * 21) ** 2))
            + 0.14 * exp(-(((t - 0.46) * 24) ** 2))
        )
    elif kind == "Bounce":
        draw(y=100 - 205 * abs(sin(a)), s=0.79)
    elif kind == "Float":
        draw(y=75 * wave, s=0.84)
    elif kind == "Rock":
        draw(s=0.81, r=14 * wave)
    elif kind == "Spin":
        draw(s=0.70, r=360 * t)
    elif kind == "Pendulum":
        draw(x=118 * wave, y=58 * cos(2 * a), s=0.7, r=-12 * wave)
    elif kind == "Zoom in":
        draw(s=0.48 + 0.52 * t, alpha=reveal)
    elif kind == "Zoom out":
        draw(s=1 - 0.52 * t, alpha=reveal)
    elif kind == "Zoom both":
        draw(s=0.48 + 0.52 * pulse, alpha=reveal)
    elif kind == "Elastic pop":
        draw(s=(1 - exp(-8 * t) * cos(18 * t)) * 0.86, alpha=min(1, (1 - t) * 8))
    elif kind == "Flip horizontal":
        draw(s=abs(cos(a)), sy=1)
    elif kind == "Flip vertical":
        draw(s=1, sy=abs(cos(a)))
    elif kind == "Orbit":
        draw(x=115 * cos(a), y=115 * wave, s=0.76)
    elif kind == "Slide left":
        draw(x=1024 * (1 - reveal))
    elif kind == "Slide up":
        draw(y=1024 * (1 - reveal))
    elif kind == "Marquee":
        draw(x=1024 - 2048 * t)
    elif kind == "Credits":
        draw(y=1024 - 2048 * t)
    elif kind in ["Wipe right", "Wipe down", "Curtains", "Iris", "Venetian blinds"]:
        path = QPainterPath()
        if kind == "Iris":
            path.addEllipse(
                512 - 725 * reveal, 512 - 725 * reveal, 1450 * reveal, 1450 * reveal
            )
        elif kind == "Curtains":
            path.addRect(512 - 512 * reveal, 0, 1024 * reveal, 1024)
        elif kind == "Venetian blinds":
            for y in range(0, 1024, 64):
                path.addRect(0, y, 1024, 64 * reveal)
        elif kind == "Wipe down":
            path.addRect(0, 0, 1024, 1024 * reveal)
        else:
            path.addRect(0, 0, 1024 * reveal, 1024)
        p.setClipPath(path)
        draw()
    elif kind in ["Wave", "Ripple", "Glitch"]:
        for i in range(0, 1024, 8):
            n = 26 * sin(i / 95 + a)
            if kind == "Wave":
                p.drawImage(QRectF(i, n, 8, 1024), src, QRectF(i, 0, 8, 1024))
            else:
                if kind == "Glitch":
                    n = (
                        60 * sin(i * 3 + int(t * 36))
                        if (i // 32 + int(t * 36)) % 11 == 0
                        else 0
                    )
                p.drawImage(QRectF(n, i, 1024, 8), src, QRectF(0, i, 1024, 8))
    elif kind in ["Rainbow", "Color cycle", "Shimmer"]:
        draw()
        p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
        if kind == "Shimmer":
            x = 1500 * t - 240
            g = QLinearGradient(x, 0, x + 240, 0)
            g.setColorAt(0, Qt.transparent)
            g.setColorAt(0.5, QColor(255, 255, 255, 210))
            g.setColorAt(1, Qt.transparent)
            p.setCompositionMode(QPainter.CompositionMode_SourceIn)
            layer = src.convertToFormat(QImage.Format_ARGB32)
            layer.setAlphaChannel(src.convertToFormat(QImage.Format_Grayscale8))
            b = QPainter(layer)
            b.setCompositionMode(QPainter.CompositionMode_SourceIn)
            b.fillRect(layer.rect(), g)
            b.end()
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            p.drawImage(0, 0, layer)
        else:
            p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
            g = QLinearGradient(0, 0, 1024, 0)
            for i in range(13):
                g.setColorAt(
                    i / 12,
                    QColor.fromHsvF(
                        (t + (i / 12 if kind == "Rainbow" else 0)) % 1, 0.82, 1
                    ),
                )
            p.fillRect(0, 0, 1024, 1024, g)
    elif kind == "Echo":
        for n in range(4, -1, -1):
            draw(x=82 * sin(a - n * 0.32), s=0.82, alpha=1 if n == 0 else 0.42 / n)
    else:
        draw()
    p.end()
    return out
