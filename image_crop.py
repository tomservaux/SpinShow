"""Crop a still layer in oriented source pixels, before transforms and effects."""

from PIL import Image, ImageOps
from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QWidget,
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QGridLayout,
    QLayout,
)
from backdrop import checker
from icons import Action
from numeric import WholeNumber


class CropCanvas(QWidget):
    changed = Signal()

    def __init__(self, source):
        super().__init__()
        self.setMinimumSize(120, 105)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Crop selection")
        self.w, self.h = source.size
        self.full = (0, 0, self.w, self.h)
        self.box = self.full
        self.drag = None
        small = (
            ImageOps.contain(source, (1800, 1800), Image.Resampling.LANCZOS)
            if max(source.size) > 1800
            else source
        )
        self.image = QImage(
            small.tobytes(), small.width, small.height, QImage.Format_RGBA8888
        ).copy()

    def frame(self):
        scale = min((self.width() - 28) / self.w, (self.height() - 28) / self.h)
        x = (self.width() - self.w * scale) / 2
        y = (self.height() - self.h * scale) / 2
        return QRectF(x, y, self.w * scale, self.h * scale), scale

    def selection(self):
        frame, scale = self.frame()
        l, t, r, b = self.box
        return QRectF(
            frame.x() + l * scale,
            frame.y() + t * scale,
            (r - l) * scale,
            (b - t) * scale,
        )

    def handles(self):
        rect = self.selection()
        for side in ("lt", "rt", "rb", "lb", "l", "r", "t", "b"):
            x = (
                rect.left()
                if "l" in side
                else rect.right()
                if "r" in side
                else rect.center().x()
            )
            y = (
                rect.top()
                if "t" in side
                else rect.bottom()
                if "b" in side
                else rect.center().y()
            )
            yield side, QPointF(x, y)

    def hit(self, point):
        side, center = min(
            self.handles(), key=lambda pair: (pair[1] - point).manhattanLength()
        )
        if (center - point).manhattanLength() <= 12:
            return side
        rect = self.selection()
        if rect.adjusted(-6, -6, 6, 6).contains(point):
            for code, dist in zip(
                "lrtb",
                (
                    point.x() - rect.left(),
                    rect.right() - point.x(),
                    point.y() - rect.top(),
                    rect.bottom() - point.y(),
                ),
            ):
                if abs(dist) <= 6:
                    return code
        if self.box != self.full and rect.contains(point):
            return "move"
        return "draw"

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0b1017"))
        frame, _ = self.frame()
        p.drawImage(
            frame,
            checker(max(1, round(frame.width())), max(1, round(frame.height())), 12),
        )
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(frame, self.image)
        rect = self.selection()
        p.save()
        p.setClipRect(frame)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(5, 9, 16, 178))

        shade = QPainterPath()
        shade.addRect(frame)
        shade.addRect(rect)
        p.drawPath(shade)
        p.restore()
        p.setPen(QPen(QColor(255, 255, 255, 135), 1))
        for i in (1, 2):
            x = rect.x() + rect.width() * i / 3
            y = rect.y() + rect.height() * i / 3
            p.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        p.setPen(QPen(QColor("#67e6cf"), 2))
        p.drawRect(rect)
        p.setPen(QPen(QColor("#103832"), 1))
        p.setBrush(QColor("#a5fff0"))
        for _, point in self.handles():
            p.drawRoundedRect(QRectF(point.x() - 4, point.y() - 4, 9, 9), 2, 2)
        p.end()

    def set_box(self, box):
        if self.box != box:
            self.box = box
            self.changed.emit()
            self.update()

    def pixel(self, point):
        frame, scale = self.frame()
        return round((point.x() - frame.x()) / scale), round(
            (point.y() - frame.y()) / scale
        )

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        point = event.position()
        mode = self.hit(point)
        if mode != "draw" or self.frame()[0].contains(point):
            self.drag = mode, self.pixel(point), self.box

    def move_box(self, box, dx, dy):
        l, t, r, b = box
        dx, dy = max(-l, min(self.w - r, dx)), max(-t, min(self.h - b, dy))
        self.set_box((l + dx, t + dy, r + dx, b + dy))

    def mouseMoveEvent(self, event):
        if not self.drag:
            mode = self.hit(event.position())
            self.setCursor(
                {
                    "move": Qt.SizeAllCursor,
                    "draw": Qt.CrossCursor,
                    "lt": Qt.SizeFDiagCursor,
                    "rb": Qt.SizeFDiagCursor,
                    "rt": Qt.SizeBDiagCursor,
                    "lb": Qt.SizeBDiagCursor,
                    "l": Qt.SizeHorCursor,
                    "r": Qt.SizeHorCursor,
                    "t": Qt.SizeVerCursor,
                    "b": Qt.SizeVerCursor,
                }[mode]
            )
            return
        mode, (x0, y0), box = self.drag
        x, y = self.pixel(event.position())
        dx, dy = x - x0, y - y0
        l, t, r, b = box
        if mode != "move" and event.modifiers() & Qt.ShiftModifier:
            self.constrain(mode, box, x0, y0, dx, dy)
        elif mode == "move":
            self.move_box(box, dx, dy)
        elif mode == "draw":
            if dx and dy:
                l, r = sorted((x0, max(0, min(self.w, x))))
                t, b = sorted((y0, max(0, min(self.h, y))))
                if l < r and t < b:
                    self.set_box((l, t, r, b))
        else:
            if "l" in mode:
                l = max(0, min(r - 1, l + dx))
            if "r" in mode:
                r = min(self.w, max(l + 1, r + dx))
            if "t" in mode:
                t = max(0, min(b - 1, t + dy))
            if "b" in mode:
                b = min(self.h, max(t + 1, b + dy))
            self.set_box((l, t, r, b))

    def constrain(self, mode, box, x0, y0, dx, dy):
        # Anchor the opposite corner, or the opposite edge's midpoint.
        l, t, r, b = box
        width, height = r - l, b - t
        if mode == "draw":
            width, height = self.w, self.h
            sx, sy = (-1 if dx < 0 else 1), (-1 if dy < 0 else 1)
            ax, ay = x0, y0
            scale = max(abs(dx) / width, abs(dy) / height)
            if not scale:
                return
        else:
            sx = int("r" in mode) - int("l" in mode)
            sy = int("b" in mode) - int("t" in mode)
            ax = l if sx > 0 else r if sx < 0 else (l + r) / 2
            ay = t if sy > 0 else b if sy < 0 else (t + b) / 2
            scale = 1 + (sx * dx * width + sy * dy * height) / (
                (sx * width) ** 2 + (sy * height) ** 2
            )

        def available(anchor, direction, size):
            if direction:
                return size - anchor if direction > 0 else anchor
            return 2 * min(anchor, size - anchor)

        scale = min(
            max(1 / min(width, height), scale),
            available(ax, sx, self.w) / width,
            available(ay, sy, self.h) / height,
        )
        if scale <= 0:
            return
        cw, ch = max(1, round(width * scale)), max(1, round(height * scale))
        left = max(0, min(self.w - cw, round(ax - (1 - sx) * cw / 2)))
        top = max(0, min(self.h - ch, round(ay - (1 - sy) * ch / 2)))
        self.set_box((left, top, left + cw, top + ch))

    def mouseReleaseEvent(self, event):
        if self.drag and event.button() == Qt.LeftButton:
            self.mouseMoveEvent(event)
            self.drag = None

    def keyPressEvent(self, event):
        step = 10 if event.modifiers() & Qt.ShiftModifier else 1
        moves = {
            Qt.Key_Left: (-step, 0),
            Qt.Key_Right: (step, 0),
            Qt.Key_Up: (0, -step),
            Qt.Key_Down: (0, step),
        }
        if event.key() in moves:
            self.move_box(self.box, *moves[event.key()])
        else:
            super().keyPressEvent(event)


class CropDialog(QDialog):
    def __init__(self, parent, path):
        with Image.open(path) as image:
            if getattr(image, "is_animated", False):
                raise ValueError("Choose a still image to crop.")
            self.source = ImageOps.exif_transpose(image).convert("RGBA")
        super().__init__(parent)
        self.setWindowFlags(Qt.Widget)
        self.setObjectName("cropEditor")
        self.setStyleSheet("QDialog#cropEditor {background:#11171f;}")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setAttribute(Qt.WA_NoMousePropagation)
        self.setContextMenuPolicy(Qt.PreventContextMenu)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(3)
        layout.addWidget(QLabel("Crop  •  Shift locks aspect ratio"))
        self.canvas = CropCanvas(self.source)
        layout.addWidget(self.canvas, 1)
        fields = QGridLayout()
        layout.addLayout(fields)
        fields.setHorizontalSpacing(4)
        self.fields = []
        for i, label in enumerate(("X", "Y", "Width", "Height")):
            field = WholeNumber()
            field.setAccessibleName("Crop " + label)
            field.setToolTip(label + " in source pixels")
            field.valueChanged.connect(self.edit_box)
            self.fields.append(field)
            field.setMinimumWidth(45)
            fields.addWidget(QLabel(label), i // 2, 2 * (i % 2))
            fields.addWidget(field, i // 2, 2 * (i % 2) + 1)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        bar.addWidget(QLabel("Source pixels"))
        bar.addStretch()
        for label, tip, fn in [
            (
                "Reset transform",
                "Reset to full image",
                lambda: self.canvas.set_box(self.canvas.full),
            ),
            ("Cancel", "Cancel crop", self.reject),
            (
                "Apply settings",
                "Apply crop to a new PNG and keep the original",
                self.accept,
            ),
        ]:
            button = Action(label)
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.clicked.connect(fn)
            bar.addWidget(button)
        self.apply = button
        self.apply.setObjectName("primary")
        self.apply.setDefault(True)
        self.canvas.changed.connect(self.refresh)
        self.refresh()
        self.canvas.setFocus()

    def mount(self):
        view = self.parentWidget()
        layout = view.layout()
        if layout is None:
            layout = QVBoxLayout(view)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSizeConstraint(QLayout.SetNoConstraint)
        layout.addWidget(self)
        self.show()
        self.raise_()
        self.canvas.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.reject()
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.apply.click()
        else:
            super().keyPressEvent(event)

    def refresh(self):
        c = self.canvas
        l, t, r, b = c.box
        for field, val, lo, hi in zip(
            self.fields,
            (l, t, r - l, b - t),
            (0, 0, 1, 1),
            (c.w - 1, c.h - 1, c.w - l, c.h - t),
        ):
            field.blockSignals(True)
            field.setRange(lo, hi)
            field.setValue(val)
            field.blockSignals(False)
        self.apply.setEnabled(c.box != c.full)

    def edit_box(self):
        x, y, w, h = [field.value() for field in self.fields]
        self.canvas.set_box(
            (x, y, min(self.canvas.w, x + w), min(self.canvas.h, y + h))
        )

    def result_image(self):
        return self.source.crop(self.canvas.box)
