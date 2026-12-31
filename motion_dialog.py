from pathlib import Path
from PySide6.QtCore import QEvent, Qt, QProcess, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QColorDialog,
    QWidget,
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
from cutout import tolerance_slider
from colors import Swatch, Dropper
from layer_filters import (
    COLOR_DISSOLVE,
    FILTERS,
    DISSOLVE,
    MODES,
    PIXELATE,
    PIXEL_MODES,
    PATTERNS,
)
from path_editor import PathEditor
from motion import MOTION_PATH, start_time, EFFECTS, NAMES, ROTATE, SPIRAL_BOTH, defaults, profile, motions, pack
from numeric import Seconds, WholeNumber
from previews import args, picture


class MotionDialog(QDialog):
    def __init__(self, parent, path, timing, edit=False):
        super().__init__(parent)
        self.setWindowTitle("Edit clip" if edit else "Layer animations and effects")
        self.setWindowTitle(self.windowTitle() + " · " + Path(path).name)
        self.clip_inputs = None
        self.group_index = None
        self.group_center = (0, 0)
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
        self.name_label = QLabel("Layer name")
        left.addWidget(self.name_label)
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
        self.kind = 0
        self.effects = QComboBox()
        self.effects.addItem("＋ Add Animation/Effect")
        for index, name in enumerate(NAMES[1:], 1):
            group = "Visual effects" if index in FILTERS else "Motion"
            self.effects.addItem(f"{group}   ·   {name}")
        self.effects.installEventFilter(self)
        self.effects.setAccessibleName("Add Animation/Effect")
        self.effects.setToolTip(
            "Motion moves or reshapes a layer. Visual effects change its pixels or transparency. "
            "Choose either to add another entry."
        )
        self.effects.setMaxVisibleItems(14)
        left.addWidget(self.effects)
        self.edit_heading = QLabel()
        self.edit_heading.setObjectName("heading")
        left.addWidget(self.edit_heading)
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
        self.key_controls = QWidget()
        key_form = QFormLayout(self.key_controls)
        key_form.setContentsMargins(0, 0, 0, 0)
        key_bar = QHBoxLayout()
        self.key_swatch = Swatch(self.key_controls, "Dissolve color", 0, 0)
        self.key_swatch.setFixedSize(25, 25)
        self.key_swatch.setAutoDefault(False)
        self.key_swatch.clicked.connect(self.choose_color)
        self.key_hex = QLabel()
        self.key_picker = Action("Eyedropper")
        self.key_picker.setAutoDefault(False)
        self.key_picker.setToolTip(
            "Sample the original preview or anywhere in SpinShow • Esc cancels"
        )
        self.dropper = Dropper(self, self.pick_color)
        self.key_picker.clicked.connect(self.sample_original)
        for widget in (self.key_swatch, self.key_hex, self.key_picker):
            key_bar.addWidget(widget)
        key_form.addRow("Color", key_bar)
        tolerance = QHBoxLayout()
        self.tolerance = tolerance_slider()
        self.tolerance.setMinimumWidth(110)
        self.tolerance_value = QLabel()
        self.tolerance_value.setFixedWidth(32)
        tolerance.addWidget(self.tolerance, 1)
        tolerance.addWidget(self.tolerance_value)
        self.tolerance.valueChanged.connect(self.changed)
        key_form.addRow("Tolerance", tolerance)
        self.key_preview = QComboBox()
        self.key_preview.addItems(
            ["Timed playback", "Before dissolve", "Fully dissolved"]
        )
        self.key_preview.currentIndexChanged.connect(self.changed)
        key_form.addRow("Preview", self.key_preview)
        form.addRow(self.key_controls)
        self.key_start = number("Start", 0, 3600, 0.1, " s")
        self.key_start.setToolTip("Seconds from the beginning of this clip")
        self.key_duration = number("Duration", 0.05, 3600, 0.1, " s")
        for field in (self.key_start, self.key_duration):
            field.valueChanged.connect(self.timed_preview)
        self.key_duration.setToolTip(
            "Time to dissolve the selected color • Shorter is faster"
        )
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
                self.reset_button = b
                tools.addStretch()
            if label == "Apply animation":
                b.setToolTip("Apply all changes")
                b.setObjectName("primary")
        self.screen = QLabel("Preparing preview…")
        self.screen.installEventFilter(self)
        self.screen.setAlignment(Qt.AlignCenter)
        self.screen.setFixedSize(328, 328)
        self.path_editor = PathEditor(self)
        self.form.addRow(self.path_editor)
        self.screen.setStyleSheet("background:#0c1119;border-radius:8px")
        right = QVBoxLayout()
        body.addLayout(right)
        right.addWidget(self.screen)
        bar = QHBoxLayout()
        right.addLayout(bar)
        self.stack_heading = QLabel()
        bar.addWidget(self.stack_heading)
        bar.addStretch()
        self.stack = motions(timing[11:])
        self.aliases = [""] * len(self.stack)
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
        self.effects.currentIndexChanged.connect(self.add_effect)
        self.effects.setEnabled(self.available)
        self.display_stack(0)
        if edit:
            self.timing_fields[0].valueChanged.connect(self.changed)

    def timed_preview(self):
        if not self.loading:
            self.key_preview.setCurrentIndex(0)

    def pick_color(self, value, *_):
        self.key_swatch.set_color(QColor(value).name())
        self.key_hex.setText(self.key_swatch.color.upper())
        if not self.loading and self.key_preview.currentIndex() == 1:
            self.key_preview.setCurrentIndex(2)
        self.changed()

    def choose_color(self):
        value = QColorDialog.getColor(
            QColor(self.key_swatch.color), self, "Dissolve color"
        )
        if value.isValid():
            self.pick_color(value)

    def sample_original(self):
        self.key_preview.setCurrentIndex(1)
        self.dropper.start()

    def eventFilter(self, obj, event):
        if obj is self.effects and event.type() in (QEvent.Wheel, QEvent.KeyPress) and not self.effects.view().isVisible():
            if event.type() == QEvent.Wheel:
                event.ignore()
                return True
            if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Up, Qt.Key_Down):
                self.effects.showPopup()
                return True
        if (
            event.type() == QEvent.MouseButtonPress
            and obj is self.screen
            and event.button() == Qt.LeftButton
            and self.kind == COLOR_DISSOLVE
        ):
            pic = self.screen.pixmap()
            if not pic.isNull():
                pos = (
                    event.position().toPoint()
                    - self.screen.rect().center()
                    + pic.rect().center()
                )
                if pic.rect().contains(pos):
                    color = pic.toImage().pixelColor(pos)
                    if color.alpha():
                        self.pick_color(color)
                        return True
        return super().eventFilter(obj, event)

    def choose_effect(self):
        menu = QMenu(self)
        menu.addSection("Motion")
        for index, name in enumerate(NAMES[1:], 1):
            if index == MOTION_PATH:
                continue
            if index == DISSOLVE:
                menu.addAction(NAMES[MOTION_PATH], lambda: self.add_effect(MOTION_PATH))
                menu.addSection("Visual effects")
            menu.addAction(name, lambda checked=False, k=index: self.add_effect(k))
        button = self.buttons[0]
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        menu.deleteLater()

    def add_effect(self, index):
        if not index:
            return
        self.effects.setCurrentIndex(0)
        effect = defaults(index)
        if index == MOTION_PATH:
            # Allow a short clip to reach the final point before the last frame.
            length = self.timing_fields[0].value() if self.timing_fields else self.timing[0]
            effect = (index, max(.05, min(effect[1], round(length - .05, 2))), *effect[2:])
        self.stack.append(effect)
        self.aliases.append("")
        self.display_stack(len(self.stack) - 1)

    def remove_effect(self):
        row = self.stack_list.currentRow()
        if row >= 0:
            self.stack.pop(row)
            self.aliases.pop(row)
            self.display_stack(min(row, len(self.stack) - 1))

    def move_effect(self, step):
        row = self.stack_list.currentRow()
        if row >= 0 and 0 <= row + step < len(self.stack):
            self.stack.insert(row + step, self.stack.pop(row))
            self.aliases.insert(row + step, self.aliases.pop(row))
            self.display_stack(row + step)

    def entry_label(self, row):
        effect = self.stack[row]
        delay = start_time(effect)
        return f"{self.aliases[row] or NAMES[effect[0]]}   ·   {delay:g} s"

    def display_stack(self, row):
        self.stack_list.blockSignals(True)
        self.stack_list.clear()
        self.stack_list.addItems(
            [self.entry_label(i) for i in range(len(self.stack))]
        )
        self.stack_list.setCurrentRow(row if self.stack else -1)
        self.stack_list.blockSignals(False)
        self.load_effect(self.stack_list.currentRow())

    def load_effect(self, row):
        settings = self.stack[row] if row >= 0 else defaults(0)
        self.kind = settings[0]
        self.stack_heading.setText(f"Animations and effects ({len(self.stack)})")
        self.edit_heading.setText(f"Editing {NAMES[self.kind]}" if self.kind else "Choose an animation or effect")
        self.reset_button.setEnabled(row >= 0)
        for button, enabled in zip(
            self.buttons, (True, row >= 0, row > 0, 0 <= row < len(self.stack) - 1)
        ):
            button.setEnabled(self.available and enabled)
        self.loading = True
        self.configure(settings)
        self.loading = False
        self.changed()

    def reset(self, *_):
        if self.kind:
            self.loading = True
            self.configure(defaults(self.kind))
            self.loading = False
            self.changed()

    def combined(self):
        return pack(self.stack)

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
        self.form.setRowVisible(self.key_start, bool(index))
        self.key_start.setValue(start_time(settings))
        self.form.setRowVisible(self.path_editor, index == MOTION_PATH)
        self.path_editor.canvas.setVisible(index == MOTION_PATH)
        if index == MOTION_PATH:
            self.path_editor.load(settings)
        settings = settings[:5]
        for field in (self.key_controls, self.key_duration):
            self.form.setRowVisible(field, index == COLOR_DISSOLVE)
        self.screen.setCursor(
            Qt.CrossCursor if index == COLOR_DISSOLVE else Qt.ArrowCursor
        )
        self.form.setRowVisible(
            self.amount, index in FILTERS and index not in (PIXELATE, COLOR_DISSOLVE)
        )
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
        if index == MOTION_PATH:
            return
        if index == COLOR_DISSOLVE:
            _, rgb, tolerance, start, duration = settings
            self.key_preview.setCurrentIndex(0)
            self.pick_color(QColor.fromRgb(rgb))
            self.tolerance.setValue(tolerance)
            self.key_start.setValue(start)
            self.key_duration.setValue(duration)
            return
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
        index = self.kind
        if index == MOTION_PATH:
            return self.path_editor.values()
        if index == COLOR_DISSOLVE:
            return (
                index,
                int(self.key_swatch.color[1:], 16),
                self.tolerance.value(),
                self.key_start.value(),
                self.key_duration.value(),
            )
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
            delay = self.key_start.value()
            self.stack[row] = (
                (*settings, delay) if delay and settings[0] not in (COLOR_DISSOLVE, MOTION_PATH) else settings
            )
            entry = self.stack_list.item(row)
            entry.setText(self.entry_label(row))
            entry.setToolTip(f"{NAMES[settings[0]]} • Starts at {delay:g} s")
        if settings and settings[0] == MOTION_PATH:
            note = "Click to add a point. Drag numbers to move them."
            if settings[2]:
                note += " Drag the gold squares to adjust the curve."
            note += f" {settings[1] / (settings[4] - 1):.2f} s per segment."
            length = self.timing_fields[0].value() if self.timing_fields else self.timing[0]
            if settings[5] < length < settings[5] + settings[1]:
                note += " The clip ends before the last point."
        elif settings and settings[0] == COLOR_DISSOLVE:
            _, _, tol, start, duration = settings
            self.tolerance_value.setText(str(tol))
            length = (
                self.timing_fields[0].value() if self.timing_fields else self.timing[0]
            )
            note = f"Click a color in the preview. Dissolve from {start:g} to {start + duration:g} s."
            if start >= length:
                note += " Start is outside this clip."
            elif start + duration > length:
                note += " The clip ends before the dissolve finishes."
        elif settings and settings[0] == PIXELATE:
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
                else "Applies to the combined clip."
                if self.clip_inputs is not None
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
                length = max(0, length - self.key_start.value())
                span = min(seconds, length / (2 if index == SPIRAL_BOTH else 1))
                note = f"{span:g} s per spiral • {abs(turns):g} turns"
                if span < seconds:
                    note += " (shortened to fit)"
                note += "\n" + (
                    "Spin begins at the start time."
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
            note = "Choose Add Animation/Effect to append another entry. Select a row below the preview to edit it."
        if settings and settings[0] != COLOR_DISSOLVE:
            length = self.timing_fields[0].value() if self.timing_fields else self.timing[0]
            if self.key_start.value() >= length:
                note = "Start is outside this clip. " + note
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
        stack = self.stack.copy()
        row = self.stack_list.currentRow()
        if row >= 0 and stack[row][0] == COLOR_DISSOLVE:
            mode = self.key_preview.currentIndex()
            if mode == 1:
                stack = stack[:row]
            elif mode == 2:
                # Force the completed color key only in this preview.
                stack[row] = (*stack[row][:3], -1, 1)
        combined = pack(stack)
        values = self.base + combined
        if self.clip_inputs is not None:
            from composition import Extras, split_stack, group_pose, layer_groups, clip_fx

            pose, layers = split_stack(self.clip_inputs)
            group = group_pose(self.clip_inputs)
            groups = list(layer_groups(self.clip_inputs))
            if self.group_index is not None:
                lo, hi, _ = groups[self.group_index]
                groups[self.group_index] = (lo, hi, combined)
                combined = clip_fx(self.clip_inputs)
            values = (*pose, Extras(layers, self.color, combined, group, tuple(groups)))
            if not combined and not layers and not group:
                values = pose
        proc.start(
            get_ffmpeg_exe(),
            args(
                self.path,
                self.offset,
                size,
                True,
                self.color,
                self.timing_fields[0].value() if self.timing_fields else self.timing[0],
                values,
                self.fit,
            ),
        )
