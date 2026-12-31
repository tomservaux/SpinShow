from pathlib import Path
from PySide6.QtCore import Qt, QProcess, QTimer
from PySide6.QtGui import QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QLineEdit,
    QListWidget,
    QMenu,
    QCheckBox,
    QLabel,
    QComboBox,
    QHBoxLayout,
    QVBoxLayout,
    QFormLayout,
)
from imageio_ffmpeg import get_ffmpeg_exe
from clip_transform import geometry, DEFAULT
from icons import Action
from layer_filters import FILTERS, DISSOLVE, MODES, PIXELATE, PIXEL_MODES, PATTERNS
from motion import EFFECTS, NAMES, ROTATE, SPIRAL_BOTH, defaults, profile, motions
from numeric import Seconds, WholeNumber
from previews import args, picture


class MotionDialog(QDialog):
    def __init__(self, parent, path, timing, edit=False):
        super().__init__(parent)
        self.setWindowTitle("Edit clip" if edit else "Layer animations and effects")
        self.setWindowTitle(self.windowTitle() + " · " + Path(path).name)
        self.path = path
        self.timing = timing
        self.base = geometry(timing[5:])
        self.offset = timing[4] if len(timing) > 4 else 0
        self.fit = parent.mode.currentIndex() == 0
        self.color = parent.color()
        self.proc = None
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.start)
        self.finished.connect(self.shutdown)
        body = QHBoxLayout(self)
        left = QVBoxLayout()
        body.addLayout(left)
        self.layer_name = QLineEdit()
        left.addWidget(QLabel("Layer name"))
        left.addWidget(self.layer_name)
        self.timing_fields = []
        self.available = Path(path).is_file()
        if edit:
            heading = QLabel("CLIP TIMING")
            heading.setObjectName("heading")
            left.addWidget(heading)
            timing_form = QFormLayout()
            left.addLayout(timing_form)
            for i, name in enumerate(
                ("Duration", "Fade in", "Fade out", "Crossfade to next")
            ):
                field = Seconds()
                field.setRange(0 if i else 0.15, 30 if i else 3600)
                field.setValue(timing[i])
                field.setSingleStep(0.25)
                field.setSuffix(" s")
                timing_form.addRow(name, field)
                self.timing_fields.append(field)
        heading = QLabel("ANIMATION OR EFFECT")
        heading.setObjectName("heading")
        left.addWidget(heading)
        self.effects = QComboBox()
        self.effects.addItems(NAMES)
        self.effects.setToolTip("Change the selected animation. Use + to add another.")
        left.addWidget(self.effects)
        form = self.form = QFormLayout()
        left.addLayout(form)
        self.fields = []
        for name, low, high, step, tip in [
            ("Frequency", 0.05, 3, 0.05, "Complete cycles per second"),
            ("Travel", 0.1, 360, 5, "Maximum change from the starting position"),
            ("Max velocity", 0.1, 3000, 5, "Maximum change per second"),
            ("Acceleration", 0.1, 12000, 10, "Rate of speeding up and slowing down"),
        ]:
            box = Seconds()
            box.setRange(low, high)
            box.setSingleStep(step)
            box.setMinimumWidth(160)
            box.setToolTip(tip)
            form.addRow(name, box)
            box.valueChanged.connect(self.changed)
            self.fields.append(box)

        def number(name, low, high, step, unit):
            field = Seconds()
            field.setRange(low, high)
            field.setSingleStep(step)
            field.setSuffix(unit)
            field.valueChanged.connect(self.changed)
            form.addRow(name, field)
            return field

        def direction(name):
            field = QComboBox()
            field.addItems(["Clockwise", "Counterclockwise"])
            field.currentIndexChanged.connect(self.changed)
            form.addRow(name, field)
            return field

        self.seconds = number("Time per spiral", 0.1, 3600, 0.25, " s")
        self.turns = number("Spiral turns", 0.1, 20, 0.25, "")
        self.radius = number("Radius", 1, 638, 10, " px")
        self.path_direction = direction("Spiral direction")
        self.spin = QCheckBox("Rotate while spiraling")
        self.spin.toggled.connect(self.changed)
        form.addRow(self.spin)
        self.rpm = number("Spin speed", 0.1, 180, 1, " rpm")
        self.spin_direction = direction("Spin direction")
        self.amount = number("Strength", 0, 100, 1, " %")
        self.pixel_size = WholeNumber()
        self.pixel_size.setRange(1, 128)
        self.pixel_size.setSuffix(" px")
        self.pixel_size.valueChanged.connect(self.changed)
        form.addRow("Pixel size", self.pixel_size)
        self.pixel_mode = QComboBox()
        self.pixel_mode.addItems(PIXEL_MODES)
        self.pixel_mode.currentIndexChanged.connect(self.changed)
        form.addRow("Pixel motion", self.pixel_mode)
        self.end_size = WholeNumber()
        self.end_size.setRange(1, 128)
        self.end_size.setSuffix(" px")
        self.end_size.valueChanged.connect(self.changed)
        form.addRow("End size", self.end_size)
        self.grid_link = QLabel()
        form.addRow("Pixel grid", self.grid_link)
        self.pattern = QComboBox()
        self.pattern.addItems(list(PATTERNS))
        self.pattern.currentIndexChanged.connect(self.changed)
        form.addRow("Pattern", self.pattern)
        self.phase = QComboBox()
        self.phase.addItems(MODES)
        self.phase.currentIndexChanged.connect(self.changed)
        form.addRow("Dissolve mode", self.phase)
        self.span = number("Transition", 0.1, 3600, 0.25, " s")
        self.note = QLabel()
        self.note.setFixedWidth(285)
        self.note.setWordWrap(True)
        left.addWidget(self.note)
        left.addStretch()
        tools = QHBoxLayout()
        left.addLayout(tools)
        for label, fn in [
            ("Reset animation", self.reset),
            ("Cancel animation", self.reject),
            ("Apply animation", self.accept),
        ]:
            b = Action(label)
            b.setAutoDefault(False)
            if edit and label != "Reset animation":
                b.setToolTip(
                    "Apply changes" if label == "Apply animation" else "Cancel"
                )
            b.clicked.connect(fn)
            tools.addWidget(b)
            if label == "Reset animation":
                tools.addStretch()
            if label == "Apply animation":
                b.setObjectName("primary")
        self.screen = QLabel("Preparing preview…")
        self.screen.setAlignment(Qt.AlignCenter)
        self.screen.setFixedSize(328, 328)
        self.screen.setStyleSheet("background:#0c1119;border-radius:8px")
        right = QVBoxLayout()
        body.addLayout(right)
        right.addWidget(self.screen)
        bar = QHBoxLayout()
        right.addLayout(bar)
        bar.addWidget(QLabel("Layer stack"))
        bar.addStretch()
        self.stack = motions(timing[11:])
        self.loading = False
        self.buttons = []
        for label, fn in [
            ("Add animation", self.choose_effect),
            ("Remove animation", self.remove_effect),
            ("Move animation up", lambda: self.move_effect(-1)),
            ("Move animation down", lambda: self.move_effect(1)),
        ]:
            b = Action(label)
            b.setAutoDefault(False)
            b.clicked.connect(lambda checked=False, f=fn: f())
            bar.addWidget(b)
            self.buttons.append(b)
        self.stack_list = QListWidget()
        self.stack_list.setFixedHeight(106)
        right.addWidget(self.stack_list)
        self.stack_list.currentRowChanged.connect(self.load_effect)
        self.effects.currentIndexChanged.connect(self.reset)
        self.effects.setEnabled(self.available)
        self.display_stack(0)
        if edit:
            self.timing_fields[0].valueChanged.connect(self.changed)

    def choose_effect(self):
        menu = QMenu(self)
        for index, name in enumerate(NAMES[1:], 1):
            if index == DISSOLVE:
                menu.addSection("Layer effects")
            menu.addAction(name, lambda checked=False, k=index: self.add_effect(k))
        button = self.buttons[0]
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        menu.deleteLater()

    def add_effect(self, index):
        self.stack.append(defaults(index))
        self.display_stack(len(self.stack) - 1)

    def remove_effect(self):
        row = self.stack_list.currentRow()
        if row >= 0:
            self.stack.pop(row)
            self.display_stack(min(row, len(self.stack) - 1))

    def move_effect(self, step):
        row = self.stack_list.currentRow()
        if row >= 0 and 0 <= row + step < len(self.stack):
            self.stack.insert(row + step, self.stack.pop(row))
            self.display_stack(row + step)

    def display_stack(self, row):
        self.stack_list.blockSignals(True)
        self.stack_list.clear()
        self.stack_list.addItems([NAMES[e[0]] for e in self.stack])
        self.stack_list.setCurrentRow(row if self.stack else -1)
        self.stack_list.blockSignals(False)
        self.load_effect(self.stack_list.currentRow())

    def load_effect(self, row):
        settings = self.stack[row] if row >= 0 else defaults(0)
        self.effects.blockSignals(True)
        self.effects.setCurrentIndex(settings[0])
        self.effects.blockSignals(False)
        for button, enabled in zip(
            self.buttons, (True, row >= 0, row > 0, 0 <= row < len(self.stack) - 1)
        ):
            button.setEnabled(self.available and enabled)
        self.loading = True
        self.configure(settings)
        self.loading = False
        self.changed()

    def reset(self, *_):
        index = self.effects.currentIndex()
        if not index:
            self.remove_effect()
        elif self.stack_list.currentRow() < 0:
            self.add_effect(index)
        else:
            self.loading = True
            self.configure(defaults(index))
            self.loading = False
            self.changed()

    def combined(self):
        return tuple(value for effect in self.stack for value in effect)

    def configure(self, settings):
        index = settings[0]
        for field in self.fields:
            self.form.setRowVisible(field, 0 < index < ROTATE)
        for field in (
            self.seconds,
            self.turns,
            self.radius,
            self.path_direction,
            self.spin,
        ):
            self.form.setRowVisible(field, ROTATE < index < DISSOLVE)
        for field in (self.rpm, self.spin_direction):
            self.form.setRowVisible(field, ROTATE <= index < DISSOLVE)
        self.form.setRowVisible(self.amount, index in FILTERS and index != PIXELATE)
        row = self.stack_list.currentRow()
        grid = (
            next(
                (
                    effect
                    for effect in reversed(self.stack[: max(0, row)])
                    if effect[0] == PIXELATE
                ),
                None,
            )
            if index == DISSOLVE
            else None
        )
        self.form.setRowVisible(self.grid_link, grid is not None)
        if grid:
            sizes = f"{grid[1]:g} → {grid[4]:g}" if grid[2] else f"{grid[1]:g}"
            self.grid_link.setText(f"Pixelate · {sizes} px")
            self.grid_link.setToolTip(
                "Follows the nearest Pixelate above this effect. Edit Pixelate to change the grid."
            )
        self.form.setRowVisible(
            self.pixel_size, index in (DISSOLVE, PIXELATE) and grid is None
        )
        self.form.setRowVisible(self.pattern, index == DISSOLVE)
        self.form.setRowVisible(self.phase, index == DISSOLVE)
        self.form.setRowVisible(self.pixel_mode, index == PIXELATE)
        self.form.setRowVisible(self.end_size, index == PIXELATE)
        self.form.setRowVisible(self.span, index in (DISSOLVE, PIXELATE))
        self.form.labelForField(self.pixel_size).setText(
            "Start size" if index == PIXELATE else "Pixel size"
        )
        if index in FILTERS:
            _, label, unit, _, maximum = FILTERS[index]
            self.form.labelForField(self.amount).setText(label)
            self.amount.setMaximum(maximum)
            self.amount.setSuffix(" " + unit)
            self.amount.setValue(settings[1])
            self.pixel_size.setValue(
                round(settings[1] if index == PIXELATE else settings[4])
            )
            self.pixel_mode.setCurrentIndex(settings[2] if index == PIXELATE else 0)
            self.end_size.setValue(
                round(settings[4]) or (64 if settings[1] < 64 else 1)
            )
            pattern, phase = (
                divmod(settings[2], len(MODES)) if index == DISSOLVE else (0, 0)
            )
            self.pattern.setCurrentIndex(pattern)
            self.phase.setCurrentIndex(phase)
            self.span.setValue(settings[3] or 1)
            return
        if index >= ROTATE:
            _, seconds, turns, radius, rpm = settings
            self.seconds.setValue(seconds)
            self.turns.setValue(abs(turns))
            self.radius.setValue(radius)
            self.path_direction.setCurrentIndex(int(turns < 0))
            self.rpm.setValue(abs(rpm) or 15)
            self.spin_direction.setCurrentIndex(int(rpm < 0))
            self.spin.setChecked(bool(rpm))
            self.changed()
            return
        _, unit, _, maximum, _, _ = EFFECTS[index]
        for i, (box, value, suffix) in enumerate(
            zip(self.fields, settings[1:], ("Hz", unit, unit + "/s", unit + "/s²"))
        ):
            box.blockSignals(True)
            box.setEnabled(bool(index))
            box.setSuffix(" " + suffix)
            if i == 1:
                box.setMaximum(maximum or 100)
            box.setValue(value)
            box.blockSignals(False)
        self.changed()

    def values(self):
        index = self.effects.currentIndex()
        if index == PIXELATE:
            mode = self.pixel_mode.currentIndex()
            return (
                index,
                self.pixel_size.value(),
                mode,
                self.span.value() if mode else 0,
                self.end_size.value() if mode else 0,
            )
        if index in FILTERS:
            return (
                (
                    index,
                    self.amount.value(),
                    self.pattern.currentIndex() * len(MODES)
                    + self.phase.currentIndex(),
                    self.span.value(),
                    self.pixel_size.value(),
                )
                if index == DISSOLVE
                else (index, self.amount.value(), 0, 0, 0)
            )
        if index >= ROTATE:
            rpm = self.rpm.value() * (-1 if self.spin_direction.currentIndex() else 1)
            if index == ROTATE:
                return (index, 0, 0, 0, rpm)
            turns = self.turns.value() * (
                -1 if self.path_direction.currentIndex() else 1
            )
            return (
                index,
                self.seconds.value(),
                turns,
                self.radius.value(),
                rpm if self.spin.isChecked() else 0,
            )
        return (index, *(box.value() for box in self.fields)) if index else ()

    def result_timing(self):
        motion = self.combined()
        data = [f.value() for f in self.timing_fields] or list(self.timing[:4])
        if motion or self.base != DEFAULT:
            data.extend((self.offset, *self.base, *motion))
        elif self.offset:
            data.append(self.offset)
        return data

    def changed(self, *_):
        if self.loading:
            return
        settings = self.values()
        row = self.stack_list.currentRow()
        if settings and row >= 0:
            self.stack[row] = settings
            self.stack_list.item(row).setText(NAMES[settings[0]])
        if settings and settings[0] == PIXELATE:
            _, start, mode, span, end = settings
            self.span.setEnabled(bool(mode))
            self.end_size.setEnabled(bool(mode))
            note = (
                f"{start} px → {end} px in {span:g} s"
                if mode
                else "Choose pixel motion to animate the block size."
            )
            if mode == 3:
                note += f" • Round trip {2 * span:g} s"
        elif settings and settings[0] in FILTERS:
            self.span.setEnabled(bool(self.phase.currentIndex()))
            note = (
                "Dissolve reveals the layers underneath in square blocks. Transition time is limited to the clip length."
                if settings[0] == DISSOLVE
                else "Applies to this layer before motion and compositing."
            )
        elif settings and settings[0] >= ROTATE:
            index, seconds, turns, radius, rpm = settings
            self.rpm.setEnabled(bool(rpm))
            self.spin_direction.setEnabled(bool(rpm))
            if index == ROTATE:
                note = f"Continuous rotation • One turn every {60 / abs(rpm):.2f} s"
            else:
                length = (
                    self.timing_fields[0].value()
                    if self.timing_fields
                    else self.timing[0]
                )
                span = min(seconds, length / (2 if index == SPIRAL_BOTH else 1))
                note = f"{span:g} s per spiral • {abs(turns):g} turns"
                if span < seconds:
                    note += " (shortened to fit)"
                note += "\n" + (
                    "The clip spins throughout playback."
                    if rpm
                    else "This spiral adds no spin."
                )
        elif settings:
            half, speed, _, travel = profile(settings)
            unit = EFFECTS[settings[0]][1]
            note = f"Cycle {2 * half:.2f} s   •   Travel {travel:.2f} {unit}\nPeak velocity {speed:.2f} {unit}/s"
            if travel + 0.005 < settings[2]:
                note += (
                    "\nLower the frequency or raise the motion limits for more travel."
                )
        else:
            note = "Use + to add animations. Select a row to adjust its settings."
        self.note.setText(note)
        self.delay.start(180)

    def shutdown(self, *_):
        self.delay.stop()
        proc, self.proc = self.proc, None
        if proc:
            proc.kill()
            proc.waitForFinished(500)
            proc.deleteLater()

    def start(self):
        self.shutdown()
        if not self.available:
            self.screen.setText("Link original to preview this clip.")
            return
        proc = self.proc = QProcess(self)
        buf = bytearray()
        size = 320

        def frame():
            if self.proc is not proc:
                return
            buf.extend(proc.readAllStandardOutput().data())
            n = size * size * 3
            end = len(buf) // n * n
            if not end:
                return
            pix = picture(buf[end - n : end], size)
            del buf[:end]
            canvas = QPixmap(size, size)
            canvas.fill(Qt.transparent)
            painter = QPainter(canvas)
            painter.setRenderHints(
                QPainter.Antialiasing | QPainter.SmoothPixmapTransform
            )
            circle = QPainterPath()
            circle.addEllipse(0, 0, size, size)
            painter.setClipPath(circle)
            painter.drawPixmap(canvas.rect(), pix, pix.rect().adjusted(8, 8, -8, -8))
            painter.end()
            self.screen.setPixmap(canvas)

        def finished(code, *_):
            if self.proc is not proc:
                return
            if code:
                self.screen.setText("Preview unavailable")
            else:
                self.delay.start(40)

        proc.readyReadStandardOutput.connect(frame)
        proc.finished.connect(finished)
        proc.start(
            get_ffmpeg_exe(),
            args(
                self.path,
                self.offset,
                size,
                True,
                self.color,
                self.timing_fields[0].value() if self.timing_fields else self.timing[0],
                self.base + self.combined(),
                self.fit,
            ),
        )
