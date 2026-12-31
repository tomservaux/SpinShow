"""Drag guides measured in display pixels, independent of window zoom."""

from dataclasses import dataclass
from PySide6.QtCore import QRectF
from clip_transform import transform, geometry

DIAMETER = 638
CENTER_RADIUS = DIAMETER * 0.05
CLIP_RADIUS = 8
HOLD_SECONDS = 0.5


def image_box(width, height, side, scale):
    factor = side * scale / max(width, height)
    w, h = width * factor, height * factor
    return QRectF(-w / 2, -h / 2, w, h)


def bounds(width, height, side, values):
    pose = geometry(values)
    return transform(pose).mapRect(image_box(width, height, side, pose[0]))


@dataclass(frozen=True)
class Guide:
    offset: float
    line: float
    row: int
    label: str
    radius: float


class Axis:
    def __init__(self, axis, moving, references):
        horizontal = axis == 0

        def extent(rect):
            return (
                (rect.left(), rect.right())
                if horizontal
                else (rect.top(), rect.bottom())
            )

        self.last = moving.center().x() if horizontal else moving.center().y()
        half = (moving.width() if horizontal else moving.height()) / 2
        self.guides = [Guide(0, 0, -1, "Display center", CENTER_RADIUS)]
        names = ("Left", "Right") if horizontal else ("Top", "Bottom")
        for row, rect in references.items():
            low, high = extent(rect)
            mid = (low + high) / 2
            self.guides.append(Guide(mid, mid, row, "Center", CLIP_RADIUS))
            for edge, name in zip((low, high), names):
                if abs(edge) > DIAMETER / 2:
                    continue
                for offset in (edge + half, edge - half):
                    if abs(offset) <= 300:
                        self.guides.append(Guide(offset, edge, row, name, CLIP_RADIUS))
        # Let a clip move away freely from a position it already matches.
        self.ignored = {g for g in self.guides if abs(self.last - g.offset) < 0.001}
        self.active = None

    def move(self, value, now):
        if abs(value - self.last) < 1e-8:
            return self.active.offset if self.active else value
        if self.active and now < self.until:
            self.last = value
            return self.active.offset
        if self.active:
            self.ignored.add(self.active)
            self.active = None
            self.last = value
            return value
        self.last = value
        nearby = [g for g in self.guides if abs(value - g.offset) <= g.radius]
        self.ignored.intersection_update(nearby)
        choices = [g for g in nearby if g not in self.ignored]
        if not choices:
            return value
        self.active = min(choices, key=lambda g: abs(value - g.offset))
        self.ignored.update(nearby)
        self.until = now + HOLD_SECONDS
        return self.active.offset
