from scrub import render_frame
from docking import Docks
from history import HistoryPanel
from libraries import Browser
from packages import write_package, load_saved, validate
from layers import LAYER_NAMES, LayerPanel, LAYERS, rows, BACKGROUND
from composition import extra_rows, sequence_item, sources, background
from clear_guard import ClearGuard
import time
from motion_dialog import MotionDialog
from clip_transform import valid_timing
from showstore import ShowStore, safe_name
from handles import ImageView, read_image
from PySide6.QtCore import QProcess, QRectF
from PySide6.QtGui import QImage
from icons import Action, icon
import json, tempfile, sys, subprocess, signal, select
from network import CACHE, WINDOWS, ManualSession
from preferences import Preferences, ShowSettings
from shortcuts import EditorKeys
from profiles import settings, selected, on_display
from display import identify, clear_show
from library import reference, ref_key
from library import Library, write_json
from pathlib import Path
from PySide6.QtCore import Qt, QThread, QUrl, QTimer
from PySide6.QtGui import QDesktopServices, QPainter, QColor, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QProgressBar,
    QLineEdit,
    QMenu,
    QColorDialog,
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QFrame,
    QLabel,
    QPushButton,
    QListWidget,
    QFileDialog,
    QComboBox,
    QAbstractItemView,
)
from timeline import Strip, build
from numeric import Seconds
from PySide6.QtWidgets import QCheckBox
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
from publication import (
    live_backup,
    save_live_backup,
    stored_cues,
    publish_show,
    active_publication,
)
from graphics import Lettering
from picker import Picker
from display import follow_playback, playlist, live_show
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QScrollArea, QMessageBox
import threading


def clock_text(seconds):
    minutes, tenths = divmod(round(seconds * 10), 600)
    return f"{minutes:02}:{tenths // 10:02}.{tenths % 10}"


class Job(QThread):
    def run(self):
        try:
            self.result = self.fn()
        except Exception as e:
            self.error = str(e)


class Studio(QWidget):
    advanced = Signal(float, int, int)
    reported = Signal(object, object, float)
    publishing = Signal(int, str)

    def __init__(self, shows=None):
        super().__init__()
        self.setWindowTitle("SpinShow")
        self.resize(1280, 860)
        self.busy = False
        self.online_job = False
        self.closing = False
        self.setAcceptDrops(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)

        def label(text, parent):
            l = QLabel(text)
            l.setWordWrap(True)
            l.setTextFormat(Qt.PlainText)
            parent.addWidget(l)
            return l

        def button(title, fn, parent):
            b = Action(title)
            b.clicked.connect(lambda: fn())
            parent.addWidget(b)
            return b

        def row(parent):
            r = QHBoxLayout()
            parent.addLayout(r)
            return r

        top = row(layout)
        label("SpinShow", top).setStyleSheet(
            "font-size:20px;font-weight:700;color:#f4f7fc"
        )
        self.title = QLineEdit()
        self.title.setPlaceholderText("Name your show")
        self.title.setMaxLength(72)
        top.addWidget(self.title, 1)
        self.shows = shows or Path.home() / "Videos" / "SpinShow" / "Shows"
        self.shows.mkdir(parents=True, exist_ok=True)
        self.config_path = self.shows.parent / "settings.json"
        self.config = settings(self.config_path)
        self.profile = selected(self.config)
        self.connecting = False
        self.library = self.display_library()
        self.match_paths = []
        self.padding = "clear"
        self.show_timing = self.config["timing"].copy()

        button(
            "Cached Clips",
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(self.library.clips))
            ),
            top,
        )
        button("New show", self.new_show, top)
        button("Load Show", self.open_project, top)
        button("Save Show", lambda: self.save_project(self.keys.saved_path), top)
        button("Show settings", self.show_settings, top)
        button("Keyboard shortcuts", lambda: self.keys.help(), top)
        self.selector = QComboBox()
        self.selector.setAccessibleName("Active display")
        self.selector.setPlaceholderText("No display")
        self.selector.setFixedWidth(184)
        top.addWidget(self.selector)
        from updates import StartupNotice

        self.update_notice = StartupNotice(self)
        top.addWidget(self.update_notice)
        self.update_notice.start(self.config.get("startup_updates") is True)
        self.top_settings = button("Settings", self.settings_dialog, top)
        self.top_settings.setToolTip("Settings • Displays and defaults • Ctrl+,")
        self.selector.activated.connect(self.choose_target)
        group = row(layout)
        group.setSpacing(10)
        self.docks = Docks(self)
        self.tabs = self.docks.groups[0]
        group.addWidget(self.docks.panels[0], 3)
        preview_page = QWidget()
        self.tabs.addTab(preview_page, "Preview")
        left = QVBoxLayout(preview_page)
        left.setContentsMargins(0, 3, 0, 0)
        right = QVBoxLayout()
        group.addLayout(right, 9)
        group.addWidget(self.docks.panels[1], 3)
        toolbar = QVBoxLayout()
        toolbar.setSpacing(5)
        group.addLayout(toolbar)

        def divider():
            line = QFrame()
            line.setFixedHeight(1)
            line.setStyleSheet("background:#344455")
            toolbar.addSpacing(3)
            toolbar.addWidget(line)
            toolbar.addSpacing(3)

        self.edit_button = button("Edit layer", self.edit_current, toolbar)
        self.animate_button = button("Clip animation", self.animate_clip, toolbar)
        self.animate_button.setToolTip("Animation effects for the selected layer")
        self.background_button = button(
            "Remove image background", lambda: self.layers.cutout(), toolbar
        )
        self.center_button = button(
            "Center layer", lambda: self.layers.reset_pose(True), toolbar
        )
        self.reset_button = button(
            "Reset transform", lambda: self.layers.reset_pose(False), toolbar
        )
        divider()
        self.media_layer = button(
            "Add media layer", lambda: self.layers.add_media(), toolbar
        )
        self.text_layer = button("Add text layer", lambda: self.layers.text(), toolbar)
        divider()
        self.save_clip_button = button(
            "Save clip", lambda: self.clip_library.save(), toolbar
        )
        self.duplicate_button = button(
            "Duplicate clip", lambda: self.keys.paste(True), toolbar
        )
        self.delete_button = button("Remove", self.remove, toolbar)
        self.delete_button.setToolTip(
            "Delete the entire Preview clip and its layers • Delete"
        )
        from colors import Palette

        divider()
        self.swatches = Palette(self, toolbar)
        toolbar.addStretch()
        self.settings_button = button("Settings", self.settings_dialog, toolbar)
        heading = row(left)
        self.show_heading = label("YOUR SHOW", heading)
        heading.addStretch()
        self.clear_preview = button(
            "Clear Preview", self.request_preview_clear, heading
        )
        self.clear_preview.setFixedSize(27, 23)
        self.show_heading.setObjectName("previewTitle")
        self.show_heading.setWordWrap(False)
        self.items = QListWidget()
        self.items.setDragDropMode(QAbstractItemView.InternalMove)
        left.addWidget(self.items)
        transfers = QWidget()
        r = QHBoxLayout(transfers)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(4)
        button("Add media", self.add, r)
        button("Text graphic", self.lettering, r)
        button("GIFs", self.gifs, r)
        button("Export silent MP4", self.export, r)
        r.addStretch()
        self.mode = QComboBox()
        self.mode.addItems(["Fit inside circle", "Use full width"])
        self.mode.setToolTip("Framing for this show")
        choices = row(left)
        choices.addWidget(self.mode)
        button("Link original", self.link_clip, choices)
        self.pad_button = button("Padding • Clear", self.choose_padding, choices)
        self.clear_bg = button("Clear", lambda: self.set_padding("clear"), choices)
        self.clear_bg.setToolTip("Clear background for this clip")
        self.inherit_bg = button(
            "Inherit background", lambda: self.set_padding(None), choices
        )

        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.items.setTextElideMode(Qt.ElideMiddle)
        self.view = ImageView(self)
        self.view.setStyleSheet("background:#0c1119;border-radius:8px;color:#a8b9c9")
        from PySide6.QtWidgets import QSizePolicy

        self.view.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setMinimumSize(270, 270)
        self.view.setWordWrap(True)
        right.addWidget(self.view, 1)
        preview_bar = row(right)
        preview_bar.addStretch()
        pane = QVBoxLayout()

        heading = row(pane)
        self.live_title = label("", heading)
        heading.addStretch()
        self.clear_live = button("Clear show", self.request_clear, heading)
        self.clear_live.setFixedSize(27, 23)
        self.trash = ClearGuard(self)
        self.live_title.setObjectName("liveTitle")
        self.remote = QListWidget()
        self.remote.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.remote.setTextElideMode(Qt.ElideMiddle)
        self.remote.setFocusPolicy(Qt.NoFocus)
        self.remote.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.remote.setToolTip(
            "Copy to Preview to edit. The Live trash icon clears the entire display."
        )
        pane.addWidget(self.remote)
        self.entries = []
        self.connected = False
        r = transfers.layout()
        self.load_playlist = button("Copy playlist from MS52", self.open_playlist, r)
        self.load_playlist.setEnabled(False)
        self.load_playlist.setAccessibleName("Copy to Preview")
        self.load_playlist.setFixedSize(38, 36)
        self.copy_up = button("Publish", self.publish, r)
        self.copy_up.setObjectName("publish")
        self.copy_up.setFixedSize(68, 36)

        self.layers = LayerPanel(self, self.tabs, pane)
        self.history_panel = HistoryPanel(self)
        self.tabs.addTab(self.history_panel, "History")
        self.clip_library = Browser(self, True)
        self.show_library = Browser(self, False)
        self.tabs.addTab(self.clip_library, "Clip Library")
        self.tabs.addTab(self.show_library, "Show Library")
        self.docks.setup(transfers)
        self.clear_live.setEnabled(False)
        self.fanstrip = Strip(True)
        self.fanstrip.setToolTip("Live is read-only • Copy to Preview to edit")
        self.strip = Strip()
        self.strip.resolve = self.library.local_source
        for target in (self.strip, self.items, self.view):
            target.setContextMenuPolicy(Qt.CustomContextMenu)
            target.customContextMenuRequested.connect(
                lambda pos, target=target: self.clip_menu(target, pos)
            )
        self.scrub_track = None
        self.scrub_job = None
        self.scrub_pending = None
        self.scrub_token = 0
        self.strip.scrubStarted.connect(lambda: self.begin_scrub(self.strip))
        self.strip.scrubEnded.connect(self.end_scrub)
        self.strip.seek.connect(self.seek)
        self.strip.moved.connect(self.reorder)
        self.strip.resized.connect(self.trim)
        self.strip.inserted.connect(self.drop_show)
        for strip in [self.fanstrip, self.strip]:
            panel = QFrame()
            panel.setObjectName("livePanel" if strip.remote else "previewPanel")
            layout.addWidget(panel)
            column = QVBoxLayout(panel)
            column.setContentsMargins(6, 1, 5, 2)
            column.setSpacing(0)
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setWidget(strip)
            area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            area.setFrameShape(QScrollArea.NoFrame)

            def compact_track(_, maximum, panel=panel, area=area, strip=strip):
                height = strip.height() + (11 if maximum > 0 else 0)
                area.setFixedHeight(height)
                panel.setFixedHeight(height + (26 if strip.remote else 30))

            area.horizontalScrollBar().rangeChanged.connect(compact_track)
            compact_track(0, 0)
            column.addWidget(area)
            strip.scroll = area
            footer = row(column)
            footer.setSpacing(5)
            if strip.remote:
                label("LIVE", footer).setObjectName("liveTitle")
                self.fan_header = label("MS52", footer)
                self.live_summary = label("Offline   •   No playlist", footer)
                self.live_summary.setObjectName("liveStatus")
                self.play_state = label("Select or drag a clip", footer)
                detail = self.play_state
            else:
                label("PREVIEW", footer).setObjectName("previewTitle")
                self.preview_name = label("Untitled show", footer)
                self.title.textChanged.connect(self.panel_name)
                self.counter = label("", footer)
                self.counter.setObjectName("previewStatus")
                self.status = label("Ready", footer)
                self.status.setObjectName("previewStatus")
                detail = self.status
            for j in range(footer.count()):
                widget = footer.itemAt(j).widget()
                if isinstance(widget, QLabel):
                    widget.setWordWrap(False)
                    widget.setFixedHeight(19)
                elif isinstance(widget, QPushButton):
                    widget.setFixedSize(27, 23)
            detail.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            detail.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            footer.setStretch(3, 1)
        self.live = False
        self.monitor = None
        self.watch_stop = None
        self.last_report = None
        self.reported.connect(self.report_playback)
        self.fan_clock = QTimer(self)
        self.fan_clock.setInterval(80)
        self.fan_clock.timeout.connect(self.estimate_position)
        self.stop_event = threading.Event()
        self.pending_cue = None

        self.advanced.connect(self.advance)
        self.generation = 0
        self.tmp = tempfile.TemporaryDirectory()
        self.stream = None
        self.player = QMediaPlayer(self)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self.video)
        self.player.positionChanged.connect(
            lambda ms: None if self.live else self.position(ms)
        )
        self.player.errorOccurred.connect(
            lambda *_: self.status.setText(self.player.errorString())
        )
        self.compiled = None
        self.timing = []
        r = row(layout)
        for title in ["Duration", "Fade in", "Fade out", "Crossfade to next"]:
            label(title, r).setWordWrap(False)
            b = Seconds()
            b.setDecimals(2)
            b.setSingleStep(0.25)
            b.setSuffix(" s")
            b.setRange(0.15 if not self.timing else 0, 3600 if not self.timing else 30)
            b.valueChanged.connect(self.changed)
            r.addWidget(b)
            self.timing.append(b)
        label("Snap (s)", r).setWordWrap(False)
        self.snap = Seconds()
        self.snap.setDecimals(2)
        self.snap.setRange(0, 3600)
        self.snap.setSingleStep(0.25)
        self.snap.setToolTip(
            "0 turns snapping off. Drag clips or either edge to snap by this interval."
        )
        self.snap.valueChanged.connect(self.set_snap)
        r.addWidget(self.snap)
        bar = preview_bar
        self.paused = False
        self.primary = button("Play", self.toggle_play, bar)
        self.primary.setObjectName("primary")
        self.stop_button = button("Stop", self.stop, bar)
        self.test_button = button("Test Live", self.begin_live, bar)
        self.player.playbackStateChanged.connect(self.play_label)
        self.player.playingChanged.connect(self.play_label)
        button("Full size • 672 × 672", self.full, bar)
        bar.addStretch()
        r = row(layout)
        self.toggle = button("Connect to fan", self.toggle_network, r)
        button("Refresh display", self.refresh, r)
        self.auto = QCheckBox("Connect to default at startup")
        r.addWidget(self.auto)
        self.auto.setChecked(not (CACHE / "offline").exists())
        self.auto.toggled.connect(self.preference)
        r.addStretch()
        self.publish_bar = QProgressBar()
        self.publish_bar.setAccessibleName("Display operation progress")
        self.publish_bar.setFixedSize(235, 12)
        self.publish_bar.setTextVisible(False)
        self.publish_bar.hide()
        self.publish_timeout = QTimer(self)
        self.publish_timeout.setSingleShot(True)
        self.publish_timeout.timeout.connect(self.publish_bar.hide)
        self.publishing.connect(self.publish_progress)
        self.device = label("Offline editor • Wi-Fi unchanged", r)
        self.device.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.device.setFixedHeight(22)
        self.device.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.device.setWordWrap(False)
        r.setStretch(r.count() - 1, 1)
        r.addWidget(self.publish_bar)
        self.guard = None
        self.sending = False
        QApplication.instance().aboutToQuit.connect(self.leave)
        self.items.currentRowChanged.connect(self.selected)
        self.items.model().rowsMoved.connect(self.sync)
        self.mode.currentIndexChanged.connect(self.sync)
        self.sync()
        self.items.currentRowChanged.connect(self.preview)
        self.mode.currentIndexChanged.connect(self.preview)
        self.setStyleSheet(
            Path(__file__)
            .with_name("theme.qss")
            .read_text(encoding="utf-8")
            .replace("@assets", Path(__file__).resolve().parent.as_posix())
        )
        self.empty_preview()
        self.targets()
        self.store = ShowStore(self.shows)
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(750)
        self.save_timer.timeout.connect(self.save_working)
        self.title.textChanged.connect(self.schedule_save)
        self.snap.valueChanged.connect(self.schedule_save)
        self.items.currentRowChanged.connect(self.schedule_save)
        self.items.model().dataChanged.connect(self.schedule_save)
        self.keys = EditorKeys(self)
        previous = self.store.last()
        if previous:
            self.open_project(previous, restoring=True)
        else:
            self.defaults()

        if WINDOWS:
            self.auto.hide()
            self.device.setText("Join the fan Wi-Fi manually before connecting.")
        if (
            not WINDOWS
            and self.profile
            and self.auto.isChecked()
            and "--offline" not in sys.argv
        ):
            self.connect_fan()

    def new_show(self):
        if (
            self.items.count()
            and QMessageBox.question(
                self,
                "New show",
                "Start a new show? The current working copy will be kept.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        self.save_working()
        self.store = ShowStore(self.shows)
        self.title.clear()
        self.defaults()
        self.items.setFocus()

    def defaults(self):
        self.restore_timeline(dict(self.config, items=[]), -1)
        self.keys.reset()

    def populate_selector(self):
        self.selector.blockSignals(True)
        self.selector.clear()
        for p in self.config["displays"]:
            self.selector.addItem(p["name"], p["wifi"])
        self.selector.setCurrentIndex(self.selector.findData(self.config["active"]))
        self.selector.blockSignals(False)
        self.selector.setEnabled(bool(self.profile) and not self.connecting)
        self.selector.setToolTip(
            "Active display • "
            + (self.profile["ssid"] if self.profile else "Add a display in Settings")
        )
        self.live_title.setText("LIVE   /   " + self.display_name())

    def targets(self):
        self.populate_selector()
        self.fan_header.setText(self.display_name())
        self.play_state.setText("Offline")
        self.load_playlist.setEnabled(False)
        self.clear_live.setEnabled(False)
        self.connected = False
        self.fan_clock.stop()
        self.last_report = None
        self.fanstrip.tracking = False
        self.remote.clear()
        self.entries = []
        self.match_paths = []
        self.fanstrip.sources = []
        self.fanstrip.sync([], -1)
        self.live_stats()
        if self.profile and self.profile["serial"]:
            self.offline_cache()

    def display_name(self):
        return self.profile["name"] if self.profile else "No display"

    def display_library(self):
        return Library(
            self.shows,
            "MS52-" + self.profile["serial"]
            if self.profile and self.profile["serial"]
            else "Offline",
        )

    def target_busy(self):
        return (
            self.live
            or self.sending
            or self.online_job
            or self.busy
            or getattr(self, "importer", None)
            or self.connecting
            or not self.toggle.isEnabled()
        )

    def save_config(self, data):
        try:
            write_json(self.config_path, data)
        except OSError as e:
            QMessageBox.warning(self, "Settings", str(e))
            return False
        old = self.profile
        self.config = data
        if hasattr(self, "keys") and self.keys.limit != data.get("history_size", 60):
            self.keys.resize_history(data.get("history_size", 60))
        self.profile = selected(data)
        if (
            not old
            or not self.profile
            or (old["wifi"], old["serial"])
            != (self.profile["wifi"], self.profile["serial"])
        ):
            self.stop_monitor()
            self.library = self.display_library()
            self.strip.resolve = self.library.local_source
            self.targets()
            self.sync()
            self.preview()
        return True

    def choose_target(self, index):
        uid = self.selector.itemData(index)
        self.selector.setCurrentIndex(self.selector.findData(self.config["active"]))
        if not uid:
            return
        if self.target_busy():
            self.status.setText("Wait for the current operation to finish.")
            return
        if self.guard and self.guard.poll() is None:
            if uid != self.config["active"]:
                if self.save_config(dict(self.config, active=uid)):
                    try:
                        if WINDOWS:
                            self.refresh()
                            return
                        self.guard.stdin.write(
                            json.dumps([uid, self.profile["ssid"]]) + "\n"
                        )
                        self.guard.stdin.flush()
                        self.wait_network()
                    except (BrokenPipeError, OSError):
                        self.device.setText("Wi-Fi session ended. Connect again.")
            elif not self.connected:
                self.refresh()
            return
        if self.save_config(dict(self.config, active=uid)):
            self.connect_fan()

    def settings_dialog(self, *, review=False):
        if self.target_busy():
            self.status.setText("Wait for the current operation to finish.")
            return
        locked = self.guard and self.guard.poll() is None
        dlg = Preferences(self, self.config, bool(locked))
        if self.update_notice.release:
            dlg.updates.show_release(self.update_notice.release)
        if review:
            dlg.tabs.setCurrentWidget(dlg.updates)
        if dlg.exec() and self.save_config(dlg.data):
            if not self.config.get("startup_updates"):
                self.update_notice.clear_notice()
            self.populate_selector()
            if not self.items.count() and not self.title.text():
                self.defaults()
            self.status.setText("Settings saved")
            if isinstance(dlg.updates.ready, bytes):
                try:
                    self.store.save(self.project_data(), self.items.currentRow())
                except (OSError, ValueError, TypeError) as exc:
                    QMessageBox.warning(self, "Update canceled", f"Could not save the show • {exc}")
                else:
                    self.pending_update = dlg.updates.ready
                    self.close()
        dlg.deleteLater()

    def pair(self, serial):
        if any(p["serial"] == serial for p in self.config["displays"]):
            QMessageBox.warning(
                self, "Already paired", "This fan belongs to another saved profile."
            )
        elif (
            QMessageBox.question(
                self,
                "Pair MS52",
                f"Use fan {serial} on {self.profile['ssid']} as {self.display_name()}?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            displays = [
                dict(p, serial=serial) if p is self.profile else p
                for p in self.config["displays"]
            ]
            if self.save_config(dict(self.config, displays=displays)):
                self.refresh()
                return
        self.toggle_network()

    def schedule_save(self, *_):
        if hasattr(self, "save_timer") and not self.closing:
            self.save_timer.start()

    def save_working(self):
        self.save_timer.stop()
        try:
            self.store.save(self.project_data(), self.items.currentRow())
        except (OSError, ValueError, TypeError) as exc:
            self.status.setText(f"Autosave failed • {exc}")

    def show_settings(self):
        if self.live or self.sending:
            return
        dlg = ShowSettings(self)
        if dlg.exec():
            self.show_timing = [field.value() for field in dlg.timing]
            self.padding = dlg.background.text()
            self.snap.setValue(dlg.snap.value())
            self.mode.setCurrentIndex(dlg.fit.currentIndex())
            self.keys.changed()
            self.sync()
            self.preview()
        dlg.deleteLater()

    def choose_padding(self):
        color = QColorDialog.getColor(
            QColor("black" if self.color() == "clear" else self.color()),
            self,
            "Clip background",
        )
        if color.isValid():
            self.set_padding(color.name())

    def color(self):
        item = self.items.currentItem()
        color = (item.data(BACKGROUND) if item else None) or self.padding
        return color

    def update_background(self):
        self.swatches.bg.set_color(self.color())
        item = self.items.currentItem()
        value = item.data(BACKGROUND) if item else None
        self.pad_button.setText("Padding • " + (value or self.padding))
        self.pad_button.setToolTip(
            "Clip background • " + (value or "Show default (" + self.padding + ")")
        )
        self.pad_button.setEnabled(bool(item) and not self.sending)
        self.clear_bg.setEnabled(self.pad_button.isEnabled())
        self.inherit_bg.setEnabled(value is not None and self.pad_button.isEnabled())

    def set_padding(self, value):
        item = self.items.currentItem()
        if not item or self.sending or self.live:
            return
        item.setData(BACKGROUND, value)
        self.sync()
        self.preview()

    def link_clip(self):
        item = self.items.currentItem()
        source = item.data(Qt.UserRole) if item else ""
        i = next(
            (
                idx
                for idx, (_, key, _) in enumerate(self.entries)
                if source.startswith(reference(self.library.device, key, ""))
            ),
            -1,
        )
        if i < 0:
            try:
                key = (
                    ref_key(source, self.library.device)
                    if source.startswith("ms52://")
                    else None
                )
                if not key or len(key) != 8:
                    raise ValueError
                name = source.split("/", 3)[3]
            except (ValueError, IndexError):
                self.status.setText(
                    "Select a stored clip for this display in Preview first."
                )
                return
        else:
            name, key, _ = self.entries[i]
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Link original for " + name,
            "",
            "Media (*.jpg *.png *.jpeg *.webp *.bmp *.gif *.mp4 *.mkv *.mov *.webm *.avi *.m4v *.JPG *.PNG *.MP4)",
        )
        if not path:
            return
        padding = self.padding

        def linked(_):
            self.fanstrip.sources = [
                str(self.library.clip_path(k) or "") for n, k, d in self.entries
            ]
            self.fanstrip.sync(
                [(n, max(0.1, d), 0, 0, 0) for n, k, d in self.entries], i
            )
            self.live_stats()
            self.sync()
            self.preview()

        self.run(
            lambda: self.library.retain(
                path, key, label=name, origin="Linked original", padding=padding
            ),
            linked,
            "Caching at 672 × 672…",
        )

    def offline_cache(self):
        cached = self.library.cached()
        if cached is not None:
            self.found((cached, None), cached=True)

    def open_playlist(self):
        if self.live or self.sending:
            return
        self.cancel_preview()
        published = active_publication(self.library, self.entries, self.last_report)
        path = published or (
            self.match_paths[0]
            if self.match_paths and self.match_paths[0].exists()
            else self.library.current
        )
        if self.open_project(path) and any(
            not self.library.clip_path(k) for _, k, _ in self.entries
        ):
            self.cache_missing()

    def cache_missing(self):
        if self.closing or getattr(self, "importer", None):
            return
        entries = self.entries.copy()
        padding = self.padding
        job = self.importer = Job(self)
        job.error = None
        job.fn = lambda: self.library.import_missing(entries, padding)
        self.status.setText("Looking for missing clips…")

        def complete():
            self.importer = None
            if not self.closing and entries == self.entries:
                self.fanstrip.sources = [
                    str(self.library.clip_path(k) or "") for _, k, _ in entries
                ]
                self.fanstrip.sync(
                    [(n, max(0.1, d), 0, 0, 0) for n, k, d in entries],
                    self.remote.currentRow(),
                )
                for i, (name, key, d) in enumerate(entries):
                    self.remote.item(i).setToolTip(
                        f"{name} • {d}s • "
                        + ("Local preview" if self.fanstrip.sources[i] else "MS52 only")
                    )
                self.strip.sync(self.sequence(), self.items.currentRow())
                if not self.stream and not self.live:
                    self.preview()
                self.live_stats()
                self.fan_header.setToolTip(
                    job.error
                    or f"{len(entries) - len(job.result)} of {len(entries)} clips cached"
                )
                if job.error or job.result:
                    self.status.setText(
                        job.error
                        or f"{len(job.result)} missing • Link original to preview"
                    )
            job.deleteLater()

        job.finished.connect(complete)
        job.start()

    def panel_name(self, title):
        self.preview_name.setText(
            self.preview_name.fontMetrics().elidedText(
                title.strip() or "Untitled show", Qt.ElideMiddle, 148
            )
        )

    def live_stats(self):
        total = sum(d for _, _, d in self.entries)
        count = len(self.entries)
        cached = sum(bool(path) for path in self.fanstrip.sources)
        state = (
            "Connected"
            if self.connected
            else "Offline • cached"
            if count
            else "Offline"
        )
        self.live_summary.setText(
            f"{state}   •   {count} clips   •   {clock_text(total)} total   •   {cached}/{count} cached"
        )
        self.live_base = self.live_summary.text()

    def playlist_label(self):
        items = self.entries
        self.live_stats()
        try:
            matches = (
                self.library.capture(items)
                if self.connected
                else self.library.matches(items)
            )
        except (OSError, ValueError) as ex:
            self.status.setText(f"Could not cache playlist • {ex}")
            self.load_playlist.setEnabled(False)
            return
        self.match_paths = [p for _, p in matches]
        match = matches[0][0] if matches else "Stored playlist"
        linked = active_publication(self.library, items, self.last_report, whole=True)
        if linked:
            from library import read_json

            match = read_json(linked).get("name") or match
        self.fan_header.setText(
            self.display_name()
            + "   /   "
            + self.fan_header.fontMetrics().elidedText(match, Qt.ElideMiddle, 148)
        )
        self.fan_header.setToolTip(
            "\n".join(map(str, self.match_paths)) or str(self.library.current)
        )
        self.load_playlist.setEnabled(bool(items))

    def set_snap(self, value):
        self.strip.snap = value
        self.timing[0].setSingleStep(value or 0.25)

    def project_data(self):
        data = {
            "name": self.title.text().strip(),
            "fit": self.mode.currentIndex(),
            "snap": self.snap.value(),
            "padding": self.padding,
            "timing": self.show_timing.copy(),
            "items": [
                [
                    it.data(Qt.UserRole),
                    it.data(Qt.UserRole + 1),
                    it.data(Qt.UserRole + 2),
                ]
                for it in (self.items.item(i) for i in range(self.items.count()))
            ],
        }
        extras = [
            self.items.item(i).data(LAYERS) or [] for i in range(self.items.count())
        ]
        backgrounds = [
            self.items.item(i).data(BACKGROUND) for i in range(self.items.count())
        ]
        names = [
            self.items.item(i).data(LAYER_NAMES) or []
            for i in range(self.items.count())
        ]
        if any(names):
            data["layer_names"] = names
        if any(backgrounds):
            data["backgrounds"] = backgrounds
        if any(extras):
            data["layers"] = extras
        return data

    def save_project(self, path=None):
        name = safe_name(self.title.text())
        try:
            target = self.store.directory(self.project_data())
        except OSError as exc:
            self.status.setText(str(exc))
            return
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "Save Show",
                str(target / (name + ".spinshow")),
                "SpinShow (*.spinshow)",
            )
        if not path:
            return
        path = str(path)
        if path.lower().endswith(".fanstudio"):
            path = str(Path(path).with_suffix(".spinshow"))
        if not path.lower().endswith(".spinshow"):
            path += ".spinshow"
        if not self.title.text().strip():
            self.title.setText(Path(path).stem)
        try:
            write_package(path, self.project_data(), self.library)
            if self.show_library.isVisible():
                self.show_library.refresh(path)
            self.keys.saved_path = path
            self.save_working()
            self.library.remember(path)
            if self.entries:
                self.playlist_label()
        except Exception as ex:
            self.status.setText(str(ex))
            return
        self.status.setText("Saved portable show • " + path)

    def open_project(self, path=None, restoring=False):
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self,
                "Load Show",
                str(self.shows),
                "SpinShow (*.spinshow *.fanstudio *.json)",
            )
        if not path:
            return
        try:
            project = load_saved(path, self.library)
            validate(project)
            selection = int(project.get("selected_row", 0))
            if "layers" in project and len(project["layers"]) != len(project["items"]):
                raise ValueError("Invalid layer list")
            for i, (file, times, design) in enumerate(project["items"]):
                for media, tail, _ in extra_rows(project, i):
                    if not valid_timing(times[:4] + tail) or media.startswith(
                        "ms52://"
                    ):
                        raise ValueError("Invalid layer")
                    if not restoring and not Path(media).is_file():
                        raise ValueError(f"Missing layer file {media}")
                if (
                    not restoring
                    and not file.startswith("ms52://")
                    and not Path(file).is_file()
                ):
                    raise ValueError(f"Missing media file {file}")
                if not valid_timing(times):
                    raise ValueError("Invalid timing")
            if int(project["fit"]) not in (0, 1):
                raise ValueError("Invalid framing")
        except Exception as ex:
            self.status.setText(str(ex))
            return
        if self.items.count() and project != self.project_data():
            from PySide6.QtWidgets import QMessageBox

            if (
                QMessageBox.question(self, "Load Show", "Replace the current timeline?")
                != QMessageBox.Yes
            ):
                return
        if not restoring:
            self.save_working()
        self.store.opened(path, project)
        self.title.setText(project.get("name", Path(path).stem))
        if Path(path).suffix in (".fanstudio", ".spinshow"):
            self.library.remember(path)
        self.restore_timeline(project, selection)
        self.keys.reset(path)
        self.save_working()
        return True

    def restore_timeline(self, project, selection):
        self.snap.setValue(float(project.get("snap", 0)))
        self.items.clear()
        self.mode.setCurrentIndex(int(project["fit"]))
        self.padding = project.get("padding", "clear")
        self.show_timing = project.get("timing", self.config["timing"]).copy()
        for i, (file, times, design) in enumerate(project["items"]):
            self.items.addItem(
                "↗ " + file.split("/", 3)[-1]
                if file.startswith("ms52://")
                else Path(file).name
            )
            item = self.items.item(self.items.count() - 1)
            item.setData(Qt.UserRole, file)
            item.setData(Qt.UserRole + 1, times)
            item.setData(Qt.UserRole + 2, design)
            item.setData(LAYERS, extra_rows(project, i) or None)
            if project.get("layer_names"):
                item.setData(LAYER_NAMES, project["layer_names"][i] or None)
            item.setData(BACKGROUND, background(project, i))
            item.setToolTip(file)
        self.sync()
        self.items.setCurrentRow(max(0, min(selection, self.items.count() - 1)))

    def preference(self, checked):
        if checked:
            (CACHE / "offline").unlink(missing_ok=True)
        else:
            (CACHE / "offline").touch()

    def leave(self):
        self.stop_monitor()
        if self.guard and not self.guard.stdin.closed:
            try:
                self.guard.stdin.close()
            except BrokenPipeError:
                pass

    def connect_fan(self):
        if not self.profile:
            self.device.setText("Add a display in Settings first.")
            return
        if self.guard and self.guard.poll() is None:
            return
        if WINDOWS:
            self.guard = ManualSession()
            self.toggle.setText("Restore Wi-Fi")
            self.toggle.setToolTip(
                "Disconnect from fan. Switch Wi-Fi manually in Windows."
            )
            self.refresh()
            return
        self.toggle.setText("Restore Wi-Fi")
        self.device.setText("Connecting to " + self.profile["ssid"] + "…")
        self.clear_live.setEnabled(False)
        self.connected = False
        self.guard = subprocess.Popen(
            [
                sys.executable,
                str(Path(__file__).with_name("network.py")),
                "--profile",
                self.profile["wifi"],
                self.profile["ssid"],
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            start_new_session=True,
            stderr=open(CACHE / "network.log", "a"),
        )
        self.wait_network()

    def wait_network(self):
        self.connecting = True
        self.selector.setEnabled(False)
        self.device.setText("Connecting to " + self.profile["ssid"] + "…")
        guard = self.guard
        QTimer.singleShot(100, lambda: self.poll_network(guard))

    def toggle_network(self):
        if self.sending or self.live or self.online_job:
            self.device.setText("Please wait for the upload to finish.")
            return
        if not self.guard or self.guard.poll() is not None:
            self.connect_fan()
            return
        self.leave()
        self.clear_live.setEnabled(False)
        self.connected = False
        self.toggle.setEnabled(False)
        self.device.setText("Restoring Wi-Fi…")
        self.check_exit()

    def check_exit(self):
        if self.guard.poll() is None:
            QTimer.singleShot(250, self.check_exit)
            return
        self.toggle.setEnabled(True)
        self.toggle.setText("Connect to fan")
        self.device.setText(
            "Offline editor • Switch Wi-Fi manually in Windows"
            if WINDOWS
            else "Offline editor • Wi-Fi restored"
            if not self.guard.returncode
            else "Check Wi-Fi in KDE. The previous network may be out of reach."
        )
        self.connecting = False
        self.targets()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            self.insert(
                [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            )
            event.setDropAction(Qt.CopyAction)
            event.accept()

    def gifs(self):
        picker = Picker(self, True)
        if picker.exec():
            self.insert([picker.result_value])

    def lettering(self, edit=False):
        if self.live or self.sending:
            return
        self.cancel_preview()
        self.player.stop()
        item = self.items.currentItem()
        data = item.data(Qt.UserRole + 2) if edit and item else None
        dlg = Lettering(self)
        if data:
            dlg.load(data)
        dlg.text.setFocus()
        if dlg.exec():
            if data:
                item.setText(Path(dlg.path).name)
                item.setToolTip(dlg.path)
                item.setData(Qt.UserRole, dlg.path)
                self.sync()
                self.preview()
            else:
                self.insert([dlg.path])
                item = self.items.currentItem()
            item.setData(Qt.UserRole + 2, dlg.settings())
        dlg.timer.stop()
        dlg.deleteLater()

    def online(self, fn, callback, msg, *, clearing=False):
        if self.online_job or self.closing:
            return
        self.online_job = True
        self.clear_live.setEnabled(False)
        self.stop_monitor()
        previous = self.monitor
        self.device.setText(msg)
        job = self.networker = Job(self)

        profile = self.profile

        def execute():
            if previous:
                previous.join()
            return on_display(profile, fn)

        job.fn = execute
        job.error = None

        def done():
            self.online_job = False
            failed_change = self.sending and not self.live and job.error is not None
            if self.live:
                self.end_live()
            elif self.sending:
                if job.error is not None:
                    self.publish_bar.hide()
                    self.status.setText(
                        "Clear incomplete • Refresh display"
                        if clearing
                        else "Publish incomplete • Refresh display"
                    )
                else:
                    self.publish_bar.setValue(100)
                    self.status.setText(
                        "Live show cleared"
                        if clearing
                        else "Published 100% • Playback confirmed"
                    )
                    self.publish_timeout.start(2500)
                self.lock_editing(False)
                self.stop_button.setEnabled(True)
            if job.error:
                print(job.error, flush=True)
            self.sending = False
            self.play_label()
            self.device.setToolTip(job.error or "")
            self.device.setText(
                job.error
                or f"Connected to {self.display_name()} • Close to restore Wi-Fi"
            )
            if job.error is None and not self.closing:
                callback(job.result)
            self.clear_live.setEnabled(
                self.connected and bool(self.entries) and not self.online_job
            )
            if failed_change and not self.closing:
                self.connected = False
                self.clear_live.setEnabled(False)
                self.fan_clock.stop()
                self.live_stats()
                self.play_state.setText("Refresh to verify files on display")
                self.device.setToolTip(job.error)
            self.start_monitor()
            job.deleteLater()

        job.finished.connect(done)
        job.start()

    def run(self, fn, callback, msg):
        if self.busy:
            return
        self.busy = True
        self.status.setText(msg)
        job = self.job = Job(self)
        job.fn = fn
        job.error = None

        def done():
            self.busy = False
            if not self.stream:
                self.status.setText(job.error or "Ready")
            if job.error is None and not self.closing:
                callback(job.result)
            job.deleteLater()

        job.finished.connect(done)
        job.start()

    def closeEvent(self, event):
        self.swatches.dropper.stop()
        self.stop_monitor()
        self.invalidate_scrub()
        self.save_working()
        self.stop_event.set()
        self.cancel_preview()
        self.player.stop()
        if hasattr(self, "zoom"):
            self.zoom.close()
        if (
            self.busy
            or self.online_job
            or self.scrub_job
            or getattr(self, "importer", None)
        ):
            self.closing = True
            self.hide()
            event.ignore()
            if not self.sending and not self.live:
                self.leave()
            QTimer.singleShot(200, self.finish)

    def finish(self):
        self.cancel_preview()
        self.player.stop()
        if hasattr(self, "zoom"):
            self.zoom.close()
        if (
            self.busy
            or self.online_job
            or self.scrub_job
            or getattr(self, "importer", None)
        ):
            QTimer.singleShot(200, self.finish)
        else:
            QApplication.instance().quit()

    def add(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Choose media",
            "",
            "Media (*.spinclip *.spinshow *.png *.jpg *.jpeg *.webp *.bmp *.gif *.mp4 *.mkv *.webm *.mov *.avi *.m4v *.JPG *.PNG *.MP4)",
        )
        self.insert(files)

    def insert(self, files, at=None):
        if self.live or self.sending:
            return
        shows = [
            f
            for f in files
            if (
                Path(f).suffix.lower() in (".spinshow", ".fanstudio")
                or (
                    Path(f).name == "Working copy.json"
                    and Path(f).parent.parent.resolve() == self.shows.resolve()
                )
            )
            and not f.startswith("ms52://")
        ]
        if shows:
            if len(files) == 1:
                self.open_project(shows[0])
            else:
                self.status.setText("Drop one show at a time.")
            return
        files = [
            f
            for f in files
            if f.startswith("ms52://")
            or Path(f).is_file()
            and Path(f).suffix.lower()[1:]
            in "spinclip png jpg jpeg webp bmp gif mp4 mkv webm mov avi m4v".split()
        ]
        if not files:
            self.status.setText("Choose a supported local image or video.")
            return
        if at is None:
            at = self.items.count()
        try:
            packages = {
                f: load_saved(f, self.library)
                for f in files
                if f.lower().endswith(".spinclip") and not f.startswith("ms52://")
            }
        except Exception as exc:
            self.status.setText(f"Cannot load clip • {exc}")
            return
        for i, f in enumerate(files):
            doc = packages.get(f)
            if doc:
                f, timing, design = doc["items"][0]
            self.items.insertItem(
                at + i,
                "↗ " + f.split("/", 3)[-1] if f.startswith("ms52://") else Path(f).name,
            )
            item = self.items.item(at + i)
            item.setData(Qt.UserRole, f)
            item.setToolTip(f)
            item.setData(Qt.UserRole + 1, timing if doc else self.show_timing.copy())
            if doc:
                item.setData(Qt.UserRole + 2, design)
                item.setData(LAYERS, extra_rows(doc, 0) or None)
                if doc.get("layer_names"):
                    item.setData(LAYER_NAMES, doc["layer_names"][0] or None)
                item.setData(BACKGROUND, doc.get("padding", "clear"))
        self.sync()
        self.items.setCurrentRow(at)
        self.selected()
        self.strip.scroll.ensureVisible(int(self.strip.bounds()[at] + 30), 40)

    def drop_show(self, at, payload):
        if isinstance(payload, int):
            if not 0 <= payload < len(self.entries):
                return
            name, key, _ = self.entries[payload]
            payload = [reference(self.library.device, key, name)]
        self.insert(payload, at)

    def reorder(self, source, target):
        if self.live:
            return
        self.items.model().moveRow(
            self.items.rootIndex(),
            source,
            self.items.rootIndex(),
            target + int(target > source),
        )
        self.items.setCurrentRow(target)
        self.sync()
        self.selected()

    def trim(self, index, duration, offset):
        if self.live:
            return
        self.items.setCurrentRow(index)
        item = self.items.item(index)
        data = item.data(Qt.UserRole + 1)[:4]
        item.setData(Qt.UserRole + 1, data + [offset] + item.data(Qt.UserRole + 1)[5:])
        self.timing[0].setValue(duration)

    def clip_menu(self, target, pos):
        if self.live or self.sending or self.scrub_track:
            return
        if target is self.items:
            index = self.items.indexAt(pos).row()
            where = self.items.viewport().mapToGlobal(pos)
        elif target is self.strip:
            if not self.strip.items:
                return
            self.strip.previews.hide()
            index = self.strip.hit(pos.x())
            where = target.mapToGlobal(pos)
        else:
            index = self.items.currentRow()
            where = target.mapToGlobal(pos)
        if index < 0:
            if target is self.view:
                self.layers.menu(where)
            return
        item = self.items.item(index)
        if not item:
            return
        self.items.setCurrentRow(index)
        menu = QMenu(self)
        add_media = menu.addAction(icon("Add media"), "Add Image or Video")
        add_text = menu.addAction(icon("Text graphic"), "Add Text")
        menu.addSeparator()
        layer = self.layers.index
        edit = menu.addAction(
            icon(
                "Text graphic"
                if layer >= 0 and rows(item)[layer][2]
                else "Clip animation"
            ),
            "Edit",
        )
        edit.setEnabled(layer >= 0)
        menu.addSeparator()
        save = menu.addAction(icon("Save clip"), "Save clip to library…")
        delete = menu.addAction(icon("Remove"), "Delete clip…")
        chosen = menu.exec(where)
        menu.deleteLater()
        if self.items.currentItem() is not item or self.live:
            return
        if chosen == add_media:
            self.layers.add_media()
        elif chosen == add_text:
            self.layers.text()
        elif chosen == save:
            self.clip_library.save()
        elif chosen == delete:
            self.remove()
        elif chosen == edit:
            self.edit_current()

    def edit_current(self):
        item = self.items.currentItem()
        i = self.layers.index
        if item and not self.live and not self.sending and i >= 0:
            if rows(item)[i][2]:
                self.layers.text(True)
            else:
                self.animate_clip(edit=True)

    def animate_clip(self, edit=False):
        item = self.items.currentItem()
        i = self.layers.index
        if not item or self.live or self.sending or i < 0:
            return
        stack = rows(item)
        path = self.library.local_source(stack[i][0])
        if not edit and (path.startswith("ms52://") or not Path(path).is_file()):
            self.status.setText("Link an original to animate this clip.")
            return
        self.stop()
        timing = item.data(Qt.UserRole + 1)[:4] + stack[i][1]
        editor = MotionDialog(self, path, timing, edit=edit)
        editor.layer_name.setText(self.layers.name(i))
        if self.layers.animation >= 0:
            editor.stack_list.setCurrentRow(self.layers.animation)
        if editor.exec():
            self.layers.rename(i, editor.layer_name.text())
            timing = editor.result_timing()
            item.setData(Qt.UserRole + 1, timing[:4] + stack[0][1])
            stack[i][1] = timing[4:]
            self.layers.write(stack, i)
            self.selected()
            self.status.setText("Clip updated" if edit else "Layer animation updated")
        editor.deleteLater()

    def remove(self):
        item = self.items.currentItem()
        if self.live or not item:
            return
        row = self.items.currentRow()
        confirm = QMessageBox(self)
        confirm.setWindowTitle("Delete clip")
        confirm.setTextFormat(Qt.PlainText)
        confirm.setText(f"Delete clip {row + 1} “{item.text()}” from this show?")
        confirm.setInformativeText(
            "The original file and the MS52 playlist will stay unchanged."
        )
        remove = confirm.addButton("Delete clip", QMessageBox.DestructiveRole)
        cancel = confirm.addButton(QMessageBox.Cancel)
        confirm.setDefaultButton(cancel)
        confirm.setEscapeButton(cancel)
        confirm.exec()
        accepted = confirm.clickedButton() == remove
        confirm.deleteLater()
        if accepted and self.items.item(row) is item:
            self.invalidate_scrub()
            self.items.takeItem(row)
            self.sync()
            self.selected()
            self.preview()

    def sequence(self):
        return [
            sequence_item(
                it.data(Qt.UserRole),
                it.data(Qt.UserRole + 1),
                it.data(LAYERS),
                it.data(BACKGROUND),
            )
            for it in (self.items.item(i) for i in range(self.items.count()))
            if it.data(Qt.UserRole + 1)
        ]

    def selected(self, *_):
        it = self.items.currentItem()
        if it and it.data(Qt.UserRole + 1):
            for b, x in zip(self.timing, it.data(Qt.UserRole + 1)):
                b.blockSignals(True)
                b.setValue(x)
                b.blockSignals(False)
        self.layers.refresh()
        self.update_background()
        self.strip.index = self.items.currentRow()
        self.strip.update()
        if not getattr(self, "seeking", False):
            self.cancel_preview()
            self.player.stop()
            if 0 <= self.strip.index < len(self.strip.items):
                self.position(round(self.strip.items[self.strip.index][1] * 1000))

    def changed(self, *_):
        it = self.items.currentItem()
        if it:
            vals = [b.value() for b in self.timing]
            it.setData(Qt.UserRole + 1, vals + it.data(Qt.UserRole + 1)[4:])
            self.sync()

    def sync(self, *_):
        self.trash.cancel()
        self.clear_preview.setEnabled(bool(self.items.count()) and not self.sending)
        self.invalidate_scrub()
        self.schedule_save()
        self.paused = False
        self.cancel_preview()
        self.player.stop()
        self.player.setSource(QUrl())
        self.compiled = None
        self.update_background()
        self.strip.padding = self.padding
        self.strip.fit = self.mode.currentIndex() == 0
        self.strip.sync(self.sequence(), self.items.currentRow())
        self.show_heading.setText(
            f"PREVIEW    /    {self.items.count()} clip"
            + ("s" if self.items.count() != 1 else "")
        )
        if not self.strip.items:
            self.empty_preview()
        self.position(0)
        self.layers.buttons()
        for b in self.timing:
            b.setEnabled(bool(self.strip.items))

    def position(self, ms):
        self.strip.track(ms / 1000, bool(self.stream) or self.live)
        total = self.strip.total
        elapsed = min(total, max(0, ms / 1000))
        mode = (
            "Scrubbing"
            if self.scrub_track is self.strip
            else "Testing"
            if self.live
            else "Playing"
            if self.stream
            else "Paused"
            if self.paused
            else "Stopped"
        )
        self.counter.setText(
            f"{mode}   •   {len(self.strip.items)} clips   •   {clock_text(elapsed)} / {clock_text(total)}   •   {clock_text(total - elapsed)} left"
        )

    def video(self, f):
        if f.isValid() and self.compiled:
            self.show_image(f.toImage())

    def invalidate_scrub(self):
        self.scrub_token += 1
        self.scrub_pending = None

    def begin_scrub(self, strip):
        if self.live or strip.remote:
            return
        self.invalidate_scrub()
        self.scrub_track = strip
        self.resume_after_drag = self.stream is not None
        self.cancel_preview()
        self.generation += 1
        self.pending = False
        self.view.clear_handles()
        self.scrub_items = [
            (self.library.local_source(path), *timing)
            for path, *timing in self.sequence()
        ]
        self.scrub_plan = list(strip.items)
        self.scrub_last = None
        self.status.setText("Scrubbing local preview")

    def seek(self, index, t):
        if self.live:
            return
        playing = self.stream is not None
        self.seeking = True
        self.items.setCurrentRow(index)
        self.seeking = False
        self.position(round(t * 1000))
        if self.scrub_track is self.strip:
            self.queue_frame(t)
        elif playing:
            self.play()
        else:
            self.preview()

    def queue_frame(self, t):
        strip = self.scrub_track
        if strip is None or self.scrub_last == t:
            return
        self.scrub_last = t
        self.scrub_pending = (
            self.scrub_items,
            self.scrub_plan,
            t,
            strip.fit,
            strip.padding,
        )
        self.decode_next()

    def decode_next(self):
        if self.scrub_job or not self.scrub_pending or self.closing:
            return
        request, self.scrub_pending = self.scrub_pending, None
        token = self.scrub_token
        job = self.scrub_job = Job(self)
        job.error = None
        job.fn = lambda: render_frame(*request)

        def done():
            self.scrub_job = None
            if token == self.scrub_token and not self.closing and not self.stream:
                if not job.error:
                    self.show_image(job.result)
                elif not self.scrub_pending:
                    self.status.setText("Cannot preview this frame")
            job.deleteLater()
            self.decode_next()

        job.finished.connect(done)
        job.start()

    def end_scrub(self):
        strip, self.scrub_track = self.scrub_track, None
        if not strip:
            return
        self.position(round(self.strip.position * 1000))
        if self.resume_after_drag and self.strip.position < self.strip.total - 0.001:
            self.play()
        else:
            self.status.setText("Preview frame • Stop to return to editing")

    def play_label(self, *_):
        self.primary.setText("Pause" if self.stream else "Play")
        self.primary.setEnabled(not self.live and not self.sending)

    def toggle_play(self):
        if self.live or self.sending:
            return
        if self.stream:
            self.paused = True
            self.cancel_preview()
            self.status.setText("Preview paused")
            return
        if not self.sequence():
            self.status.setText("Add media or copy Live to Preview first.")
            return
        if self.strip.position >= self.strip.total - 0.05:
            self.position(0)
        self.play()

    def stop(self):
        self.paused = False
        self.invalidate_scrub()
        self.generation += 1
        self.cancel_preview()
        self.player.stop()
        self.position(0)
        if self.live:
            self.stop_event.set()
            self.play_state.setText("Stopping • Returning to playlist…")
        self.play_label()
        if not self.live and self.items.currentItem():
            self.preview()

    def advance(self, t, n, cue_index):
        if not self.live or self.stop_event.is_set():
            return
        if cue_index != self.current_cue:
            self.current_cue = cue_index
            self.remote.setCurrentRow(n - 1)
            self.fan_selected(n - 1)
            self.play_state.setText(f"Testing • {self.entries[n - 1][0]}")
            self.player.stop()
            self.compiled = None
            cached = self.fanstrip.sources[n - 1]
            if cached and Path(cached).suffix.lower() == ".mp4":
                self.compiled = cached
                self.player.setSource(QUrl.fromLocalFile(cached))
                self.player.setLoops(QMediaPlayer.Infinite)
                self.player.play()
            elif cached:
                self.show_image(QImage(cached))
            else:
                self.empty_preview("Stored on MS52")
        self.position(round(t * 1000))
        self.strip.index = cue_index
        _, start, duration, *_ = self.fanstrip.items[n - 1]
        self.fanstrip.track(start + (t - self.strip.items[cue_index][1]) % duration)

    def begin_live(self):
        if (
            self.online_job
            or not self.connected
            or not self.guard
            or self.guard.poll() is not None
        ):
            self.status.setText("Connect to the MS52 first.")
            return
        entries = self.entries.copy()
        try:
            if self.mode.currentIndex() != 0 or self.padding != "clear":
                raise ValueError(
                    "Custom framing or padding requires a new render. Use Play to preview on this PC. Nothing was uploaded."
                )
            cues = stored_cues(self.sequence(), entries, self.library.device)
        except ValueError as exc:
            QMessageBox.information(self, "Test Live unavailable", str(exc))
            return
        self.cancel_preview()
        self.invalidate_scrub()
        self.generation += 1
        self.paused = False
        self.pending = False
        self.view.clear_handles()
        self.stop_event.clear()
        self.current_cue = -1
        self.live = True
        self.sending = True
        self.fan_clock.stop()
        self.strip.index = 0
        self.position(0)
        self.lock_editing(True)
        self.play_label()
        self.play_state.setText("Preparing temporary playback…")
        self.status.setText("Test Live • No files uploaded")
        self.online(
            lambda: live_show(entries, cues, self.stop_event, self.advanced.emit),
            self.found,
            "Testing stored clips • Stop restores previous playback",
        )

    def lock_editing(self, locked):
        for widget in (
            self.selector,
            self.snap,
            self.title,
            self.items,
            self.strip,
            self.mode,
            *self.timing,
        ):
            widget.setEnabled(not locked)
        for b in self.findChildren(Action):
            if b is not self.stop_button:
                b.setEnabled(not locked)
        self.clear_preview.setEnabled(bool(self.items.count()) and not locked)
        self.clear_live.setEnabled(self.connected and bool(self.entries) and not locked)
        self.load_playlist.setEnabled(bool(self.entries) and not locked)
        self.clip_library.setEnabled(not locked)
        self.show_library.setEnabled(not locked)
        self.history_panel.setEnabled(not locked)
        self.keys.refresh()
        self.layers.setEnabled(not locked)
        self.layers.buttons()
        if not locked:
            self.update_background()
        if locked:
            self.animate_button.setEnabled(False)
        self.setAcceptDrops(not locked)

    def end_live(self):
        self.player.stop()
        self.player.setSource(QUrl())
        self.compiled = None
        self.live = False
        self.scrub_track = None
        self.invalidate_scrub()
        self.lock_editing(False)
        self.position(0)
        self.play_state.setText("Checking playback…")
        if not self.closing:
            self.preview()

    def cancel_preview(self):
        proc, self.stream = self.stream, None
        if proc is not None:
            proc.kill()
            proc.waitForFinished(500)
            self.position(round(self.strip.position * 1000))
            self.status.setText("Preview stopped")
            self.play_label()

    def play(self):
        self.paused = False
        self.invalidate_scrub()
        self.cancel_preview()
        self.view.clear_handles()
        self.pending = False
        self.generation += 1
        items = self.sequence()
        fit = self.mode.currentIndex() == 0
        padding = self.strip.padding
        start = self.strip.position
        # Omit completed clips, retaining both sources during a crossfade.
        first = next(
            (i for i, clip in enumerate(self.strip.items) if clip[1] + clip[2] > start),
            0,
        )
        relative_start = max(0, start - self.strip.items[first][1])
        items = items[first:]
        preview_items = []
        for i, (path, *timing) in enumerate(items):
            path = self.library.local_source(path)
            if path.startswith("ms52://"):
                title = path.split("/", 3)[-1]
                path = str(Path(self.tmp.name) / f"slate-{i}.png")
                pix = QPixmap(672, 672)
                pix.fill(Qt.black)
                painter = QPainter(pix)
                painter.setPen(QColor("#8ae2ce"))
                font = painter.font()
                font.setPixelSize(32)
                painter.setFont(font)
                painter.drawText(
                    pix.rect().adjusted(110, 80, -110, -80),
                    Qt.AlignCenter | Qt.TextWrapAnywhere,
                    "MS52 only\n" + title + "\nLink original to preview",
                )
                painter.end()
                pix.save(path)
            preview_items.append((path, *timing))
        args = build(preview_items, fit, padding=padding, preview_start=relative_start)
        proc = self.stream = QProcess(self)
        self.status.setText("Starting preview…")
        self.play_label()
        buffer = bytearray()
        frame_size = 672 * 672 * 3
        count = 0

        def receive():
            nonlocal count
            if proc is not self.stream:
                return
            buffer.extend(proc.readAllStandardOutput().data())
            frames = len(buffer) // frame_size
            if not frames:
                return
            count += frames
            end = frames * frame_size
            pixels = bytes(buffer[end - frame_size : end])
            del buffer[:end]
            self.show_image(
                QImage(pixels, 672, 672, 672 * 3, QImage.Format_RGB888).copy()
            )
            self.position(round(start * 1000) + (count - 1) * 50)
            self.status.setText("Playing preview")

        def finished(code):
            if proc is self.stream:
                receive()
                self.stream = None
                if code or not count:
                    detail = (
                        bytes(proc.readAllStandardError())
                        .decode(errors="replace")
                        .strip()
                    )
                    self.status.setText(
                        "Preview failed • " + (detail[-120:] or proc.errorString())
                    )
                else:
                    self.position(round(self.strip.total * 1000))
                    self.status.setText("Preview finished")
                self.play_label()
            proc.deleteLater()

        proc.readyReadStandardOutput.connect(receive)
        proc.finished.connect(finished)
        proc.errorOccurred.connect(
            lambda err: finished(1) if err == QProcess.FailedToStart else None
        )
        proc.start(args[0], args[1:])

    def publish_progress(self, percent, stage):
        if not self.sending or self.live:
            return
        self.publish_bar.setValue(percent)
        self.publish_bar.setToolTip(f"{stage} • {percent}%")
        self.device.setText(f"{percent}%   •   {stage}   •   {self.display_name()}")

    def publish(self):
        if (
            self.online_job
            or self.live
            or self.sending
            or not self.connected
            or not self.guard
            or self.guard.poll() is not None
        ):
            self.status.setText("Connect and wait for the MS52 to finish first.")
            return
        if not self.sequence() or self.strip.total > 600:
            self.status.setText("Choose a nonempty show of up to ten minutes.")
            return
        self.publish_timeout.stop()
        self.publish_bar.hide()
        self.online(playlist, self.review_publish, "Checking the current live show…")

    def request_preview_clear(self):
        if self.sending or self.live or not self.items.count() or self.scrub_track:
            return
        if not self.trash.activate(self.clear_preview, "preview", self.project_data()):
            return
        if self.config.get("arm_preview") is not True:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("Clear Preview")
            box.setText(
                f"Stop Preview and remove all {self.items.count()} clips from the timeline?"
            )
            box.setInformativeText(
                "Saved shows, original files and Live will stay unchanged. Use Ctrl+Z to undo."
            )
            yes = box.addButton("Clear Preview", QMessageBox.DestructiveRole)
            if not self.trash.confirm(box, yes, "preview"):
                return
        self.keys.record()
        self.items.clear()
        self.sync()
        self.keys.record()
        self.items.setFocus()
        self.status.setText("Preview cleared • Ctrl+Z to undo")

    def request_clear(self):
        if (
            self.online_job
            or self.sending
            or self.live
            or not self.connected
            or not self.guard
            or self.guard.poll() is not None
        ):
            return
        reviewed = self.entries.copy()
        if not self.trash.activate(
            self.clear_live, "live", (self.library.device, reviewed)
        ):
            return
        self.online(
            playlist,
            lambda result: self.review_clear(result, reviewed),
            "Checking files on the display…",
        )

    def review_clear(self, result, reviewed):
        entries, state = result
        self.found(result)
        if entries != reviewed:
            self.status.setText("Playlist changed • Check Live and try again")
            return
        if not entries:
            return
        note = self.offer_backup(entries, state)
        if note is None:
            return
        if self.config.get("arm_live") is not True and not self.confirm_removal(
            entries, note
        ):
            return
        self.cancel_preview()
        self.sending = True
        self.lock_editing(True)
        self.stop_button.setEnabled(False)
        self.publish_timeout.stop()
        self.publish_bar.show()
        self.publish_progress(0, "Clearing display")

        def report(n, total):
            self.publishing.emit(100 * n // total, f"Removed {n} of {total}")

        self.online(
            lambda: clear_show(entries, report),
            self.found,
            "Clearing display…",
            clearing=True,
        )

    def confirm_removal(self, entries, note, publish_name=None, duration=None):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Replace live show" if publish_name else "Clear show")
        box.setTextFormat(Qt.PlainText)
        box.setText(
            f"Stop the current show and permanently remove all {len(entries)} files from {self.display_name()} ({self.profile['serial']})?"
        )
        detail = "This cannot be undone. Files on this PC will be kept."
        if publish_name:
            detail += f"\n\nSpinShow will save any unsaved shows locally and prepare {self.items.count()} separate files for “{publish_name}” ({duration:g} s). It will then clear the display and upload the clips in order. A failed transfer could leave an empty or partial playlist."
        box.setInformativeText(detail + note)
        box.setDetailedText(
            "\n".join(
                f"{i}. {title} ({seconds}s)"
                for i, (title, _, seconds) in enumerate(entries, 1)
            )
        )
        yes = box.addButton(
            "Clear and publish" if publish_name else "Clear show",
            QMessageBox.DestructiveRole,
        )
        return self.trash.confirm(box, yes, None if publish_name else "live")

    def ask_live_backup(self, project, missing):
        box = QMessageBox(self)
        box.setWindowTitle("Save live show")
        box.setTextFormat(Qt.PlainText)
        box.setText(
            f"Save “{project['name']}” from {self.display_name()} before removing files?"
        )
        details = "No matching saved show was found. Save the playlist and timing in your Shows folder without changing Preview. Media already cached on this PC will stay available."
        if missing:
            details += f"\n\n{missing} clips have no local media. SpinShow can save their references, but the fan cannot return the original files. Link them later for local playback."
        box.setInformativeText(details)
        save = box.addButton("Save live show", QMessageBox.AcceptRole)
        skip = box.addButton("Continue without saving", QMessageBox.ActionRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(save)
        box.setEscapeButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        box.deleteLater()
        return "save" if clicked == save else "skip" if clicked == skip else "cancel"

    def offer_backup(self, entries, state):
        try:
            current, saved, missing_count = live_backup(
                self.library, entries, state, self.display_name()
            )
            if current and not saved:
                choice = self.ask_live_backup(current, missing_count)
                if choice == "cancel":
                    return
                if choice == "save":
                    saved = save_live_backup(self.library, current)
                    self.status.setText("Saved " + str(saved))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            QMessageBox.warning(
                self,
                "Operation stopped",
                f"Could not check or save the live show. No files removed.\n{exc}",
            )
            return
        note = f"\n\nLive show saved locally as {saved.name}." if saved else ""
        if current and not saved:
            note = "\n\nContinuing without a saved show."
        if missing_count:
            note += f"\n{missing_count} files have no local media. Saving the playlist alone cannot restore these files."
        return note

    def review_publish(self, result):
        entries, state = result
        self.found(result)
        items = [
            (self.library.local_source(path), *times)
            for path, *times in self.sequence()
        ]
        if not items or self.strip.total > 600:
            self.status.setText("Choose a nonempty show of up to ten minutes.")
            return
        missing = [
            path.split("/")[-1]
            for clip in items
            for path, _ in sources(clip)
            if path.startswith("ms52://") or not Path(path).is_file()
        ]
        if missing:
            QMessageBox.information(
                self,
                "Missing originals",
                "Link these clips in Preview before publishing:\n" + "\n".join(missing),
            )
            return
        if len(items) > 255:
            self.status.setText("The display supports up to 255 numbered clips.")
            return
        note = ""
        if entries:
            try:
                _, saved, missing_count = live_backup(
                    self.library, entries, state, self.display_name()
                )
            except (OSError, ValueError) as exc:
                self.status.setText(str(exc))
                return
            if saved:
                note = f"\n\nLive already saved as {saved.name}."
            if missing_count:
                note += f"\n\n{missing_count} Live clips have no local media. Only their references can be saved. Removing them will delete the fan’s copies."
        name = self.title.text().strip() or "My show"
        name = name.encode()[:86].decode(errors="ignore").strip()
        if entries:
            if not self.confirm_removal(entries, note, name, self.strip.total):
                return
        else:
            box = QMessageBox(self)
            box.setWindowTitle("Publish to " + self.display_name())
            box.setTextFormat(Qt.PlainText)
            box.setText(
                f"Publish “{name}” to {self.display_name()} ({self.profile['serial']}) and make it the live loop?"
            )
            box.setInformativeText(
                f"Save the show locally if needed and upload {len(items)} separate files ({self.strip.total:g} s) in timeline order."
            )
            approve = box.addButton("Publish", QMessageBox.AcceptRole)
            cancel = box.addButton(QMessageBox.Cancel)
            box.setDefaultButton(cancel)
            box.setEscapeButton(cancel)
            box.exec()
            accepted = box.clickedButton() == approve
            box.deleteLater()
            if not accepted:
                return
        project = self.project_data()
        project["name"] = name
        entries = self.entries.copy()
        self.save_working()
        self.cancel_preview()
        self.sending = True
        self.lock_editing(True)
        self.stop_button.setEnabled(False)
        self.publish_timeout.stop()
        self.publish_bar.show()
        self.publish_progress(0, "Preparing show")
        destination = Path(self.tmp.name)
        display_name = self.display_name()
        self.online(
            lambda: publish_show(
                self.library,
                project,
                items,
                destination,
                entries,
                progress=self.publishing.emit,
                expected_state=state,
                replace=bool(entries),
                display_name=display_name,
            ),
            lambda result: self.found(result, started=True),
            "Preparing show • 0%",
        )

    def preview(self, *_):
        if self.scrub_track or getattr(self, "seeking", False):
            return
        self.invalidate_scrub()
        if (
            self.stream
            or self.live
            or (self.compiled and getattr(self, "seeking", False))
        ):
            return
        self.view.clear_handles()
        item = self.items.currentItem()
        if not item:
            self.empty_preview()
            return
        self.generation += 1
        if self.busy:
            QTimer.singleShot(180, self, self.retry)
            self.pending = True
            return
        self.pending = False
        path = self.library.local_source(item.data(Qt.UserRole))
        if path.startswith("ms52://"):
            self.empty_preview("Stored on MS52\nLink original to preview")
            return
        generation = self.generation
        selected_rows = rows(item)
        selected_rows[0][0] = path
        side = self.view.base_size()
        duration = item.data(Qt.UserRole + 1)[0]
        self.view.setText("Loading…")
        self.run(
            lambda: [
                read_image(file, tail[0] if tail else 0, tail[7:], side, duration)
                for file, tail, _ in selected_rows
            ],
            lambda image: (
                self.view.edit(image, item)
                if generation == self.generation
                and not self.live
                and item is self.items.currentItem()
                else None
            ),
            "Preparing preview…",
        )

    def retry(self):
        if self.pending and not self.closing:
            self.pending = False
            self.preview()

    def empty_preview(self, message="Drop media or use the text tool"):
        self.view.clear_handles()
        self.placeholder = message
        self.last = None
        self.paint_preview()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "view"):
            QTimer.singleShot(0, self.view, self.paint_preview)

    def paint_preview(self):
        if not hasattr(self, "last"):
            return
        side = self.view.preview_side()
        pic = QPixmap(self.view.size())
        pic.fill(Qt.transparent)
        p = QPainter(pic)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.translate((pic.width() - side) / 2, (pic.height() - side) / 2)
        square = QRectF(0, 0, side, side)
        path = QPainterPath()
        path.addEllipse(1, 1, side - 2, side - 2)
        p.fillPath(path, Qt.black)
        p.setClipPath(path)
        if self.last is not None:
            p.drawImage(square, self.last, QRectF(17, 17, 638, 638))
        else:
            if not self.items.count():
                from backdrop import checker

                if self.padding == "clear":
                    p.drawImage(square, checker(672, 672))
                else:
                    p.fillRect(square, QColor(self.padding))
            p.setPen(QColor("#8193a7"))
            p.drawText(square, Qt.AlignCenter, self.placeholder)
        p.setClipping(False)
        p.setPen(QColor("#334557"))
        p.drawPath(path)
        self.view.overlay(p, side)
        p.end()
        self.view.setPixmap(pic)

    def show_image(self, img):
        self.last = img
        if hasattr(self, "zoom") and self.zoom.isVisible():
            self.update_full()
        self.paint_preview()

    def full(self):
        if getattr(self, "last", None) is None:
            return
        self.zoom = QLabel()
        self.zoom.setWindowTitle("MS52 • 672 × 672 input • 638 px circle")
        self.update_full()
        self.zoom.show()

    def update_full(self):
        pix = QPixmap(672, 672)
        pix.fill(QColor("#151b25"))
        p = QPainter(pix)
        path = QPainterPath()
        path.addEllipse(17, 17, 638, 638)
        p.setClipPath(path)
        p.drawImage(0, 0, self.last)
        p.end()
        self.zoom.setPixmap(pix)

    def export(self):
        files = [
            (self.library.local_source(path), *timing)
            for path, *timing in self.sequence()
        ]
        if any(path.startswith("ms52://") for path, *_ in files):
            self.status.setText("Export requires local files for every item.")
            return
        fit = self.mode.currentIndex() == 0
        padding = self.strip.padding

        def saved(path):
            self.status.setText(f"Saved {path}")
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))

        self.run(
            lambda: build(files, fit, padding=padding), saved, "Exporting playlist…"
        )

    def fan_selected(self, index):
        self.fanstrip.index = index
        self.fanstrip.update()
        if 0 <= index < len(self.fanstrip.items):
            self.fanstrip.scroll.ensureVisible(
                int(self.fanstrip.bounds()[index] + 35), 40
            )

    def found(self, result, cached=False, started=False):
        items, state = result
        print(
            f"MS52 {'cached' if cached else 'online'} playlist loaded: {len(items)} items",
            flush=True,
        )
        self.fan_clock.stop()
        if (
            cached
            or started
            or not state
            or items != self.entries
            or (self.last_report and time.monotonic() - self.observed_at > 1.5)
        ):
            self.last_report = None
        self.fanstrip.tracking = False
        self.connected = not cached
        self.clear_live.setEnabled(
            self.connected and bool(items) and not self.online_job
        )
        self.entries = items
        self.fanstrip.sources = [
            str(self.library.clip_path(k) or "") for n, k, d in items
        ]
        self.remote.clear()
        self.fanstrip.sync(
            [(name, max(0.1, dur), 0, 0, 0) for name, key, dur in items], -1
        )
        for i, (name, key, dur) in enumerate(items):
            self.remote.addItem(f"{i + 1:02}   {dur}s   {name}")
            self.remote.item(i).setToolTip(
                f"{name} • {dur}s • "
                + ("Local preview" if self.fanstrip.sources[i] else "MS52 only")
            )
        self.playlist_label()
        if cached:
            self.play_state.setText("Last saved fan listing • offline")
            return
        if not items:
            self.play_state.setText("No files on display")
        elif state:
            self.confirm(state, started)
        else:
            self.play_state.setText("Waiting for playback status.")
        self.device.setToolTip("")
        self.device.setText(f"{self.display_name()} connected • Close to restore Wi-Fi")

    def stop_monitor(self):
        if self.watch_stop:
            self.watch_stop.set()
            self.watch_stop = None

    def start_monitor(self):
        if (
            self.closing
            or not self.connected
            or self.online_job
            or self.live
            or not self.entries
            or not self.guard
            or self.guard.poll() is not None
        ):
            return
        if self.watch_stop:
            return
        token = self.watch_stop = threading.Event()
        self.monitor = threading.Thread(
            target=on_display,
            args=(
                self.profile,
                follow_playback,
                token,
                lambda state, at: self.reported.emit(token, state, at),
            ),
            daemon=True,
        )
        self.monitor.start()

    def report_playback(self, token, state, at):
        if token is not self.watch_stop or self.live or self.closing:
            return
        if not state or not 0 < state[1] <= len(self.entries):
            self.fan_clock.stop()
            self.fanstrip.tracking = False
            self.fanstrip.update()
            self.last_report = None
            self.live_summary.setText(self.live_base)
            self.play_state.setText("Waiting for MS52 playback status")
            return
        self.observe(state, at)

    def estimate_position(self):
        if self.scrub_track is self.fanstrip:
            return
        if (
            self.live
            or not self.connected
            or not self.fanstrip.items
            or not self.last_report
        ):
            self.fan_clock.stop()
            return
        mode, n = self.last_report
        _, start, duration, *_ = self.fanstrip.items[n - 1]
        if time.monotonic() - self.observed_at > 5 and self.watch_stop:
            self.fanstrip.tracking = False
            self.fanstrip.update()
            self.live_summary.setText(self.live_base + "   •   Checking playback…")
            return
        if self.anchor_time is None:
            self.fanstrip.tracking = False
            self.fanstrip.update()
            self.live_summary.setText(self.live_base + "   •   Syncing at next clip…")
            return
        elapsed = max(0, time.monotonic() - self.anchor_time)
        # Never move into a different clip without a report from the display.
        position = start + (
            elapsed % duration
            if mode or len(self.entries) == 1
            else min(elapsed, max(0, duration - 0.1))
        )
        self.fanstrip.track(position, False)
        self.live_summary.setText(self.live_base + "   •   ≈ " + clock_text(position))

    def observe(self, state, at, explicit=False, started=False):
        mode, n = state
        changed = state != self.last_report
        fresh = self.last_report is not None and 0 <= at - self.observed_at < 1.5
        if changed or not fresh or started:
            # The device reports a clip number, never its elapsed time.
            # On joining a running playlist, wait for a known boundary.
            self.anchor_time = (
                at if started or fresh or mode or len(self.entries) == 1 else None
            )
            self.last_report = state
            if self.scrub_track is not self.fanstrip:
                self.fanstrip.scroll.ensureVisible(
                    int(self.fanstrip.bounds()[n - 1]) + 32, 30
                )
        self.observed_at = at
        if changed or explicit:
            self.remote.setCurrentRow(n - 1)
            self.fan_selected(n - 1)
            self.play_state.setText(
                ("Looping" if mode else "Playing")
                + f"  {n:02}  •  "
                + self.entries[n - 1][0]
            )
            self.play_state.setToolTip(self.play_state.text())
        self.estimate_position()
        self.fan_clock.start()

    def confirm(self, state, started=False):
        mode, n = state
        if 0 < n <= len(self.entries):
            self.remote.setCurrentRow(n - 1)
            self.observe(state, time.monotonic(), True, started)

    def poll_network(self, guard):
        if guard is not self.guard:
            return
        if self.guard.stdin.closed:
            return
        if not select.select([self.guard.stdout], [], [], 0)[0]:
            QTimer.singleShot(200, lambda: self.poll_network(guard))
            return
        self.connecting = False
        self.selector.setEnabled(True)
        line = self.guard.stdout.readline().strip()
        if line == "ready":
            self.refresh()
        else:
            self.toggle.setEnabled(False)
            self.selector.setEnabled(False)
            self.device.setText(line or "Wi-Fi connection failed.")
            print(line or "Wi-Fi connection failed.", flush=True)
            self.finish_failed_connection(guard)

    def finish_failed_connection(self, guard):
        if guard is not self.guard or self.closing:
            return
        if guard.poll() is None:
            QTimer.singleShot(200, lambda: self.finish_failed_connection(guard))
            return
        self.toggle.setText("Connect to fan")
        self.toggle.setEnabled(True)
        self.selector.setEnabled(bool(self.profile))
        if guard.returncode:
            self.device.setText(
                "Check Wi-Fi in KDE. Restoring the original connection failed."
            )

    def refresh(self):
        if self.closing or self.connecting or not self.toggle.isEnabled():
            return
        if not self.guard or self.guard.stdin.closed or self.guard.poll() is not None:
            self.device.setText("Click Connect to fan first.")
            return
        self.device.setText(
            "Manual Wi-Fi • " + self.display_name()
            if WINDOWS
            else f"Connected to {self.profile['ssid']}. Close to restore Wi-Fi."
        )
        if not self.profile["serial"]:
            self.online(identify, self.pair, "Checking display identity…")
            return
        self.online(playlist, self.found, "Reading the MS52 playlist…")


if __name__ == "__main__":
    if "--trace-clock" in sys.argv:
        import logging

        logging.basicConfig()
        logging.getLogger("spinshow.clock").setLevel(logging.DEBUG)
    from PySide6.QtGui import QIcon

    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("spinshow.svg"))))
    app.setApplicationDisplayName("SpinShow")
    app.setDesktopFileName("spinshow")
    w = Studio()
    w.show()
    signal.signal(signal.SIGTERM, lambda *_: w.close())
    tick = QTimer()
    tick.timeout.connect(lambda: None)
    tick.start(300)
    status = app.exec()
    if getattr(w, "pending_update", None):
        from updates import install

        app.setQuitOnLastWindowClosed(False)
        install(w.pending_update, w.guard)
    sys.exit(status)
