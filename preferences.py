"""Local settings. NetworkManager remains responsible for Wi-Fi passwords."""

from copy import deepcopy
from PySide6.QtWidgets import (
    QDialog,
    QInputDialog,
    QCheckBox,
    QLineEdit,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QComboBox,
    QLabel,
    QMessageBox,
    QListWidget,
    QTabWidget,
    QWidget,
    QColorDialog,
)
from PySide6.QtGui import QColor, QShortcut
from PySide6.QtCore import Qt
from icons import Action
from numeric import Seconds, WholeNumber

from network import nm, WINDOWS


def button(layout, title, fn):
    b = Action(title)
    b.setAutoDefault(False)
    b.clicked.connect(lambda: fn())
    layout.addWidget(b)
    return b


def request_name(parent, profiles, index):
    if index < 0:
        return
    old = profiles[index]["name"]
    name, ok = QInputDialog.getText(parent, "Rename display", "Display name", text=old)
    name = name.strip()
    if not ok or name == old:
        return
    if not 1 <= len(name) <= 32 or any(
        i != index and p["name"].casefold() == name.casefold()
        for i, p in enumerate(profiles)
    ):
        QMessageBox.warning(parent, "Display", "Use a unique name of 1 to 32 characters.")
        return
    return name


def controls(layout, save, cancel):
    row = QHBoxLayout()
    row.addStretch()
    button(row, "Cancel", cancel)
    button(row, "Apply settings", save).setObjectName("primary")
    layout.addLayout(row)


def networks():
    for row in nm(
        "-t", "-e", "no", "-f", "UUID,TYPE,NAME", "connection", "show"
    ).splitlines():
        uid, kind, name = row.split(":", 2)
        if kind == "802-11-wireless":
            yield uid, name


class EditDisplay(QDialog):
    def __init__(self, parent, old):
        super().__init__(parent)
        self.setWindowTitle("Edit display" if old else "Add display")
        self.old = old
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.name = QLineEdit(old["name"] if old else "")
        self.name.setMaxLength(32)
        form.addRow("Display name", self.name)
        self.wifi = QComboBox()
        if WINDOWS:
            self.wifi.setEditable(True)
            self.wifi.setEditText(old["ssid"] if old else "")
            form.addRow("Wi-Fi label", self.wifi)
            layout.addWidget(
                QLabel("Join the fan Wi-Fi manually in Windows before connecting.")
            )
            controls(layout, self.accept, self.reject)
            return
        self.wifi.addItem("Choose saved Wi-Fi…", None)
        try:
            for uid, name in networks():
                self.wifi.addItem(name, uid)
        except (OSError, RuntimeError, ValueError) as e:
            layout.addWidget(QLabel(str(e)))
        if old:
            if self.wifi.findData(old["wifi"]) < 0:
                self.wifi.addItem(old["ssid"], old["wifi"])
            self.wifi.setCurrentIndex(self.wifi.findData(old["wifi"]))
        form.addRow("MS52 Wi-Fi", self.wifi)
        layout.addWidget(
            QLabel(
                "Save the fan’s Wi-Fi in KDE first. Confirm its ID on first connection."
            )
        )
        controls(layout, self.accept, self.reject)

    def accept(self):
        name = self.name.text().strip()
        uid = self.wifi.currentData()
        if WINDOWS:
            from uuid import uuid5, NAMESPACE_URL

            ssid = self.wifi.currentText().strip()
            uid = str(uuid5(NAMESPACE_URL, "spinshow:" + ssid)) if ssid else None
        if not name or not uid:
            return QMessageBox.warning(
                self, "Display", "Enter a name and select saved Wi-Fi."
            )
        for p in self.parent().data["displays"]:
            if p is not self.old and (
                p["wifi"] == uid or p["name"].casefold() == name.casefold()
            ):
                QMessageBox.warning(
                    self, "Display", "Use a unique name and Wi-Fi profile."
                )
                return
        if self.old and uid == self.old["wifi"]:
            self.result_data = dict(self.old, name=name)
        elif WINDOWS:
            self.result_data = dict(name=name, wifi=uid, ssid=ssid, serial="")
        else:
            try:
                ssid = nm(
                    "-e",
                    "no",
                    "-g",
                    "802-11-wireless.ssid",
                    "connection",
                    "show",
                    "uuid",
                    uid,
                )
            except (RuntimeError, OSError) as e:
                QMessageBox.warning(self, "Wi-Fi", str(e))
                return
            self.result_data = dict(name=name, wifi=uid, ssid=ssid, serial="")
        super().accept()


class Preferences(QDialog):
    def __init__(self, parent, data, locked):
        super().__init__(parent)
        self.setWindowTitle("SpinShow settings")
        self.setMinimumWidth(460)
        self.data = deepcopy(data)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        devices = QWidget()
        tabs.addTab(devices, "Displays")
        col = QVBoxLayout(devices)
        self.locked = locked
        self.default = QComboBox()
        self.default.setAccessibleName("Default display")
        col.addWidget(QLabel("Default display at startup"))
        col.addWidget(self.default)
        self.default.currentIndexChanged.connect(self.set_default)
        col.addWidget(
            QLabel(
                "Restore Wi-Fi before changing the connected network."
                if locked
                else "Choose the active display in the main toolbar."
            )
        )
        self.list = QListWidget()
        col.addWidget(self.list)
        row = QHBoxLayout()
        col.addLayout(row)
        button(row, "Add display", lambda: self.edit(True))
        button(row, "Rename display", self.rename).setToolTip("Rename display • F2")
        shortcut = QShortcut("F2", self.list)
        shortcut.setContext(Qt.WidgetShortcut)
        shortcut.activated.connect(self.rename)
        button(row, "Edit display", self.edit)
        button(row, "Remove display", self.remove)
        row.addStretch()
        self.list.itemDoubleClicked.connect(lambda *_: self.edit())
        self.reload()

        def tab(title, description):
            panel = QWidget()
            tabs.addTab(panel, title)
            form = QFormLayout(panel)
            form.addRow(QLabel(description))
            return form

        def seconds(form, name, value, lo=0, hi=3600):
            box = Seconds()
            box.setRange(lo, hi)
            box.setSingleStep(0.25)
            box.setSuffix(" s")
            box.setValue(value)
            form.addRow(name, box)
            return box

        warnings = tab(
            "Warnings", "Unchecked actions require two clicks on the same trash icon."
        )
        self.warnings = {}
        for scope in ("preview", "live"):
            check = QCheckBox(f"Warn before clearing {scope.title()}")
            check.setChecked(data.get("arm_" + scope) is not True)
            warnings.addRow(check)
            self.warnings[scope] = check
        show = tab(
            "Show defaults", "Applies to new shows. Existing shows keep their settings."
        )
        self.mode = QComboBox()
        self.mode.addItems(
            [parent.mode.itemText(i) for i in range(parent.mode.count())]
        )
        self.mode.setCurrentIndex(data["fit"])
        show.addRow("Framing", self.mode)
        self.snap = seconds(show, "Snap interval", data["snap"])
        row = QHBoxLayout()
        self.padding = QLabel(data["padding"])
        row.addWidget(self.padding)
        button(row, "Padding", self.pick)
        button(row, "Clear", lambda: self.padding.setText("clear"))
        show.addRow("Padding", row)
        clips = tab("Clip defaults", "Applies when adding media, text or stored clips.")
        self.timing = [
            seconds(clips, name, value, 0 if i else 0.15, 30 if i else 3600)
            for i, (name, value) in enumerate(
                zip(
                    ["Duration", "Fade in", "Fade out", "Crossfade to next"],
                    data["timing"],
                )
            )
        ]
        history = tab(
            "History",
            "Undo steps per clip and for the whole show. History clears when a show opens.",
        )
        self.history_size = WholeNumber()
        self.history_size.setRange(1, 500)
        self.history_size.setValue(data.get("history_size", 60))
        history.addRow("History size", self.history_size)
        self.autosave_minutes = WholeNumber()
        self.autosave_minutes.setRange(1, 1440)
        self.autosave_minutes.setValue(data.get("autosave_minutes", 5))
        self.autosave_minutes.setToolTip("Save the timeline working copy every 1–1440 minutes while editing")
        history.addRow("Timeline autosave (minutes)", self.autosave_minutes)
        from updates import UpdatePanel

        self.updates = UpdatePanel(self)
        self.updates.automatic.setChecked(data.get("startup_updates") is True)
        tabs.addTab(self.updates, "Updates")
        self.tabs = tabs
        controls(layout, self.accept, self.reject)

    def pick(self):
        c = QColorDialog.getColor(
            QColor(self.padding.text())
            if self.padding.text() != "clear"
            else QColor("black"),
            self,
        )
        if c.isValid():
            self.padding.setText(c.name())

    def set_default(self):
        self.data["default"] = self.default.currentData()

    def reload(self):
        self.default.blockSignals(True)
        self.default.clear()
        for p in self.data["displays"]:
            self.default.addItem(p["name"], p["wifi"])
        self.default.setCurrentIndex(self.default.findData(self.data["default"]))
        self.default.blockSignals(False)
        self.list.clear()
        for p in self.data["displays"]:
            self.list.addItem(
                f"{p['name']}   ·   {p['ssid']}   ·   {p['serial'] or 'Unpaired'}"
            )
            if p["wifi"] == self.data["active"]:
                self.list.setCurrentRow(self.list.count() - 1)

    def rename(self):
        i = self.list.currentRow()
        profiles = self.data["displays"]
        name = request_name(self, profiles, i)
        if name:
            profiles[i]["name"] = name
            self.reload()
            self.list.setCurrentRow(i)

    def edit(self, add=False):
        i = self.list.currentRow()
        if not add and i < 0:
            return
        profiles = self.data["displays"]
        old = None if add else profiles[i]
        dlg = EditDisplay(self, old)
        if self.locked and old and old["wifi"] == self.data["active"]:
            dlg.wifi.setEnabled(False)
        if dlg.exec():
            new = dlg.result_data
            if add:
                profiles.append(new)
            else:
                profiles[i] = new
            if not self.data["active"] or old and old["wifi"] == self.data["active"]:
                self.data["active"] = new["wifi"]
            if not self.data["default"] or old and old["wifi"] == self.data["default"]:
                self.data["default"] = new["wifi"]
            self.reload()
            self.list.setCurrentRow(len(profiles) - 1 if add else i)
        dlg.deleteLater()

    def remove(self):
        i = self.list.currentRow()
        if i < 0:
            return
        profiles = self.data["displays"]
        if self.locked and profiles[i]["wifi"] == self.data["active"]:
            QMessageBox.information(
                self, "Connected display", "Restore Wi-Fi before removing this display."
            )
            return
        if (
            QMessageBox.question(
                self,
                "Remove display",
                "Remove this profile? Files and Wi-Fi settings will be kept.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            removed = profiles.pop(i)["wifi"]
            if removed == self.data["default"]:
                self.data["default"] = profiles[0]["wifi"] if profiles else None
            if removed == self.data["active"]:
                self.data["active"] = self.data["default"]
            self.reload()

    def accept(self):
        for scope, check in self.warnings.items():
            self.data["arm_" + scope] = not check.isChecked()
        self.data.update(
            startup_updates=self.updates.automatic.isChecked(),
            history_size=self.history_size.value(),
            autosave_minutes=self.autosave_minutes.value(),
            fit=self.mode.currentIndex(),
            snap=self.snap.value(),
            padding=self.padding.text(),
            timing=[b.value() for b in self.timing],
        )
        super().accept()


class ShowSettings(QDialog):
    """Defaults saved with this project, independent of application settings."""

    def __init__(self, w):
        super().__init__(w)
        self.setWindowTitle("Show settings")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.fit = QComboBox()
        self.fit.addItems([w.mode.itemText(i) for i in range(w.mode.count())])
        self.fit.setCurrentIndex(w.mode.currentIndex())
        form.addRow("Show framing", self.fit)
        self.background = QLabel(w.padding)
        bar = QHBoxLayout()
        bar.addWidget(self.background)
        button(bar, "Padding", self.pick)
        button(bar, "Clear", lambda: self.background.setText("clear"))
        form.addRow("Default background", bar)
        form.addRow(QLabel("Clips with their own background keep it."))

        def number(label, x, lo=0, hi=3600):
            field = Seconds()
            field.setRange(lo, hi)
            field.setValue(x)
            field.setSuffix(" s")
            form.addRow(label, field)
            return field

        self.snap = number("Snap interval", w.snap.value())
        form.addRow(QLabel("Timing for new clips"))
        self.timing = [
            number(label, x, 0.15 if i == 0 else 0, 3600 if i == 0 else 30)
            for i, (label, x) in enumerate(
                zip(("Duration", "Fade in", "Fade out", "Crossfade"), w.show_timing)
            )
        ]
        controls(layout, self.accept, self.reject)

    def pick(self):
        color = QColorDialog.getColor(
            QColor(
                self.background.text() if self.background.text() != "clear" else "black"
            ),
            self,
            "Default background",
        )
        if color.isValid():
            self.background.setText(color.name())
