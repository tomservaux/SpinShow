"""In-app color sampling. No desktop screen capture or portal access."""

from PySide6.QtCore import QEvent, QObject, Qt, QRect, QSize
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget, QColorDialog, QPushButton
from icons import Action
from backdrop import checker


class Dropper(QObject):
    def __init__(self, parent, callback):
        super().__init__(parent)
        self.callback = callback
        self.active = False
        self.pending = None
        parent.destroyed.connect(self.stop)

    def start(self):
        if self.active:
            self.stop()
            return
        self.active = True
        QApplication.setOverrideCursor(Qt.CrossCursor)
        QApplication.instance().installEventFilter(self)

    def stop(self, *_):
        if self.active:
            self.active = False
            QApplication.instance().removeEventFilter(self)
            QApplication.restoreOverrideCursor()
        self.pending = None

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.ApplicationDeactivate or (
            obj is self.parent() and kind in (QEvent.Hide, QEvent.Close)
        ):
            self.stop()
        if kind in (QEvent.ShortcutOverride, QEvent.KeyPress):
            event.accept()
            if kind == QEvent.KeyPress and event.key() == Qt.Key_Escape:
                self.stop()
            return True
        if kind in (QEvent.ToolTip, QEvent.ContextMenu, QEvent.MouseButtonDblClick):
            return True
        if not isinstance(obj, QWidget):
            return False
        if kind == QEvent.MouseButtonPress:
            window = obj.window()
            pos = window.mapFromGlobal(event.globalPosition().toPoint())
            if event.button() in (
                Qt.LeftButton,
                Qt.RightButton,
            ) and window.rect().contains(pos):
                shot = window.grab(QRect(pos.x(), pos.y(), 1, 1)).toImage()
                if not shot.isNull():
                    self.pending = (
                        shot.pixelColor(0, 0).name(),
                        event.button() == Qt.RightButton,
                    )
            return True
        if kind == QEvent.MouseButtonRelease:
            pending = self.pending
            self.stop()
            if pending:
                self.callback(*pending)
            return True
        return False


class Swatch(QPushButton):
    def __init__(self, parent, title, x, y):
        super().__init__(parent)
        self.title = title
        self.setGeometry(x, y, 21, 21)
        self.setAccessibleName(title)
        self.setCursor(Qt.PointingHandCursor)
        self.set_color("clear")

    def set_color(self, color):
        self.color = color
        self.setToolTip(self.title + " • " + color + " • Click to choose")
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        if self.color == "clear":
            p.drawImage(0, 0, checker(21, 21, 5))
        else:
            p.fillRect(self.rect(), QColor(self.color))
        p.setPen(
            QPen(
                QColor(
                    "#80ffe5" if self.hasFocus() or self.underMouse() else "#d4dee9"
                ),
                1,
            )
        )
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        p.end()


class Palette(QWidget):
    def __init__(self, w, bar):
        super().__init__(w)
        self.w = w
        self.setFixedSize(36, 36)
        self.bg = Swatch(self, "Background", 15, 15)
        self.fg = Swatch(self, "Foreground for new text", 0, 0)
        self.fg.set_color("#ffffff")
        self.fg.clicked.connect(lambda: self.choose(False))
        self.bg.clicked.connect(lambda: self.choose(True))
        self.dropper = Dropper(w, self.apply)
        self.eye = Action("Eyedropper")
        self.eye.setToolTip(
            "Sample in SpinShow • Left for text, right for background • Esc cancels"
        )
        self.eye.clicked.connect(self.dropper.start)
        bar.addWidget(self.eye)
        bar.addWidget(self)
        self.swap = Action("Swap foreground and background")
        self.swap.clicked.connect(self.exchange)
        self.swap.setParent(self)
        self.swap.setFixedSize(15, 15)
        self.swap.move(21, 0)
        self.swap.setIconSize(QSize(14, 14))
        self.swap.setStyleSheet(
            "QPushButton { border: none; background: transparent; border-radius: 3px; }"
            "QPushButton:hover, QPushButton:focus { background: #405973; }"
        )

    def choose(self, background):
        value = self.bg.color if background else self.fg.color
        c = QColorDialog.getColor(
            QColor("black" if value == "clear" else value),
            self,
            "Background" if background else "Text foreground",
        )
        if c.isValid():
            self.apply(c.name(), background)

    def apply(self, value, background=False):
        if self.w.live or self.w.sending:
            return
        if background:
            if self.w.items.currentItem():
                self.w.set_padding(value)
            else:
                self.w.padding = value
                self.w.keys.changed()
                self.w.sync()
                self.w.preview()
        else:
            self.fg.set_color(value)
        self.w.status.setText(
            ("Background • " if background else "New text • ") + value
        )

    def exchange(self):
        if self.w.live or self.w.sending:
            return
        front, back = self.fg.color, self.w.color()
        self.apply(front, True)
        self.apply(back)
