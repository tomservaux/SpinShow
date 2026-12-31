"""Non-destructive local cutouts for still image layers."""

from functools import lru_cache
from dataclasses import dataclass
from PySide6.QtCore import Qt, Signal, QRect
from PIL import Image, ImageOps, ImageChops
from PySide6.QtGui import QPixmap, QColor, QPainter, QImage
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QComboBox,
    QSlider,
)
from icons import Action


@lru_cache(maxsize=1)
def session():
    from rembg import new_session

    return new_session("u2netp", providers=["CPUExecutionProvider"])


def distances(image, key):
    rgb = image.convert("RGB")
    channels = ImageChops.difference(rgb, Image.new("RGB", rgb.size, key)).split()
    return ImageChops.lighter(channels[0], ImageChops.lighter(channels[1], channels[2]))


def keyed(original, distance, tolerance):
    # Zero is exact. The default 12 retains the prior 42-level soft edge.
    ramp = max(1, min(43, round(tolerance * 3.6)))
    alpha = distance.point(
        [min(255, max(0, (d - tolerance) * round(255 / ramp))) for d in range(256)]
    )
    result = original.copy()
    result.putalpha(ImageChops.multiply(original.getchannel("A"), alpha))
    return result


@dataclass
class Cutouts:
    original: Image.Image
    subject: Image.Image
    key: tuple
    solid: bool

    def __getitem__(self, method):
        if method == "Subject":
            return self.subject
        return keyed(self.original, distances(self.original, self.key), 12)


def cutouts(path):
    import numpy as np

    with Image.open(path) as img:
        original = ImageOps.exif_transpose(img).convert("RGBA")
    rgb = original.convert("RGB")
    mask = session().predict(rgb)[0]
    result = original.copy()
    result.putalpha(ImageChops.multiply(original.getchannel("A"), mask))
    # Sample the visible border to identify the color, then key every pixel,
    # including enclosed holes in letters and disconnected background patches.
    bounds = original.getchannel("A").getbbox()
    if not bounds:
        return Cutouts(original, result, (0, 0, 0), False)
    pixels = np.asarray(original.crop(bounds))
    border = np.concatenate((pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]))
    border = border[border[:, 3] > 0, :3]
    key = np.median(border, axis=0).astype(np.int16)
    solid = np.mean(np.max(abs(border - key), axis=1) < 28) > 0.7
    if not solid:
        colors, counts = np.unique(border, axis=0, return_counts=True)
        key = colors[counts.argmax()].astype(np.int16)
    return Cutouts(original, result, tuple(int(v) for v in key), bool(solid))


class SampleView(QLabel):
    picked = Signal(int, int)

    def __init__(self, source):
        super().__init__()
        self.source = source
        self.setFixedSize(358, 320)
        self.setStyleSheet("padding:0; border:0")
        self.setCursor(Qt.CrossCursor)
        self.setToolTip("Click anywhere on the image to pick its original color")
        from backdrop import checker

        self.grid = QPixmap.fromImage(checker(self.width(), self.height(), 12))
        scale = min(self.width() / source.width, self.height() / source.height)
        self.target = QRect(
            0,
            0,
            max(1, round(source.width * scale)),
            max(1, round(source.height * scale)),
        )
        self.target.moveCenter(self.rect().center())

    def show_image(self, image):
        preview = self.grid.copy()
        p = QPainter(preview)
        p.drawImage(
            self.target,
            QImage(
                image.tobytes(), image.width, image.height, QImage.Format_RGBA8888
            ).copy(),
        )
        p.end()
        self.setPixmap(preview)

    def mousePressEvent(self, event):
        point = event.position().toPoint()
        if event.button() != Qt.LeftButton or not self.target.contains(point):
            return
        x = int(
            (point.x() - self.target.x() + 0.5)
            * self.source.width
            / self.target.width()
        )
        y = int(
            (point.y() - self.target.y() + 0.5)
            * self.source.height
            / self.target.height()
        )
        self.picked.emit(x, y)


class CutoutPreview(QDialog):
    def __init__(self, parent, options):
        super().__init__(parent)
        self.setWindowTitle("Remove image background")
        self.options = options
        self.key = options.key
        layout = QVBoxLayout(self)
        panels = QHBoxLayout()
        layout.addLayout(panels)
        self.source = SampleView(options.original)
        self.view = SampleView(options.original)
        for title, view in (
            ("Original  ·  Click a color to remove", self.source),
            ("Live preview", self.view),
        ):
            column = QVBoxLayout()
            column.addWidget(QLabel(title))
            column.addWidget(view)
            panels.addLayout(column)
            view.picked.connect(self.pick)
        size = self.source.target.size().toTuple()
        self.small = options.original.resize(size, Image.Resampling.LANCZOS)
        self.subject = options.subject.resize(size, Image.Resampling.LANCZOS)
        self.source.show_image(self.small)
        self.distance = distances(self.small, self.key)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.method = QComboBox()
        self.method.addItems(["Solid background", "Subject"])
        self.method.setCurrentIndex(0 if options.solid else 1)
        self.method.setToolTip(
            "Click a color to remove it everywhere, or choose Subject for automatic isolation."
        )
        bar.addWidget(self.method)
        self.swatch = QLabel()
        self.swatch.setFixedSize(22, 22)
        bar.addWidget(self.swatch)
        self.hex = QLabel()
        self.hex.setMinimumWidth(70)
        bar.addWidget(self.hex)
        bar.addWidget(QLabel("Tolerance"))
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setAccessibleName("Color tolerance")
        self.slider.setRange(0, 255)
        self.slider.setValue(12)
        self.slider.setToolTip(
            "0 removes only exact matches. Increase to include more shades."
        )
        self.slider.setStyleSheet("""
          QSlider::groove:horizontal {height:5px;background:#3b4b5c;border-radius:2px;}
          QSlider::sub-page:horizontal {background:#78d8c3;border-radius:2px;}
          QSlider::handle:horizontal {background:#a6f1df;width:14px;margin:-5px 0;border-radius:7px;}
          QSlider::handle:horizontal:disabled {background:#657486;}
        """)
        bar.addWidget(self.slider, 1)
        self.value = QLabel()
        self.value.setFixedWidth(34)
        bar.addWidget(self.value)
        cancel = Action("Cancel")
        cancel.clicked.connect(self.reject)
        bar.addWidget(cancel)
        apply = Action("Apply settings")
        apply.setToolTip("Use transparent PNG • Keep the original file")
        apply.setAccessibleName("Apply cutout")
        apply.setObjectName("primary")
        apply.clicked.connect(self.accept)
        bar.addWidget(apply)
        self.method.currentIndexChanged.connect(self.refresh)
        self.slider.valueChanged.connect(self.refresh)
        self.refresh()

    def pick(self, x, y):
        pixel = self.options.original.getpixel((x, y))
        if not pixel[3]:
            return
        self.key = pixel[:3]
        self.distance = distances(self.small, self.key)
        self.method.setCurrentIndex(0)
        self.refresh()

    def result_image(self):
        if self.method.currentIndex() == 1:
            return self.options.subject
        original = self.options.original
        return keyed(original, distances(original, self.key), self.slider.value())

    def refresh(self):
        manual = self.method.currentIndex() == 0
        self.slider.setEnabled(manual)
        color = QColor(*self.key).name().upper()
        self.swatch.setStyleSheet(
            f"background:{color};border:1px solid #7b8a9e;border-radius:4px"
        )
        self.hex.setText(color)
        self.value.setText(str(self.slider.value()) if manual else "—")
        self.view.show_image(
            keyed(self.small, self.distance, self.slider.value())
            if manual
            else self.subject
        )
