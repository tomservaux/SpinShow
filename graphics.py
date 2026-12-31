from numeric import WholeNumber
from icons import Action
from pathlib import Path
from picker import Picker
from canvas import Canvas, Layout
from effects import EFFECTS, TEXT_MODES, TEXT_FAMILY, frame
from PySide6.QtCore import QTimer
from imageio_ffmpeg import get_ffmpeg_exe
import time, subprocess
from uuid import uuid4
from PySide6.QtCore import QStandardPaths
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QDialog,
    QLineEdit,
    QHBoxLayout,
    QVBoxLayout,
    QLabel,
    QComboBox,
    QColorDialog,
    QCheckBox,
    QFontComboBox,
    QMessageBox,
)


class Lettering(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Create text graphic")
        row = QHBoxLayout(self)
        form = QVBoxLayout()
        row.addLayout(form)
        self.name_label = QLabel("Layer name")
        self.layer_name = QLineEdit()
        form.addWidget(self.name_label)
        form.addWidget(self.layer_name)
        self.name_label.hide()
        self.layer_name.hide()
        self.fit = parent.mode
        self.text = Canvas(self)
        row.addWidget(self.text)
        insert = Action("Search emoji")
        insert.clicked.connect(self.insert)
        form.addWidget(insert)
        self.motion = QComboBox()
        self.motion.addItems(
            ["Still emoji", "Bounce", "Wiggle", "Spin", "Pulse", "Wave", "Twinkle"]
        )
        form.addWidget(self.motion)
        self.fonts = QFontComboBox()
        form.addWidget(self.fonts)
        form.addWidget(QLabel("Horizontal alignment"))
        self.horizontal = QComboBox()
        self.horizontal.addItems(["Left", "Center", "Right"])
        self.horizontal.setCurrentIndex(1)
        form.addWidget(self.horizontal)
        form.addWidget(QLabel("Vertical alignment"))
        self.vertical = QComboBox()
        self.vertical.addItems(["Top", "Middle", "Bottom"])
        self.vertical.setCurrentIndex(1)
        form.addWidget(self.vertical)
        form.addWidget(QLabel("Enter adds a line. Enter twice adds a blank line."))
        self.bold = QCheckBox("Bold")
        self.bold.setChecked(True)
        form.addWidget(self.bold)
        form.addWidget(QLabel("Text size • automatically shrinks to fit"))
        self.size = WholeNumber()
        self.size.setRange(16, 800)
        self.size.setValue(280)
        form.addWidget(self.size)
        fg = parent.swatches.fg.color if hasattr(parent, "swatches") else "#ffffff"
        self.color = QColor("transparent" if fg == "clear" else fg)
        self.pick = Action("Choose text color")
        from colors import Dropper

        self.dropper = Dropper(self, self.sample)
        color_row = QHBoxLayout()
        color_row.addWidget(self.pick)
        eye = Action("Eyedropper")
        eye.setToolTip("Sample text color anywhere inside SpinShow • Esc cancels")
        eye.clicked.connect(self.dropper.start)
        color_row.addWidget(eye)
        form.addLayout(color_row)
        self.pick.clicked.connect(self.choose)
        form.addWidget(QLabel("Animation"))
        self.effect = QComboBox()
        self.effect.addItems(list(dict.fromkeys(TEXT_FAMILY.get(k,k) for k in EFFECTS)))
        self.effect_mode = QComboBox()
        self.effect_mode.setAccessibleName("Animation mode")
        self.effect_mode.setToolTip("Animation mode")
        self.effect.currentIndexChanged.connect(lambda _: self.update_modes(self.effect.currentText()))
        self.update_modes(self.effect.currentText())
        motion_row = QHBoxLayout()
        motion_row.addWidget(self.effect)
        motion_row.addWidget(self.effect_mode)
        form.addLayout(motion_row)
        self.seconds = WholeNumber()
        self.seconds.setRange(1, 30)
        self.seconds.setValue(5)
        self.seconds.setSuffix(" seconds per loop")
        form.addWidget(self.seconds)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.save = Action("Save PNG and add to playlist")
        self.save.setObjectName("primary")
        form.addWidget(self.save)
        self.save.clicked.connect(self.commit)
        form.addWidget(
            QLabel("Click the circle to type. Click outside it to preview motion.")
        )
        cancel = Action("Back")
        cancel.clicked.connect(self.reject)
        form.addWidget(cancel)
        for sig in [
            self.motion.currentIndexChanged,
            self.effect.currentIndexChanged,
            self.effect_mode.currentIndexChanged,
            self.seconds.valueChanged,
            self.vertical.currentIndexChanged,
            self.horizontal.currentIndexChanged,
            self.text.textChanged,
            self.fonts.currentFontChanged,
            self.bold.toggled,
            self.size.valueChanged,
        ]:
            sig.connect(self.paint)
        self.paint()

    def sample(self, value, *_):
        self.color = QColor(value)
        self.paint()

    def choose(self):
        c = QColorDialog.getColor(self.color, self)
        if c.isValid():
            self.color = c
            self.paint()

    def update_modes(self, family):
        self.effect_mode.blockSignals(True)
        self.effect_mode.clear()
        for preset, label in TEXT_MODES.get(family, {}).items():
            self.effect_mode.addItem(label, preset)
        self.effect_mode.setVisible(bool(self.effect_mode.count()))
        self.effect_mode.blockSignals(False)

    def preset(self):
        return self.effect_mode.currentData() or self.effect.currentText()

    def settings(self):
        return [
            self.text.toPlainText(),
            self.fonts.currentFont().family(),
            self.bold.isChecked(),
            self.size.value(),
            self.color.name() if self.color.alpha() else "transparent",
            self.horizontal.currentIndex(),
            self.vertical.currentIndex(),
            self.motion.currentIndex(),
            EFFECTS.index(self.preset()),
            self.seconds.value(),
        ]

    def load(self, data):
        text, family, bold, size, color, h, v, motion, effect, seconds = data
        self.color = QColor(color)
        self.fonts.setCurrentFont(QFont(family))
        self.bold.setChecked(bold)
        self.size.setValue(size)
        self.horizontal.setCurrentIndex(h)
        self.vertical.setCurrentIndex(v)
        self.motion.setCurrentIndex(motion)
        preset = EFFECTS[effect] if type(effect) is int and 0 <= effect < len(EFFECTS) else "Still"
        self.effect.setCurrentText(TEXT_FAMILY.get(preset, preset))
        if preset in TEXT_FAMILY:
            self.effect_mode.setCurrentIndex(self.effect_mode.findData(preset))
        self.seconds.setValue(seconds)
        self.text.setPlainText(text)

    def insert(self):
        dlg = Picker(self)
        if dlg.exec():
            self.text.insertPlainText(dlg.result_value)
        self.text.setFocus()

    def paint(self, *_):
        self.model = Layout(self)
        self.save.setEnabled(self.model.valid)
        self.start = time.monotonic()
        self.timer.stop()
        if self.effect.currentIndex() or self.motion.currentIndex():
            self.timer.start(50)
            self.save.setText("Save video and add to playlist")
        else:
            self.save.setText("Save PNG and add to playlist")
        self.preview = frame(self.model.render(), self.preset(), 0.4, 638)
        self.tick()

    def tick(self):
        phase = ((time.monotonic() - self.start) / self.seconds.value()) % 1
        if not self.text.hasFocus() or not hasattr(self, "preview"):
            self.preview = frame(
                self.model.render(phase), self.preset(), phase, 638
            )
        self.text.viewport().update()

    def commit(self):
        if not self.color.alpha():
            QMessageBox.information(
                self,
                "Transparent foreground",
                "Choose a visible text color or use the eyedropper before saving.",
            )
            return
        animated = self.motion.currentIndex() or self.effect.currentIndex()
        folder = (
            Path(
                QStandardPaths.writableLocation(
                    QStandardPaths.MoviesLocation
                    if animated
                    else QStandardPaths.PicturesLocation
                )
            )
            / "SpinShow"
        )
        folder.mkdir(exist_ok=True, parents=True)
        name = " ".join(self.text.toPlainText().split())[:36].translate(
            str.maketrans({ch: "-" for ch in '<>:"/\\|?*'})
        )
        self.path = str(folder / f"{name} {uuid4().hex[:6]}.png")
        if animated:
            self.timer.stop()
            self.path = self.path[:-4] + ".mov"
            self.save.setText("Rendering…")
            self.save.repaint()
            try:
                encode(
                    self.path,
                    self.model,
                    self.preset(),
                    self.seconds.value(),
                )
            except Exception as exc:
                Path(self.path).unlink(missing_ok=True)
                QMessageBox.warning(self, "Export failed", str(exc))
                self.paint()
                return
            self.accept()
            return
        if not self.model.render().save(self.path):
            QMessageBox.warning(self, "Save failed", "Could not save the graphic.")
            return
        self.accept()


def encode(path, image, effect, seconds):
    count = seconds * 20
    with subprocess.Popen(
        [
            get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-n",
            "-f",
            "rawvideo",
            "-s",
            "1024x1024",
            "-pix_fmt",
            "bgra",
            "-r",
            "20",
            "-i",
            "pipe:0",
            "-an",
            "-c:v",
            "qtrle",
            "-pix_fmt",
            "argb",
            path,
        ],
        stdin=subprocess.PIPE,
    ) as proc:
        for i in range(count):
            pic = frame(image.render(i / count), effect, i / count)
            proc.stdin.write(pic.constBits())
        proc.stdin.close()
        if proc.wait():
            raise ValueError("Could not render the animation.")
