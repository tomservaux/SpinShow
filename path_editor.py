"""Waypoint overlay and controls for the animation editor."""

from PySide6.QtCore import QPointF, QRectF, Qt, QSignalBlocker
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import (
    QWidget,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QSpinBox,
    QLabel,
)
from clip_transform import transform
from composition import group_pose
from icons import Action
from motion import MOTION_PATH, MAX_POINTS, path_points
from numeric import Seconds


def clamp(v):
    return min(672, max(-672, round(v)))


class PathCanvas(QWidget):
    def __init__(self, editor, screen):
        super().__init__(screen)
        self.editor = editor
        self.setGeometry(screen.rect())
        self.setCursor(Qt.CrossCursor)
        self.drag = None
        self.hide()

    def mapping(self):
        dialog = self.editor.dialog
        # The preview crops eight pixels from each edge of its 320 px frame.
        factor = 320 / 304 * 320 / 672
        screen = (
            QTransform()
            .translate(self.width() / 2, self.height() / 2)
            .scale(factor, factor)
        )
        if dialog.clip_inputs is not None:
            pose = group_pose(dialog.clip_inputs)
            origin = QTransform().translate(*dialog.group_center)
            if pose:
                matrix = transform(pose)
                matrix.scale(pose[0], pose[0])
                return origin * matrix * screen
            return origin * screen
        else:
            screen.translate(*dialog.base[1:3])
        return screen

    def knots(self):
        m = self.mapping()
        for x, y, a, b in self.editor.points:
            yield tuple(m.map(QPointF(x + a * k, y + b * k)) for k in (0, 1, -1))

    def handles(self, knots):
        i = self.editor.index
        if self.editor.curve.currentIndex():
            if i:
                yield -1, knots[i][2]
            if i + 1 < len(knots):
                yield 1, knots[i][1]

    def paintEvent(self, event):
        knots = list(self.knots())
        if not knots:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        line = QPainterPath(knots[0][0])
        for prev, current in zip(knots, knots[1:]):
            if self.editor.curve.currentIndex():
                line.cubicTo(prev[1], current[2], current[0])
            else:
                line.lineTo(current[0])
        dark = QColor("#0b121d")
        mint = QColor("#82f3de")
        gold = QColor("#ffb669")
        for color, width in ((dark, 4), (mint, 2)):
            p.setPen(QPen(color, width))
            p.drawPath(line)
        index = self.editor.index
        for _, pt in self.handles(knots):
            p.setPen(QPen(gold, 1.6, Qt.DashLine))
            p.drawLine(knots[index][0], pt)
            p.setPen(QPen(dark, 1))
            p.setBrush(gold)
            p.drawRect(QRectF(pt.x() - 4, pt.y() - 4, 8, 8))
        f = p.font()
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        for i, (pt, _, _) in enumerate(knots):
            p.setPen(QPen(dark, 1.5))
            p.setBrush(gold if i == index else mint)
            p.drawEllipse(pt, 10, 10)
            p.drawText(
                QRectF(pt.x() - 10, pt.y() - 10, 20, 20), Qt.AlignCenter, str(i + 1)
            )
        p.end()

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        pt = event.position()
        knots = list(self.knots())
        for direction, handle in self.handles(knots):
            if (pt - handle).manhattanLength() < 11:
                self.drag = direction
                return
        for i, (center, _, _) in enumerate(knots):
            if (pt - center).manhattanLength() <= 14:
                self.editor.select(i)
                self.drag = 0
                return
        if len(knots) < MAX_POINTS:
            pos = self.mapping().inverted()[0].map(pt)
            self.editor.append(clamp(pos.x()), clamp(pos.y()))
            self.drag = 0

    def mouseMoveEvent(self, event):
        if self.drag is None:
            return
        target = self.mapping().inverted()[0].map(event.position())
        point = self.editor.points[self.editor.index]
        if self.drag:
            point[2:] = [
                clamp((target.x() - point[0]) * self.drag),
                clamp((target.y() - point[1]) * self.drag),
            ]
        else:
            point[:2] = [clamp(target.x()), clamp(target.y())]
        self.editor.select(self.editor.index)
        self.editor.dialog.changed()

    def mouseReleaseEvent(self, event):
        self.drag = None


class PathEditor(QWidget):
    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.index = 0
        self.points = []
        self.canvas = PathCanvas(self, dialog.screen)
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        self.curve = QComboBox()
        self.curve.addItems(["Direct", "Bézier"])
        self.repeat = QComboBox()
        self.repeat.addItems(["Once", "Repeat", "Back and forth"])
        self.duration = Seconds()
        self.duration.setRange(0.05, 3600)
        self.duration.setSingleStep(0.25)
        self.duration.setSuffix(" s")
        self.duration.setToolTip("Travel time from the first point to the last")
        form.addRow("Path", self.curve)
        form.addRow("Travel time", self.duration)
        form.addRow("Playback", self.repeat)
        self.curve.currentIndexChanged.connect(self.canvas.update)
        self.curve.currentIndexChanged.connect(dialog.changed)
        self.repeat.currentIndexChanged.connect(dialog.changed)
        self.duration.valueChanged.connect(dialog.changed)
        bar = QHBoxLayout()
        form.addRow(bar)
        self.number = QComboBox()
        self.number.currentIndexChanged.connect(self.select)
        bar.addWidget(self.number, 1)

        def tool(name, tip, callback):
            button = Action(name)
            button.setFixedSize(26, 26)
            button.setAutoDefault(False)
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.clicked.connect(lambda: callback())
            bar.addWidget(button)
            return button

        self.plus = tool("Add layer", "Insert a waypoint after this point", self.insert)
        self.minus = tool("Remove layer", "Delete this waypoint", self.remove)
        self.up = tool("Move animation up", "Move earlier", lambda: self.move(-1))
        self.down = tool("Move animation down", "Move later", lambda: self.move(1))
        self.smooth = tool("Reset animation", "Smooth all curve handles", self.auto)
        coords = QHBoxLayout()
        form.addRow(coords)
        self.fields = []
        for name in ("X", "Y"):
            box = QSpinBox()
            box.setRange(-672, 672)
            box.setSuffix(" px")
            box.setKeyboardTracking(False)
            box.setToolTip(
                "Offset from the original center • Positive is right or down"
            )
            box.valueChanged.connect(self.adjust_point)
            coords.addWidget(QLabel(name))
            coords.addWidget(box, 1)
            self.fields.append(box)
        self.curve.currentIndexChanged.connect(
            lambda i: self.smooth.setEnabled(bool(i))
        )

    def load(self, effect):
        self.canvas.drag = None
        self.points = [list(point) for point in path_points(effect)]
        self.duration.setValue(effect[1])
        self.curve.setCurrentIndex(effect[2])
        self.repeat.setCurrentIndex(effect[3])
        self.smooth.setEnabled(bool(effect[2]))
        self.select(0)

    def values(self):
        return (
            MOTION_PATH,
            self.duration.value(),
            self.curve.currentIndex(),
            self.repeat.currentIndex(),
            len(self.points),
            self.dialog.key_start.value(),
            *(v for point in self.points for v in point),
        )

    def select(self, i):
        if not 0 <= i < len(self.points):
            return
        self.index = i
        n = len(self.points)
        with QSignalBlocker(self.number):
            if self.number.count() != n:
                self.number.clear()
                self.number.addItems([f"Point {j + 1}" for j in range(n)])
            self.number.setCurrentIndex(i)
        for field, value in zip(self.fields, self.points[i]):
            with QSignalBlocker(field):
                field.setValue(value)
        self.plus.setEnabled(n < MAX_POINTS)
        self.minus.setEnabled(n > 2)
        self.up.setEnabled(i > 0)
        self.down.setEnabled(i < n - 1)
        self.canvas.update()

    def adjust_point(self):
        self.points[self.index][:2] = [field.value() for field in self.fields]
        self.canvas.update()
        self.dialog.changed()

    def tangent(self, i):
        prev = self.points[max(0, i - 1)]
        after = self.points[min(len(self.points) - 1, i + 1)]
        divisor = 3 if i in (0, len(self.points) - 1) else 6
        self.points[i][2:] = [clamp((after[j] - prev[j]) / divisor) for j in (0, 1)]

    def auto(self):
        for i in range(len(self.points)):
            self.tangent(i)
        self.canvas.update()
        self.dialog.changed()

    def append(self, x, y):
        self.points.append([x, y, 0, 0])
        self.tangent(len(self.points) - 1)
        self.select(len(self.points) - 1)
        self.dialog.changed()

    def insert(self):
        i = self.index
        a = self.points[i]
        if i == len(self.points) - 1:
            self.append(a[0] + (60 if a[0] < 200 else -60), a[1])
            return
        b = self.points[i + 1]
        self.points.insert(
            i + 1, [round((a[0] + b[0]) / 2), round((a[1] + b[1]) / 2), 0, 0]
        )
        self.tangent(i + 1)
        self.select(i + 1)
        self.dialog.changed()

    def move(self, step):
        i = self.index
        self.points.insert(i + step, self.points.pop(i))
        self.select(i + step)
        self.dialog.changed()

    def remove(self):
        self.points.pop(self.index)
        self.select(min(self.index, len(self.points) - 1))
        self.dialog.changed()
