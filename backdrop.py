"""Preview-only transparency pattern shared by Qt and FFmpeg."""

from functools import lru_cache
from PySide6.QtGui import QColor, QImage, QPainter

DARK, LIGHT = 36, 46


@lru_cache(maxsize=4)
def checker(width, height, cell=16):
    image = QImage(width, height, QImage.Format_RGB32)
    image.fill(QColor(DARK, DARK, DARK))
    p = QPainter(image)
    light = QColor(LIGHT, LIGHT, LIGHT)
    for y in range(0, height, cell):
        for x in range(cell * (1 - (y // cell) % 2), width, 2 * cell):
            p.fillRect(x, y, cell, cell, light)
    p.end()
    return image


def fill_filter(color, size):
    if color != "clear":
        return f"drawbox=color={color}:t=fill:replace=1"
    # Evaluate once per square and enlarge with nearest-neighbor sampling.
    n = min(42, size // 4)
    return (
        f"crop={n}:{n}:0:0,format=gray,geq=lum='{DARK}+{LIGHT - DARK}*mod(X+Y,2)',"
        f"scale={size}:{size}:flags=neighbor,setsar=1,format=rgba"
    )
