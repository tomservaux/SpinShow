"""Desktop menus for the editor and its existing keyboard commands."""

from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QKeyEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QMenuBar,
    QTextBrowser,
    QVBoxLayout,
)
from updates import REPO, VERSION

PROJECT = f"https://github.com/{REPO}"


def open_project_page():
    QDesktopServices.openUrl(QUrl(PROJECT))


class About(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("About SpinShow")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)
        layout.addWidget(QLabel(f"<h2>SpinShow {VERSION}</h2>© 2026 Creatorpult Games"))
        links = QLabel(
            f'<a href="{PROJECT}" style="color:#72dbcd">GitHub repository</a>'
            ' &nbsp; · &nbsp; <a href="updates" style="color:#72dbcd">Check for Updates…</a>'
        )
        links.setTextInteractionFlags(Qt.TextBrowserInteraction)
        links.linkActivated.connect(self.follow)
        layout.addWidget(links)
        layout.addWidget(
            QLabel("GNU General Public License version 3 only (GPL-3.0-only)")
        )
        license_text = QTextBrowser()
        license_text.setMinimumSize(420, 200)
        try:
            license_text.setPlainText(
                Path(__file__).with_name("LICENSE").read_text("utf-8")
            )
        except OSError:
            license_text.setOpenExternalLinks(True)
            license_text.setHtml(
                f'<a href="{PROJECT}/blob/main/LICENSE">Read the full license</a>'
            )
        layout.addWidget(license_text)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(570, 440)

    def follow(self, link):
        if link == "updates":
            self.accept()
            self.parent().settings_dialog(check=True)
        elif link == PROJECT:
            open_project_page()


class Menus(QMenuBar):
    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.setNativeMenuBar(False)
        self.setStyleSheet("""
            QMenuBar {background:#11171f; spacing:1px;}
            QMenuBar::item {padding:3px 8px; background:transparent;}
            QMenuBar::item:selected {background:#245550; border-radius:3px;}
        """)

        def entry(menu, label, fn, enabled=None):
            action = menu.addAction(label)
            action.triggered.connect(lambda: fn())
            if enabled:
                menu.aboutToShow.connect(lambda: action.setEnabled(bool(enabled())))
            return action

        def editable():
            return not (
                w.live or w.sending or w.scrub_track or w.strip.action or w.view.drag
            )

        def populated():
            return editable() and w.items.count()

        file = self.addMenu("&File")
        entry(file, "&New Show\tCtrl+N", w.new_show, editable)
        entry(file, "&Open Show…\tCtrl+O", w.open_project, editable)
        entry(
            file,
            "&Save Show\tCtrl+S",
            lambda: w.save_project(w.keys.saved_path),
            editable,
        )
        entry(file, "Save Show &As…\tCtrl+Shift+S", lambda: w.save_project(), editable)
        file.addSeparator()
        entry(file, "&Import Media…\tCtrl+I", w.add, editable)
        entry(file, "Add &Text…\tCtrl+T", w.lettering, editable)
        entry(file, "&Export Playlist…\tCtrl+E", w.export, populated)
        file.addSeparator()
        entry(file, "Show Settin&gs…", w.show_settings, editable)
        entry(file, "&Quit", w.close).setShortcut("Ctrl+Q")

        edit = self.addMenu("&Edit")
        for label, key in [
            ("&Undo", "Ctrl+Z"),
            ("&Redo", "Ctrl+Y"),
            (None, None),
            ("Cu&t", "Ctrl+X"),
            ("&Copy", "Ctrl+C"),
            ("&Paste", "Ctrl+V"),
            ("&Duplicate", "Ctrl+D"),
            ("Rena&me", "F2"),
            ("De&lete", "Del"),
            (None, None),
            ("Select &All", "Ctrl+A"),
            ("&Group Layers", "Ctrl+G"),
            ("U&ngroup Layers", "Ctrl+U"),
        ]:
            if not label:
                edit.addSeparator()
            else:
                entry(
                    edit,
                    f"{label}\t{key}",
                    lambda key=key: self.edit_key(key),
                    editable,
                )
        edit.addSeparator()
        entry(
            edit, "&Settings…\tCtrl+,", w.settings_dialog, lambda: not w.target_busy()
        )

        view = self.addMenu("&View")
        for name, page in w.docks.pages.items():
            entry(view, name, lambda page=page: self.show_panel(page))
        view.addSeparator()
        entry(view, "Reset Panel &Sizes", w.docks.reset_sizes)
        entry(view, "&Full Size Preview", w.full, populated)

        playback = self.addMenu("&Playback")
        entry(playback, "&Play / Pause\tSpace", w.primary.click, w.primary.isEnabled)
        entry(playback, "&Stop\tEsc", w.stop_button.click, w.stop_button.isEnabled)
        playback.addSeparator()
        entry(playback, "&Test Live", w.test_button.click, w.test_button.isEnabled)

        help_menu = self.addMenu("&Help")
        entry(
            help_menu,
            "&User Guide",
            lambda: QDesktopServices.openUrl(
                QUrl(PROJECT + "/blob/main/docs/GUIDE.md")
            ),
        )
        entry(help_menu, "&Keyboard Shortcuts\tF1", w.keys.help)
        entry(help_menu, "&GitHub Repository", open_project_page)
        entry(
            help_menu,
            "&Check for Updates…",
            lambda: w.settings_dialog(check=True),
            lambda: not w.target_busy(),
        )
        help_menu.addSeparator()
        entry(help_menu, "&About SpinShow…", self.about)

    def about(self):
        dialog = About(self.w)
        dialog.exec()
        dialog.deleteLater()

    def show_panel(self, page):
        for tabs in self.w.docks.groups:
            if tabs.indexOf(page) >= 0:
                tabs.setCurrentWidget(page)
                break

    def edit_key(self, key):
        # Let the menu close and restore focus before dispatching the command.
        def dispatch():
            w = self.w
            focus = w.focusWidget()
            if isinstance(focus, QLineEdit):
                if key not in (
                    "Ctrl+X",
                    "Ctrl+C",
                    "Ctrl+V",
                    "Ctrl+A",
                    "Ctrl+Z",
                    "Ctrl+Y",
                    "Del",
                ):
                    return
            elif focus not in (w.strip, w.view, w.items, w.tree):
                focus = w.tree
            combo = QKeySequence(key)[0]
            QApplication.sendEvent(
                focus,
                QKeyEvent(QEvent.KeyPress, combo.key(), combo.keyboardModifiers()),
            )

        QTimer.singleShot(0, self, dispatch)
