"""Scope a two-click confirmation to one unchanged show and one trash icon."""

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QApplication, QCheckBox, QMessageBox
from icons import icon


class ClearGuard(QObject):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.armed = None

    def cancel(self):
        if self.armed is None:
            return
        QApplication.instance().removeEventFilter(self)
        button = self.armed
        self.armed = None
        self.snapshot = None
        button.setStyleSheet("")
        button.setText(button.property("command"))

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            # Qt first sends the press to the top-level window, then its widget.
            if obj is self.studio.windowHandle():
                obj = self.studio.childAt(event.position().toPoint())
            if obj is not self.armed or event.button() != Qt.LeftButton:
                self.cancel()
        elif kind == QEvent.KeyPress:
            if event.key() == Qt.Key_Escape:
                self.cancel()
                return True
            if obj is not self.armed or event.key() != Qt.Key_Space:
                self.cancel()
        elif (
            kind == QEvent.ApplicationDeactivate
            or (kind in (QEvent.WindowDeactivate, QEvent.Hide) and obj is self.studio)
            or (kind in (QEvent.EnabledChange, QEvent.Hide) and obj is self.armed)
        ):
            self.cancel()
        return False

    def activate(self, button, scope, snapshot):
        ready = self.armed is button and self.snapshot == snapshot
        self.cancel()
        if self.studio.config.get("arm_" + scope) is not True or ready:
            return True
        self.armed = button
        self.snapshot = snapshot
        button.setStyleSheet(
            "QPushButton {background:#67262e;border:1px solid #fa5961;}"
        )
        button.setIcon(icon("Remove", "#ff7379"))
        text = f"Click again to clear {scope.title()} • Click elsewhere to cancel"
        button.setToolTip(text)
        button.setAccessibleName(text)
        QApplication.instance().installEventFilter(self)
        return False

    def confirm(self, box, yes, scope=None):
        check = None
        if scope:
            check = QCheckBox("Do not show this again")
            check.setToolTip(
                "Next time, click the same trash icon twice. Click elsewhere to cancel."
            )
            box.setCheckBox(check)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        accepted = box.clickedButton() == yes
        if accepted and check and check.isChecked():
            self.studio.save_config({**self.studio.config, "arm_" + scope: True})
        box.deleteLater()
        return accepted
