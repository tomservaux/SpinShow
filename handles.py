"""Direct manipulation of the selected image or video on the circular canvas."""

import math, subprocess
from time import monotonic
from pathlib import Path
from imageio_ffmpeg import get_ffmpeg_exe
from PySide6.QtCore import QRegularExpression, Qt, QPointF, QRectF, QSize
from PySide6.QtGui import (
    QRegularExpressionValidator,
    QColor,
    QImage,
    QImageReader,
    QPainter,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import QLineEdit, QLabel, QToolTip
from alignment import Axis, bounds, image_box, HOLD_SECONDS
from clip_transform import DEFAULT, geometry, transform
from layers import rows


def read_image(path, offset=0, values=(), side=450, duration=1):
    from motion import motions
    from layer_filters import filters

    visual = filters(motions(values), 672, duration)
    target = side if visual else 1600
    if visual or Path(path).suffix.lower() not in (
        ".jpg",
        ".jpeg",
        ".png",
        ".bmp",
        ".webp",
    ):
        from timeline import length

        seek = ["-ss", str(offset % max(0.05, length(path)))] if offset else []
        data = subprocess.check_output(
            [
                get_ffmpeg_exe(),
                "-nostdin",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                *seek,
                "-i",
                path,
                "-frames:v",
                "1",
                "-vf",
                f"scale={target}:{target}:force_original_aspect_ratio=decrease{visual}",
                "-c:v",
                "png",
                "-f",
                "image2pipe",
                "pipe:1",
            ],
            timeout=20,
        )
        image = QImage.fromData(data)
        if image.isNull():
            raise ValueError("No video frame available")
        return image
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    size = reader.size()
    if max(size.width(), size.height()) > 1800:
        reader.setScaledSize(size.scaled(QSize(1800, 1800), Qt.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        raise ValueError(reader.errorString())
    return image


def limit(x, bound):
    return max(-bound, min(bound, x))


def angle(v):
    return math.degrees(math.atan2(v.y(), v.x()))


class AngleEntry(QLineEdit):
    def __init__(self, view):
        super().__init__(view)
        self.setAccessibleName("Rotation in degrees")
        self.setToolTip("Signed degrees • Enter to apply • Esc to cancel")
        self.setAlignment(Qt.AlignCenter)
        self.setFixedSize(102, 26)
        self.setStyleSheet(
            "QLineEdit {color:#ffc477;background:#101923;border:1px solid #ffc477;border-radius:6px;padding:1px;}"
        )
        self.setValidator(
            QRegularExpressionValidator(
                QRegularExpression(
                    r"[+-]?(?:[0-9]{1,6}(?:[.][0-9]{0,4})?|[.][0-9]{1,4})"
                ),
                self,
            )
        )
        self.hide()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.hide()
            self.parentWidget().setFocus()
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if self.hasAcceptableInput():
                self.parentWidget().apply_angle(float(self.text()))
        else:
            super().keyPressEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.hide()


def angle_text(value):
    return f"{value:+.4f}".rstrip("0").rstrip(".") + "°" if value else "0°"


class ImageView(QLabel):
    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        self.angle_entry = AngleEntry(self)
        self.setMouseTracking(True)
        self.clear_handles()

    def clear_handles(self):
        self.angle_entry.hide()
        self.angle_rect = QRectF()
        self.axes = ()
        self.images = []
        self.layer_index = -1
        self.polygons = []
        self.source = self.drag = None
        self.points = []
        self.controls = []
        self.unsetCursor()
        self.setToolTip("Right-click a Preview clip to edit")

    def edit(self, image, item):
        self.images = image
        self.item = item
        self.poses = [geometry(tail[1:]) for _, tail, _ in rows(item)]
        self.select_layer(self.studio.layers.index)

    def select_layer(self, index):
        self.drag = None
        self.axes = ()
        self.angle_entry.hide()
        self.layer_index = index
        self.source = self.images[max(0, index)]
        self.values = self.poses[max(0, index)]
        self.setToolTip(
            "Drag a handle to edit • Double-click it to reset • Right-click a clip to edit"
        )
        self.draw()

    def base_size(self):
        return 450 if self.studio.mode.currentIndex() == 0 else 638

    def draw(self):
        from backdrop import checker

        color = self.studio.color()
        if color == "clear":
            canvas = checker(672, 672).copy()
        else:
            canvas = QImage(672, 672, QImage.Format_RGB32)
            canvas.fill(QColor(color))
        if self.layer_index >= 0:
            self.poses[self.layer_index] = self.values
        self.boxes = []
        p = QPainter(canvas)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.translate(336, 336)
        for image, pose in zip(self.images, self.poses):
            box = image_box(image.width(), image.height(), self.base_size(), pose[0])
            self.boxes.append(box)
            p.save()
            p.setTransform(transform(pose), True)
            p.drawImage(box, image)
            p.restore()
        self.box = self.boxes[max(0, self.layer_index)]
        p.end()
        self.studio.show_image(canvas)

    def preview_side(self):
        """Fit the transformed handles into the panel, leaving output pixels alone."""
        normal = min(self.width(), self.height()) - 12
        if self.source is None:
            return normal
        rect = transform(self.values).mapRect(self.box)
        if self.layer_index < 0:
            for pose, box in zip(self.poses, self.boxes):
                rect = rect.united(transform(pose).mapRect(box))
        # Corners bound the center and edge handles as well. Rotation knobs
        # can flip inward. Reserve room for the edge knobs and their outlines.
        extent_x = max(abs(rect.left()), abs(rect.right()), 1)
        extent_y = max(abs(rect.top()), abs(rect.bottom()), 1)
        fit = min((self.width() - 24) / extent_x, (self.height() - 24) / extent_y) * 319
        return max(math.ceil(normal * 0.60), min(normal, math.floor(fit)))

    def overlay(self, p, side):
        if self.source is None:
            return
        self.factor = side / 638
        self.display_radius = side / 2 - 1
        self.controls = []
        self.points = []
        margin = QPointF((self.width() - side) / 2, (self.height() - side) / 2)
        mid = QPointF(side / 2, side / 2)
        self.angle_rect = QRectF()
        self.polygons = []
        for pose, box in zip(self.poses, self.boxes):
            t = transform(pose)
            poly = QPolygonF(
                [
                    mid + t.map(pt) * self.factor
                    for pt in (
                        box.topLeft(),
                        box.topRight(),
                        box.bottomRight(),
                        box.bottomLeft(),
                    )
                ]
            )
            self.polygons.append(poly.translated(margin))
            if self.layer_index < 0:
                p.setPen(QPen(QColor("#83decd"), 1.5, Qt.DashLine))
                p.drawPolygon(poly)
        if self.layer_index < 0:
            return
        m = transform(self.values)

        def screen(point):
            return mid + m.map(point) * self.factor

        center = screen(QPointF())
        if self.axes:
            p.save()
            p.translate(mid)
            p.scale(self.factor, self.factor)
            for i, axis in enumerate(self.axes):
                guide = axis.active
                if not guide:
                    continue
                if guide.row >= 0:
                    p.setPen(QPen(QColor("#ffc477"), 1 / self.factor, Qt.DashLine))
                    p.setBrush(Qt.NoBrush)
                    p.drawRect(self.references[guide.row])
                p.setPen(
                    QPen(
                        QColor("#ffc477" if guide.row >= 0 else "#75dfff"),
                        1.5 / self.factor,
                    )
                )
                pt = QPointF(guide.line, 0) if i == 0 else QPointF(0, guide.line)
                delta = QPointF(0, 319) if i == 0 else QPointF(319, 0)
                p.drawLine(pt - delta, pt + delta)
            p.restore()

        def bound(point):
            # At minimum zoom, project handles toward the clip center.
            # Clamping x and y separately piles handles into panel corners.
            delta = point - center
            fraction = 1.0
            for offset, direction, span in (
                (center.x() - mid.x(), delta.x(), self.width()),
                (center.y() - mid.y(), delta.y(), self.height()),
            ):
                if direction:
                    edge = math.copysign(span / 2 - 10, direction)
                    fraction = min(fraction, (edge - offset) / direction)
            return point if fraction == 1 else center + delta * fraction

        corners = [
            screen(pt)
            for pt in (
                self.box.topLeft(),
                self.box.topRight(),
                self.box.bottomRight(),
                self.box.bottomLeft(),
            )
        ]
        p.setPen(QPen(QColor("#83decd"), 1, Qt.DashLine))
        p.drawPolygon(QPolygonF(corners))

        def knob(pos, kind, symbol, color):
            self.controls.append((pos + margin, kind))
            p.setPen(QPen(QColor(color), 1.4))
            p.setBrush(QColor("#10222e"))
            p.drawEllipse(pos, 8, 8)
            font = p.font()
            font.setPixelSize(13)
            font.setBold(True)
            p.setFont(font)
            p.drawText(
                QRectF(pos.x() - 9, pos.y() - 10, 18, 19), Qt.AlignCenter, symbol
            )

        for corner in corners:
            pt = bound(corner)
            p.setPen(QPen(QColor("#132127"), 1.4))
            p.setBrush(QColor("#92f5dc"))
            p.drawRoundedRect(QRectF(pt.x() - 5, pt.y() - 5, 10, 10), 2, 2)
            self.points.append(pt + margin)
            self.controls.append((pt + margin, "Scale"))
            radial = pt - center
            direction = radial / max(1, math.hypot(radial.x(), radial.y()))
            rot = pt + direction * 21
            if bound(rot) != rot:
                rot = pt - direction * 21
            knob(bound(rot), "Rotate", "↻", "#ffc477")
        knob(bound((corners[0] + corners[1]) / 2), "Horizontal skew", "↔", "#a3c8ff")
        knob(bound((corners[1] + corners[2]) / 2), "Vertical skew", "↕", "#a3c8ff")
        knob(bound(center), "Move", "✥", "#91efdc")

        self.rotation_overlay(p, mid, margin)

    def rotation_overlay(self, p, mid, margin):
        """Show the selected clip's rotation relative to its original orientation."""
        p.save()
        p.translate(mid)
        radius = self.display_radius - 3
        angle_deg = self.values[5]
        rotating = self.drag and self.drag[0] == "Rotate"
        if rotating:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(9, 17, 26, 175), 16))
            p.drawEllipse(QPointF(), radius - 6, radius - 6)
            for degree in range(0, 360, self.tick_step):
                major = degree % 45 == 0
                length = 12 if major else 8 if degree % 15 == 0 else 4
                p.setPen(
                    QPen(QColor("#e7f6ff" if major else "#a1bbc9"), 2 if major else 1.4)
                )
                p.drawLine(QPointF(0, -radius), QPointF(0, length - radius))
                p.rotate(self.tick_step)
        p.save()
        p.rotate(angle_deg)
        amber = QColor("#ffc477")
        ink = QColor(12, 19, 29, 225)
        if rotating:
            p.setPen(QPen(amber, 4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(0, -radius), QPointF(0, 17 - radius))
        p.translate(0, -self.display_radius)
        p.setBrush(amber)
        p.setPen(QPen(ink, 1))
        p.drawPolygon(QPolygonF([QPointF(-6, -5), QPointF(6, -5), QPointF(0, 5)]))
        p.restore()

        font = p.font()
        font.setBold(True)
        font.setPixelSize(12)
        p.setFont(font)
        label = angle_text(angle_deg)
        width = p.fontMetrics().horizontalAdvance(label) + 14
        badge = QRectF(0, 0, width, 20)
        radians = math.radians(angle_deg)
        ray = QPointF(math.sin(radians), -math.cos(radians))
        tangent = QPointF(-ray.y(), ray.x())
        # Keep the readout upright and clear of draggable controls.
        depth = 38 if rotating else 25
        anchor = ray * (radius - depth)
        for offset in (0, width, -width, 2 * width, -2 * width):
            badge.moveCenter(anchor + tangent * offset)
            if not QRectF(-mid, mid).contains(badge):
                continue
            if not any(
                badge.adjusted(-10, -10, 10, 10).contains(pos - margin - mid)
                for pos, _ in self.controls
            ):
                break
        else:
            badge.moveCenter(anchor)
        self.angle_rect = badge.translated(mid + margin)
        if self.angle_entry.isVisible():
            self.place_angle_entry()
        p.setPen(QPen(ink if rotating else amber, 1))
        p.setBrush(amber if rotating else ink)
        p.drawRoundedRect(badge, 6, 6)
        p.setPen(ink if rotating else amber)
        p.drawText(badge, Qt.AlignCenter, label)
        p.restore()

    def place_angle_entry(self):
        box = self.angle_entry.rect()
        box.moveCenter(self.angle_rect.center().toPoint())
        self.angle_entry.move(
            max(0, min(box.x(), self.width() - box.width())),
            max(0, min(box.y(), self.height() - box.height())),
        )

    def apply_angle(self, value):
        self.angle_entry.hide()
        self.setFocus()
        if self.source is None or self.item is not self.studio.items.currentItem():
            return
        if abs(value) > 180:
            value = round((value + 180) % 360 - 180, 4)
        if self.values[5] != value:
            self.values = (*self.values[:5], value)
            self.draw()
            self.commit_transform()
        self.studio.status.setText("Rotate   " + angle_text(value))

    def hit(self, e):
        distance, kind = min(
            (
                (math.hypot(d.x(), d.y()), kind)
                for point, kind in self.controls
                for d in [point - e.position()]
            ),
            default=(100, None),
        )
        return kind if distance < 11 else None

    def move_guides(self):
        self.references = {}
        previews = self.studio.strip.previews
        for i, key in enumerate(previews.keys):
            if not key or i == self.studio.items.currentRow():
                continue
            size = previews.source_size(key)
            if size:
                self.references[i] = bounds(*size, self.base_size(), key[5])
        for i, (pose, box) in enumerate(zip(self.poses, self.boxes)):
            if i != self.layer_index:
                self.references[-2 - i] = transform(pose).mapRect(box)
        moving = transform(self.values).mapRect(self.box)
        self.axes = tuple(Axis(i, moving, self.references) for i in range(2))

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        if self.angle_rect.contains(e.position()):
            QToolTip.hideText()
            self.place_angle_entry()
            self.angle_entry.setText(f"{self.values[5]:.4f}".rstrip("0").rstrip("."))
            self.angle_entry.show()
            self.angle_entry.setFocus()
            self.angle_entry.selectAll()
            return
        kind = self.hit(e)
        if not kind:
            if len(self.polygons) > 1 or self.layer_index < 0:
                selected = next(
                    (
                        i
                        for i in reversed(range(len(self.polygons)))
                        if self.polygons[i].containsPoint(e.position(), Qt.OddEvenFill)
                    ),
                    -1,
                )
                self.studio.layers.select(selected)
            return
        self.drag = (kind, e.position(), self.values, self.factor)
        self.snap_until = None
        if kind == "Rotate":
            QToolTip.hideText()
            self.tick_step = self.pointer_step(e.position())
            self.studio.paint_preview()
        if kind == "Move":
            self.move_guides()

    def pointer_step(self, point):
        radial = point - QRectF(self.rect()).center()
        return self.rotation_step(math.hypot(radial.x(), radial.y()))

    def rotation_step(self, distance):
        # Qt reports physical DPI in the same device-independent units as
        # pointer positions. Recheck it when dragging between monitors.
        screen = self.screen()
        dpi = screen.physicalDotsPerInch()
        rim = 10 * (dpi if dpi > 0 else screen.logicalDotsPerInch()) / 25.4
        if distance > self.display_radius:
            return 5
        return 15 if distance >= self.display_radius - rim else 45

    def mouseMoveEvent(self, e):
        if not self.drag:
            if self.angle_rect.contains(e.position()):
                self.setCursor(Qt.IBeamCursor)
                QToolTip.showText(
                    e.globalPosition().toPoint(),
                    "Click to enter exact degrees without snapping",
                    self,
                )
                return
            kind = self.hit(e)
            self.setCursor(
                {
                    "Move": Qt.SizeAllCursor,
                    "Scale": Qt.SizeFDiagCursor,
                    "Horizontal skew": Qt.SizeHorCursor,
                    "Vertical skew": Qt.SizeVerCursor,
                    "Rotate": Qt.OpenHandCursor,
                }.get(kind, Qt.ArrowCursor)
            )
            if kind:
                QToolTip.showText(
                    e.globalPosition().toPoint(),
                    "Drag to align • Keep dragging after 500 ms to pass a guide • Double-click to center"
                    if kind == "Move"
                    else "Rotate • 5° outside • 15° within the 10 mm rim • 45° farther inside • Double-click to reset"
                    if kind == "Rotate"
                    else kind + " • Double-click to reset",
                    self,
                )
            else:
                QToolTip.hideText()
            return
        # Keep input in the coordinate system from the start of the drag.
        # Reapplying the changing zoom to earlier motion causes runaway scaling.
        kind, start, initial, drag_factor = self.drag
        scale, x, y, h, v, a = initial
        center = QRectF(self.rect()).center() + QPointF(x, y) * drag_factor
        vec = start - center
        diff = e.position() - start
        dx, dy = diff.x() / drag_factor, diff.y() / drag_factor
        r = math.radians(a)
        snapped = False
        if kind == "Move":
            if not self.axes:
                self.move_guides()
            now = monotonic()
            x = self.axes[0].move(limit(x + dx, 300), now)
            y = self.axes[1].move(limit(y + dy, 300), now)
        elif kind == "Rotate":
            # Snap absolute orientation about the clip, but select the step
            # from the display center even when the clip is off-center.
            step = self.tick_step = self.pointer_step(e.position())
            raw = (a + angle(vec + diff) - angle(vec) + 180) % 360 - 180
            a = round(raw / step) * step
        elif kind == "Horizontal skew":
            h = limit(
                h - 2 * (dx * math.cos(r) + dy * math.sin(r)) / self.box.height(), 0.85
            )
        elif kind == "Vertical skew":
            v = limit(
                v + 2 * (dy * math.cos(r) - dx * math.sin(r)) / self.box.width(), 0.85
            )
        else:
            scale = max(
                0.1,
                min(
                    2.5,
                    scale
                    * (
                        1
                        + QPointF.dotProduct(vec, diff)
                        / max(1, QPointF.dotProduct(vec, vec))
                    ),
                ),
            )
            # Match the visible circle, independent of the framing preset.
            target = 638 / self.base_size()
            if self.snap_until is None and 0.95 * target <= scale <= 1.05 * target:
                self.snap_until = monotonic() + HOLD_SECONDS
            # Only continued movement breaks the snap. Releasing at rest keeps it.
            if self.snap_until is not None and monotonic() < self.snap_until:
                scale = target
                snapped = True
        self.values = tuple(round(n, 4) for n in (scale, x, y, h, v, a))
        feedback = {
            "Move": f"{x:.0f}, {y:.0f} px",
            "Scale": "Display size • 638 px" if snapped else f"{scale:.0%}",
            "Horizontal skew": f"{h:.0%}",
            "Vertical skew": f"{v:.0%}",
        }
        if kind == "Rotate":
            feedback["Rotate"] = f"{a}°   •   Snap {step}°"
        for label, axis in zip(("X", "Y"), self.axes):
            guide = axis.active
            if guide:
                name = f"Clip {guide.row + 1} " if guide.row >= 0 else ""
                feedback["Move"] += f"   •   {label} {name}{guide.label}"
        self.studio.status.setText(f"{kind}   {feedback[kind]}")
        self.draw()

    def mouseDoubleClickEvent(self, e):
        kind = self.hit(e)
        if not kind:
            return
        self.drag = (kind, e.position(), self.values, self.factor)
        self.snap_until = None
        if kind == "Rotate":
            self.tick_step = self.pointer_step(e.position())
        indices = {
            "Move": (1, 2),
            "Rotate": (5,),
            "Horizontal skew": (3,),
            "Vertical skew": (4,),
            "Scale": (0,),
        }
        self.values = tuple(
            DEFAULT[i] if i in indices[kind] else n for i, n in enumerate(self.values)
        )
        self.studio.status.setText(
            "Clip centered" if kind == "Move" else kind + " reset"
        )
        self.draw()

    def mouseReleaseEvent(self, e):
        if not self.drag:
            return
        rotating = self.drag[0] == "Rotate"
        self.drag = None
        if self.axes or rotating:
            self.axes = ()
            self.studio.paint_preview()
        self.commit_transform()

    def commit_transform(self):
        if self.item is not self.studio.items.currentItem():
            return
        stack = rows(self.item)
        i = self.layer_index
        if not 0 <= i < len(stack):
            return
        tail = stack[i][1]
        offset = tail[0] if tail else 0
        stack[i][1] = (
            [offset, *self.values, *tail[7:]]
            if self.values != DEFAULT or len(tail) > 7
            else ([offset] if offset else [])
        )
        self.studio.layers.write(stack, i, reload=False)
