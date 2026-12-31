from copy import deepcopy
from scrub import render_frame
from docking import Docks
from history import HistoryPanel, CLIP_ID
from libraries import Browser
from packages import write_package, load_saved, validate
from preview_tree import PreviewTree, CHAIN, branch
from layers import CLIP_DATA, effect_names, set_effect_names, LAYER_NAMES, LayerPanel, LAYERS, rows, BACKGROUND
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
from preferences import Preferences, ShowSettings, request_name
from shortcuts import EditorKeys
from profiles import settings, selected, on_display
from display import identify, clear_show, WifiDisconnected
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
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QFrame,
    QLabel,
    QPushButton,
    QListWidget,
    QFileDialog,
    QComboBox,
)
from timeline import Strip, build, plan
from numeric import Seconds
from PySide6.QtWidgets import QCheckBox
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
from publication import (
    live_backup,
    save_live_backup,
    stored_cues,
    publish_show,
    publish_inputs,
    project_sequence,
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
        self.publish_stage = None
        self.pending_publish = None
        self.reading_display = False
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
        self.selector.setContextMenuPolicy(Qt.ActionsContextMenu)
        rename = self.selector.addAction(icon("Rename display"), "Rename display…")
        rename.triggered.connect(self.rename_display)
        top.addWidget(self.selector)
        from updates import StartupNotice

        self.update_notice = StartupNotice(self)
        top.addWidget(self.update_notice)
        self.update_notice.start(self.config.get("startup_updates") is True)
        self.top_settings = button("Settings", self.settings_dialog, top)
        self.top_settings.setToolTip("Settings • Displays and defaults • Ctrl+,")
        self.selector.activated.connect(self.choose_target)
        self.docks = Docks(self)
        layout.addWidget(self.docks.vertical, 1)
        upper = QWidget()
        group = QHBoxLayout(upper)
        group.setContentsMargins(0, 0, 0, 0)
        group.setSpacing(10)
        self.docks.vertical.addWidget(upper)
        self.docks.vertical.addWidget(self.docks.tracks)
        self.docks.vertical.setStretchFactor(0, 1)
        split = self.docks.horizontal
        group.addWidget(split, 1)
        self.tabs = self.docks.groups[0]
        split.addWidget(self.docks.panels[0])
        preview_page = QWidget()
        self.tabs.addTab(preview_page, "Show")
        left = QVBoxLayout(preview_page)
        left.setContentsMargins(0, 3, 0, 0)
        center = QWidget()
        right = QVBoxLayout(center)
        right.setContentsMargins(0, 0, 0, 0)
        split.addWidget(center)
        split.addWidget(self.docks.panels[1])
        split.setStretchFactor(1, 1)
        toolbar = QVBoxLayout()
        toolbar.setSpacing(2)
        group.addLayout(toolbar)

        def divider():
            line = QFrame()
            line.setFixedHeight(1)
            line.setStyleSheet("background:#344455")
            toolbar.addWidget(line)

        self.edit_button = button("Edit layer", self.edit_current, toolbar)
        self.animate_button = button("Clip animation", self.animate_selected, toolbar)
        self.animate_button.setToolTip("Add or edit animations and effects on the selected clip or layer")
        self.crop_button = button("Crop image", lambda: self.layers.crop(), toolbar)
        self.crop_button.setToolTip("Crop a still image • Keep the original file")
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
        self.media_button = button("Add media", lambda: self.insert_menu(False), toolbar)
        self.text_button = button("Text graphic", lambda: self.insert_menu(True), toolbar)
        self.media_button.setToolTip("Add an image or video as a new clip or layer • Ctrl+I for a clip")
        self.text_button.setToolTip("Add text as a new clip or layer • Ctrl+T for a clip")
        self.gif_button = button("GIFs", self.gifs, toolbar)
        self.link_button = button("Link original", self.link_clip, toolbar)
        self.export_button = button("Export silent MP4", self.export, toolbar)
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
        self.mode = QComboBox(self)
        self.mode.hide()
        self.mode.addItems(["Fit inside circle", "Use full width"])
        self.frame_button = button(
            "Fit inside circle", lambda: self.mode.setCurrentIndex(1 - self.mode.currentIndex()), toolbar
        )
        self.mode.currentIndexChanged.connect(self.update_framing)
        self.update_framing()
        self.bg_menu = button("Clear", self.background_options, toolbar)
        self.swatches = Palette(self, toolbar)
        toolbar.addStretch()
        self.settings_button = button("Settings", self.settings_dialog, toolbar)
        for i in range(toolbar.count()):
            widget = toolbar.itemAt(i).widget()
            if isinstance(widget, Action):
                widget.setFixedHeight(26)
                toolbar.setAlignment(widget, Qt.AlignHCenter)
        inset = (self.swatches.width() - self.top_settings.width()) // 2
        top.setContentsMargins(0, 0, inset, 0)
        heading = row(left)
        self.show_heading = label("Untitled show", heading)
        heading.setStretch(0, 1)
        self.clear_preview = button(
            "Clear Preview", self.request_preview_clear, heading
        )
        self.clear_preview.setFixedSize(24, 23)
        self.show_heading.setObjectName("previewTitle")
        self.show_heading.setWordWrap(False)
        # The list model keeps a flat playback order for all renderers.
        self.items = QListWidget(self)
        self.items.hide()
        self.tree = PreviewTree(self)
        self.items.setFocusProxy(self.tree)
        left.addWidget(self.tree)
        for name, callback in (
            ("Add clip", self.tree.add_clip),
            ("Remove clip", self.tree.remove_selected),
            ("Chain show", self.tree.choose_show),
        ):
            tool = button(name, callback, heading)
            tool.setFixedSize(24, 23)
        self.merge_button = button("Merge clips", self.tree.merge_selected, heading)
        self.merge_button.setFixedSize(24, 23)
        self.merge_button.setEnabled(False)
        heading.addWidget(self.clear_preview)
        heading.setSpacing(3)
        self.copy_up = button("Publish", self.publish, heading)
        self.copy_up.setObjectName("publish")
        self.copy_up.setFixedSize(53, 30)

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
        self.load_playlist = button("Copy playlist from MS52", self.open_playlist, heading)
        self.load_playlist.setEnabled(False)
        self.load_playlist.setAccessibleName("Copy to Preview")
        self.load_playlist.setFixedSize(38, 30)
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
        self.layers = LayerPanel(self, self.tabs, pane)
        left.insertWidget(2, self.layers)
        self.history_panel = HistoryPanel(self)
        self.tabs.addTab(self.history_panel, "History")
        self.clip_library = Browser(self, True)
        self.show_library = Browser(self, False)
        self.tabs.addTab(self.clip_library, "Clip Library")
        self.tabs.addTab(self.show_library, "Show Library")
        self.docks.setup()
        self.clear_live.setEnabled(False)
        self.fanstrip = Strip(True)
        self.fanstrip.setToolTip("Live is read-only • Copy to Preview to edit")
        self.strip = Strip()
        self.strip.tree = self.tree
        self.strip.setToolTip("Drag along to reorder • Drag out and back onto another clip to layer • +/− expands or collapses shows")
        self.strip.resolve = self.library.local_source
        self.strip.setContextMenuPolicy(Qt.CustomContextMenu)
        self.strip.customContextMenuRequested.connect(
            lambda pos: self.clip_menu(self.strip, pos)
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
            self.docks.rows.addWidget(panel, 1)
            column = QVBoxLayout(panel)
            column.setContentsMargins(6, 1, 5, 2)
            column.setSpacing(0)
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setWidget(strip)
            area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            area.setFrameShape(QScrollArea.NoFrame)

            def compact_track(_, maximum, area=area):
                minimum = 56 + (area.horizontalScrollBar().sizeHint().height() if maximum else 0)
                area.setMinimumHeight(minimum)
                QTimer.singleShot(0, self, self.docks.fit_tracks)

            area.horizontalScrollBar().rangeChanged.connect(compact_track)
            compact_track(0, 0)
            column.addWidget(area, 1)
            strip.scroll = area
            footer = row(column)
            footer.setSpacing(5)
            if strip.remote:
                self.live_timeline = panel
                for tabs in self.docks.groups:
                    tabs.currentChanged.connect(self.update_live_timeline)
                self.update_live_timeline()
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
                self.timing_toggle = Action("Clip timing")
                self.timing_toggle.setToolTip("Show or hide clip duration, fades, crossfade and timeline snap")
                self.timing_toggle.setCheckable(True)
                footer.addWidget(self.timing_toggle)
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
        self.timing_panel = QWidget()
        layout.addWidget(self.timing_panel)
        self.timing_panel.hide()
        self.timing_toggle.toggled.connect(self.timing_panel.setVisible)
        r = QHBoxLayout(self.timing_panel)
        r.setContentsMargins(0, 0, 0, 0)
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
        self.refresh_button = button("Refresh display", self.refresh, r)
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
        self.save_timer.setInterval(self.config.get("autosave_minutes", 5) * 60000)
        self.save_timer.timeout.connect(self.save_working)
        self.title.textChanged.connect(self.schedule_save)
        self.snap.valueChanged.connect(self.schedule_save)
        self.items.currentRowChanged.connect(self.schedule_save)
        self.items.model().dataChanged.connect(self.schedule_save)
        from app_menus import Menus

        self.keys = EditorKeys(self)
        self.menus = Menus(self)
        layout.setMenuBar(self.menus)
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

    def update_live_timeline(self):
        QTimer.singleShot(0, self, self.docks.fit_tracks)
        page = self.docks.pages["Live"]
        self.live_timeline.setVisible(
            any(tabs.currentWidget() is page for tabs in self.docks.groups)
        )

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
        self.history_panel.list_saved([])
        self.title.clear()
        self.defaults()
        self.items.setFocus()

    def defaults(self):
        self.restore_timeline(dict(self.config, items=[]), -1)
        self.keys.reset()

    def rename_display(self):
        if not self.profile or self.publish_stage:
            return
        profiles = self.config["displays"].copy()
        i = profiles.index(self.profile)
        name = request_name(self, profiles, i)
        if name:
            profiles[i] = dict(profiles[i], name=name)
            if self.save_config(dict(self.config, displays=profiles)):
                self.populate_selector()
                self.status.setText("Display renamed • Embedded on next Publish")

    def populate_selector(self):
        self.selector.blockSignals(True)
        self.selector.clear()
        for p in self.config["displays"]:
            self.selector.addItem(p["name"], p["wifi"])
        self.selector.setCurrentIndex(self.selector.findData(self.config["active"]))
        self.selector.blockSignals(False)
        self.selector.setEnabled(bool(self.profile) and not self.connecting)
        self.selector.setToolTip(
            "Right-click to rename • "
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
        for profile in data["displays"]:
            if not profile["serial"] or profile in self.config["displays"]:
                continue
            cache = self.shows.parent / "Displays" / ("MS52-" + profile["serial"]) / "current.json"
            from library import read_json

            doc = read_json(cache)
            if doc and doc.get("display_name") != profile["name"]:
                try:
                    write_json(cache, dict(doc, display_name=profile["name"]))
                except OSError as e:
                    QMessageBox.warning(self, "Display cache", str(e))
        self.config = data
        interval = data.get("autosave_minutes", 5) * 60000
        if hasattr(self, "save_timer") and self.save_timer.interval() != interval:
            self.save_timer.setInterval(interval)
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
        elif old["name"] != self.profile["name"]:
            for label in (self.fan_header, self.device):
                text = label.text()
                if text.startswith(old["name"]):
                    label.setText(self.display_name() + text[len(old["name"]):])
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

    def settings_dialog(self, *, review=False, check=False):
        if self.target_busy():
            self.status.setText("Wait for the current operation to finish.")
            return
        locked = self.guard and self.guard.poll() is None
        dlg = Preferences(self, self.config, bool(locked))
        if self.update_notice.release:
            dlg.updates.show_release(self.update_notice.release)
        if review or check:
            dlg.tabs.setCurrentWidget(dlg.updates)
        if check:
            dlg.updates.start_check()
        if dlg.exec() and self.save_config(dlg.data):
            if not self.config.get("startup_updates"):
                self.update_notice.clear_notice()
            self.populate_selector()
            if not self.items.count() and not self.title.text():
                self.defaults()
            self.status.setText("Settings saved")
            if isinstance(dlg.updates.ready, bytes):
                try:
                    self.store.save(self.tree.saved.document(), self.items.currentRow())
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
        self.cancel_pending_publish("Pairing canceled.")
        self.toggle_network()

    def schedule_save(self, *_):
        # Continued edits must not postpone a pending autosave.
        if hasattr(self, "save_timer") and not self.closing and not self.save_timer.isActive():
            self.save_timer.start()

    def save_working(self):
        self.save_timer.stop()
        try:
            self.store.save(self.tree.saved.document(), self.items.currentRow())
            self.tree.saved.remember_root()
            self.history_panel.list_saved(self.store.checkpoint(self.config.get("history_size", 60)))
            return True
        except (OSError, ValueError, TypeError) as exc:
            self.status.setText(f"Autosave failed • {exc}")
            self.schedule_save()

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

    def insert_menu(self, text):
        button = self.text_button if text else self.media_button
        menu = QMenu(self)
        kind = "text" if text else "media"
        clip = menu.addAction(f"Add {kind} as a new clip")
        layer = menu.addAction(f"Add {kind} as a layer")
        layer.setEnabled(bool(self.items.currentItem()))
        action = menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        if action is clip:
            self.lettering() if text else self.add()
        elif action is layer:
            self.layers.text() if text else self.layers.add_media()
        menu.deleteLater()

    def update_framing(self):
        current = self.mode.currentText()
        other = self.mode.itemText(1 - self.mode.currentIndex())
        self.frame_button.setText(current)
        self.frame_button.setToolTip(f"Show framing • {current} • Click for {other}")

    def background_options(self):
        item = self.items.currentItem()
        if not item:
            return
        menu = QMenu(self)
        clear = menu.addAction("Clear clip background")
        inherit = menu.addAction("Use show background")
        inherit.setEnabled(item.data(BACKGROUND) is not None)
        action = menu.exec(self.bg_menu.mapToGlobal(self.bg_menu.rect().bottomLeft()))
        if action is clear:
            self.set_padding("clear")
        elif action is inherit:
            self.set_padding(None)
        menu.deleteLater()

    def color(self):
        item = self.items.currentItem()
        color = (item.data(BACKGROUND) if item else None) or self.padding
        return color

    def update_background(self):
        self.swatches.bg.set_color(self.color())
        item = self.items.currentItem()
        value = item.data(BACKGROUND) if item else None
        self.bg_menu.setAccessibleName("Clip background options")
        self.bg_menu.setToolTip(
            "Clear or inherit clip background • " + (value or "Show default (" + self.padding + ")")
        )
        self.bg_menu.setEnabled(bool(item) and not self.sending)
        self.link_button.setEnabled(bool(item) and not self.sending)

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
        if self.live or self.sending or self.publish_stage:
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
            f"{state}   •   {count} clip{'s' if count != 1 else ''}   •   {clock_text(total)} total   •   {cached}/{count} cached"
        )
        self.live_base = self.live_summary.text()

    def playlist_label(self):
        items = self.entries
        self.live_stats()
        try:
            matches = (
                self.library.capture(items, self.display_name())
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
        self.load_playlist.setEnabled(bool(items) and not self.publish_stage)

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
        chains = [branch(self.items.item(i)) for i in range(self.items.count())]
        group_ids = {key for path in chains for key, _ in path}
        cards = {k:v for k,v in self.tree.saved.cards.items() if not k or k in group_ids}
        if cards:
            data["cards"] = cards
        if any(chains):
            data["chains"] = chains
        labels = [self.items.item(i).data(CLIP_DATA) or {} for i in range(self.items.count())]
        if any(labels):
            data["clip_data"] = labels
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
            write_package(path, self.tree.saved.document(), self.library)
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

    def open_project(self, path=None, restoring=False, *, autosave=False):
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
        if autosave:
            if QMessageBox.question(
                self, "Restore autosave", "Replace the preview timeline with this autosave? You can undo this change.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            ) != QMessageBox.Yes:
                return
            self.stop()
            self.keys.record()
            if not self.save_working():
                return
            self.title.setText(project.get("name", ""))
            self.restore_timeline(project, selection)
            self.keys.record()
            self.save_working()
            return True
        if self.items.count() and project != self.project_data():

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
        if restoring:
            linked = self.tree.saved.links.get("working/" + str(self.store.folder))
            if linked and Path(linked).suffix.lower() == ".spinshow" and Path(linked).is_file():
                self.keys.saved_path = linked
        self.save_working()
        return True

    def restore_timeline(self, project, selection):
        self.tree.saved.cards = dict(project.get("cards", {}))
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
            if project.get("clip_ids"):
                item.setData(CLIP_ID, project["clip_ids"][i])
            item.setData(Qt.UserRole, file)
            item.setData(Qt.UserRole + 1, times)
            item.setData(Qt.UserRole + 2, design)
            item.setData(LAYERS, extra_rows(project, i) or None)
            if project.get("clip_data"):
                item.setData(CLIP_DATA, project["clip_data"][i] or None)
            if project.get("layer_names"):
                item.setData(LAYER_NAMES, project["layer_names"][i] or None)
            item.setData(BACKGROUND, background(project, i))
            if project.get("chains"):
                item.setData(CHAIN, project["chains"][i] or None)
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
        with open(CACHE / "network.log", "a") as log:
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
                stderr=log,
            )
        self.wait_network()

    def wait_network(self):
        self.connecting = True
        self.selector.setEnabled(False)
        self.device.setText("Connecting to " + self.profile["ssid"] + "…")
        guard = self.guard
        QTimer.singleShot(100, self, lambda: self.poll_network(guard))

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
            self.tree.refresh()
        dlg.timer.stop()
        dlg.deleteLater()

    def set_publish_stage(self, stage):
        # Publishing owns the display connection, never the Preview editor.
        self.publish_stage = stage
        for control in (self.copy_up, self.toggle, self.refresh_button, self.test_button):
            control.setEnabled(not stage)
        self.selector.setEnabled(not stage and bool(self.profile) and not self.connecting)
        self.load_playlist.setEnabled(not stage and bool(self.entries))
        self.show_library.update_publish()

    def online(self, fn, callback, msg, *, clearing=False, publish_stage=None):
        if self.online_job or self.closing:
            return
        self.online_job = True
        self.reading_display = fn is playlist or fn is identify
        if publish_stage:
            self.set_publish_stage(publish_stage)
            if publish_stage == "upload":
                self.publish_bar.show()
                self.publish_progress(0, "Preparing show")
        self.clear_live.setEnabled(False)
        self.stop_monitor()
        previous = self.monitor
        self.device.setText(msg)
        job = self.networker = Job(self)

        profile = deepcopy(self.profile)

        def execute():
            if previous:
                previous.join()
            return on_display(profile, fn)

        job.fn = execute
        job.error = None

        def done():
            self.online_job = False
            self.reading_display = False
            uploading = publish_stage == "upload"
            if publish_stage:
                self.set_publish_stage(None)
            failed_change = (self.sending or uploading) and not self.live and job.error is not None
            if self.live:
                self.end_live()
            elif self.sending or uploading:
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
                if not uploading:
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
                if fn is playlist and self.pending_publish:
                    self.continue_publish()
            elif job.error and self.pending_publish:
                self.cancel_pending_publish(job.error)
            elif job.error and publish_stage == "check":
                self.status.setText("Publish stopped • " + job.error)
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
        self.tree.saved.stop()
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
            if not self.sending and not self.live and self.publish_stage != "upload":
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

    def insert(self, files, at=None, *, chain=None):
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
        if at is not None and chain is None:
            chain = self.tree.path_at_cut(at)
        if shows:
            if chain is not None:
                for file in files:
                    prior = self.items.count()
                    if file in shows:
                        self.tree.chain_show(file, at, chain)
                    else:
                        self.insert([file], at, chain=chain)
                    at += self.items.count() - prior
            elif len(files) == 1:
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
            source_package = f
            if doc:
                f, timing, design = doc["items"][0]
            self.items.insertItem(
                at + i,
                "↗ " + f.split("/", 3)[-1] if f.startswith("ms52://") else Path(f).name,
            )
            item = self.items.item(at + i)
            if chain:
                item.setData(CHAIN, chain)
            item.setData(Qt.UserRole, f)
            item.setToolTip(f)
            item.setData(Qt.UserRole + 1, timing if doc else self.show_timing.copy())
            if doc:
                from uuid import uuid4
                uid = uuid4().hex
                item.setData(CLIP_ID, uid)
                self.tree.saved.link(uid, source_package)
                item.setData(Qt.UserRole + 2, design)
                item.setData(LAYERS, extra_rows(doc, 0) or None)
                if doc.get("clip_data"):
                    item.setData(CLIP_DATA, doc["clip_data"][0] or None)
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
        if any(branch(self.items.item(i)) for i in range(self.items.count())):
            at = target + int(target > source)
            node = self.tree.leaves[source]
            dest = self.tree.leaves[target]
            path = node.path if node.path == dest.path else self.tree.path_at_cut(at)
            self.tree.move_branch(node, at, path)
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
        if target is self.tree:
            index = self.tree.itemAt(pos).start
            where = self.tree.viewport().mapToGlobal(pos)
        elif target is self.items:
            index = self.items.indexAt(pos).row()
            where = self.items.viewport().mapToGlobal(pos)
        elif target is self.strip:
            if not self.strip.items:
                return
            self.strip.previews.hide()
            index = self.strip.hit(pos.x())
            if self.tree.merge_menu(index, target.mapToGlobal(pos)):
                return
            if index in self.strip.folded:
                self.tree.group_menu(self.strip.folded[index], target.mapToGlobal(pos))
                return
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
        if target in (self.tree, self.strip, self.items):
            def rename_clip():
                node = self.tree.leaves[index]
                self.tree.setCurrentItem(node)
                self.tree.rename_current()

            menu.addAction("Rename", lambda: QTimer.singleShot(0, self, rename_clip))
            self.tree.fx.clip_menu(menu, index)
        self.tree.saved.menu(menu, self.tree.leaves[index])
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
        self.layers.crop_action(menu)
        if target is self.view and self.layers.multiple:
            self.layers.group_actions(menu)
        if target is self.view and not self.layers.multiple:
            menu.addAction(icon("Clip animation"), "Add Animation/Effect",
                           lambda: self.animate_selected(adding=True))
        elif target is self.view and self.view.whole:
            menu.addAction(icon("Clip animation"), "Add Animation/Effect",
                           lambda: self.tree.fx.edit(index))
        if target is self.view and self.layers.animation < 0 and (layer >= 0 or self.layers.multiple):
            self.layers.stacking_menu(menu)
        else:
            menu.addSeparator()
        save = menu.addAction(icon("Save clip"), "Save clip as…")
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

    def animate_selected(self, adding=False):
        node = self.tree.currentItem()
        if self.layers.index < -1:
            self.tree.fx.edit(self.items.currentRow(), -1 if adding else self.layers.animation,
                              layer=self.layers.index)
            return
        if self.layers.multiple and not self.view.whole:
            return
        if self.view.whole or self.layers.index < 0 or (node and not hasattr(node, "layer")):
            row = self.items.currentRow()
            if row >= 0:
                selected = self.layers.animation if self.layers.index < 0 and not adding else -1
                self.tree.fx.edit(row, selected)
        else:
            self.animate_clip(adding=adding)

    def animate_clip(self, edit=False, adding=False):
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
        aliases = effect_names(item)
        editor.aliases = aliases[i].copy()
        editor.layer_name.setText(self.layers.name(i))
        editor.display_stack(-1 if adding else max(0, self.layers.animation))
        if adding:
            editor.effects.setFocus()
        if editor.exec():
            self.layers.rename(i, editor.layer_name.text())
            aliases[i] = editor.aliases
            set_effect_names(item, aliases)
            timing = editor.result_timing()
            item.setData(Qt.UserRole + 1, timing[:4] + stack[0][1])
            stack[i][1] = timing[4:]
            if editor.stack:
                getattr(item, "closed_layers", set()).discard(i)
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
                it.data(CLIP_DATA),
            )
            for it in (self.items.item(i) for i in range(self.items.count()))
            if it.data(Qt.UserRole + 1)
        ]

    def selected(self, *_):
        self.layers.cancel_crop()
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
        self.tree.refresh()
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
            f"{mode}   •   {len(self.strip.items)} clip{'s' if len(self.strip.items) != 1 else ''}   •   {clock_text(elapsed)} / {clock_text(total)}   •   {clock_text(total - elapsed)} left"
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
        node = self.tree.currentItem()
        # Keep the selected show when seeking within it during playback.
        resume = playing or (self.scrub_track is self.strip and self.resume_after_drag)
        if not (resume and node and node.group and node.start <= index < node.end):
            self.seeking = True
            self.items.setCurrentRow(index)
            self.seeking = False
        self.position(round(t * 1000))
        if self.scrub_track is self.strip:
            self.queue_frame(t)
        elif playing:
            self.play()
        else:
            if index not in self.strip.folded:
                self.layers.select(-1, clip=True)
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
        self.layers.cancel_crop()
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
        target = self.preview_range()
        if not self.paused or self.play_range != target:
            self.position(round(self.strip.items[target[0]][1] * 1000))
        self.play()

    def preview_range(self):
        node = self.tree.currentItem()
        if node and node.group and node.end > node.start:
            return node.start, node.end
        row = self.items.currentRow()
        if 0 <= row < len(self.strip.items):
            return row, row + 1
        return 0, len(self.strip.items)

    def stop(self):
        self.paused = False
        self.invalidate_scrub()
        self.generation += 1
        self.cancel_preview()
        self.player.stop()
        first, end = self.preview_range()
        self.position(round(self.strip.items[first][1] * 1000) if end and not self.live else 0)
        if self.live:
            self.stop_event.set()
            self.play_state.setText("Stopping • Returning to playlist…")
        self.play_label()
        if not self.live:
            node = self.tree.currentItem()
            if node and node.group:
                self.tree.saved.display(node)
            elif self.items.currentItem():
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
            self.tree,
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
        self.show_library.update_publish()
        self.history_panel.setEnabled(not locked)
        self.keys.refresh()
        self.layers.setEnabled(not locked)
        self.tree.selection_changed()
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
        self.tree.saved.stop()
        self.play_range = self.preview_range()
        begin, limit = self.play_range
        if begin >= limit:
            return
        clips = self.strip.items
        finish = clips[limit - 1][1] + clips[limit - 1][2]
        start = max(self.strip.position, clips[begin][1])
        if start >= finish - 0.001:
            start = clips[begin][1]
        # Keep overlap inside the selection, never mix in adjacent clips.
        first = next(i for i in range(begin, limit) if clips[i][1] + clips[i][2] > start)
        relative_start = max(0, start - clips[first][1])
        items = items[first:limit]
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
            self.position(min(round(finish * 1000), round(start * 1000) + (count - 1) * 50))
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
                    self.position(round(finish * 1000))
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
        if self.live or (not self.sending and self.publish_stage != "upload"):
            return
        self.publish_bar.setValue(percent)
        self.publish_bar.setToolTip(f"{stage} • {percent}%")
        self.device.setText(f"{percent}%   •   {stage}   •   {self.display_name()}")

    def publish(self, path=None):
        if self.layers.crop_editor is not None and not path:
            self.status.setText("Apply or cancel the crop before publishing.")
            return
        if self.closing or self.publish_stage or self.live or self.sending:
            return
        if not self.profile:
            self.status.setText("Add a display in Settings before publishing.")
            return
        if (self.online_job and not self.reading_display) or not self.toggle.isEnabled():
            self.status.setText("Wait for the current display operation to finish.")
            return
        # Capture all editable data now, before the first asynchronous check.
        # The worker never reads the live Qt tree or the user's later edits.
        snapshot = None if path else deepcopy(self.project_data())
        if snapshot is not None:
            if not snapshot["items"]:
                self.status.setText("Choose a nonempty show of up to ten minutes.")
                return
            self.save_working()
        request = (self.profile["wifi"], snapshot, path)
        if self.connecting or self.reading_display:
            self.queue_publish(request)
        elif not self.guard or self.guard.poll() is not None:
            self.queue_publish(request)
            self.connect_for_publish()
        elif not self.profile["serial"]:
            self.queue_publish(request)
            self.refresh()
        else:
            self.check_publish(request, reconnect=True)

    def queue_publish(self, request):
        self.pending_publish = request
        self.set_publish_stage("connect")
        self.clear_live.setEnabled(False)
        self.status.setText(f"Connecting to {self.display_name()} before publishing…")

    def cancel_pending_publish(self, reason):
        if self.pending_publish:
            self.pending_publish = None
            self.set_publish_stage(None)
            self.status.setText("Publish stopped • " + reason)

    def connect_for_publish(self):
        if self.closing or not self.pending_publish:
            return
        if not self.profile or self.profile["wifi"] != self.pending_publish[0]:
            self.cancel_pending_publish("The selected display changed.")
            return
        try:
            self.connect_fan()
        except OSError as exc:
            self.toggle.setText("Connect to fan")
            self.cancel_pending_publish(str(exc))

    def continue_publish(self):
        request = self.pending_publish
        if not request or self.closing:
            return
        if (not self.profile or self.profile["wifi"] != request[0]
                or not self.profile["serial"] or not self.guard or self.guard.poll() is not None):
            self.cancel_pending_publish("Display connection unavailable.")
            return
        self.pending_publish = None
        self.check_publish(request, reconnect=False)

    def reconnect_for_publish(self, guard):
        if self.closing or guard is not self.guard or not self.pending_publish:
            return
        if guard.poll() is None:
            QTimer.singleShot(200, self, lambda: self.reconnect_for_publish(guard))
        elif guard.returncode:
            self.cancel_pending_publish("Check Wi-Fi before trying again.")
        else:
            self.connect_for_publish()

    def check_publish(self, request, *, reconnect):
        _, snapshot, path = request
        library = self.library
        display_name = self.display_name()

        def prepare():
            project = snapshot
            if path:
                project = load_saved(path, library)
                validate(project)
                project["name"] = str(project.get("name") or Path(path).stem)
            try:
                result = playlist()
            except WifiDisconnected:
                if not reconnect:
                    raise
                return None
            backup = live_backup(library, *result, display_name) if result[0] else None
            keep = 0
            if result[0] and project.get("items"):
                try:
                    keep, _ = publish_inputs(library, project, result[0], display_name)
                except FileNotFoundError:
                    pass  # The review dialog lists missing local sources.
            return result, project, backup, keep

        def checked(data):
            if data is None:
                # Only retry a lost Wi-Fi session before any changes are approved.
                self.queue_publish(request)
                self.connected = False
                self.leave()
                self.reconnect_for_publish(self.guard)
            else:
                self.status.setText("Live playlist checked")
                self.review_publish(*data)

        self.publish_timeout.stop()
        self.publish_bar.hide()
        self.online(
            prepare, checked,
            "Checking the current live show…", publish_stage="check",
        )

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

    def confirm_removal(self, entries, note, publish_name=None, duration=None, count=None, *, keep=0):
        box = QMessageBox(self)
        removed = len(entries) - keep
        target = f"{self.display_name()} ({self.profile['serial']})"
        box.setIcon(QMessageBox.Warning if removed else QMessageBox.Question)
        box.setWindowTitle("Publish show" if publish_name else "Clear show")
        box.setTextFormat(Qt.PlainText)
        if publish_name:
            box.setText(f"Publish “{publish_name}” ({duration:g} s) to {target}?")
            detail = f"Keep {keep}  •  Remove {removed}  •  Upload {count - keep}"
            if keep == count == len(entries):
                detail += "\n\nThe live files already match. Playback will restart at the first clip."
            elif removed:
                detail += "\n\nSpinShow saves the outgoing show locally and prepares the new files first. Removal is permanent. An interrupted transfer can leave an incomplete or empty playlist."
            else:
                detail += "\n\nSpinShow will append the new clips and start playback from the first clip."
        else:
            box.setText(f"Stop the current show and permanently remove all {len(entries)} files from {target}?")
            detail = "This cannot be undone. Files on this PC will be kept."
        box.setInformativeText(detail + note)
        box.setDetailedText("\n".join(
            f"{'Keep' if i <= keep else 'Remove'} • {i}. {title} ({seconds}s)"
            for i, (title, _, seconds) in enumerate(entries, 1)
        ))
        yes = box.addButton(
            "Publish" if publish_name else "Clear show",
            QMessageBox.DestructiveRole if removed else QMessageBox.AcceptRole,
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

    def review_publish(self, result, snapshot=None, backup=None, keep=0):
        entries, state = result
        self.found(result)
        # Selection limits local playback only. Publish always reads the full document.
        project = snapshot if snapshot is not None else deepcopy(self.project_data())
        items = project_sequence(self.library, project)
        duration = plan(items)[1]
        if not items or duration > 600:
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
                _, saved, missing_count = backup or live_backup(
                    self.library, entries, state, self.display_name()
                )
            except (OSError, ValueError) as exc:
                self.status.setText(str(exc))
                return
            if saved:
                note = f"\n\nLive already saved as {saved.name}."
            if missing_count:
                note += f"\n\n{missing_count} Live clips have no local media. Only their references can be saved. Removing them will delete the fan’s copies."
        name = project["name"].strip() or "My show"
        name = name.encode()[:86].decode(errors="ignore").strip()
        if entries:
            if not self.confirm_removal(entries, note, name, duration, len(items), keep=keep):
                return
        else:
            box = QMessageBox(self)
            box.setWindowTitle("Publish to " + self.display_name())
            box.setTextFormat(Qt.PlainText)
            box.setText(
                f"Publish the entire show “{name}” to {self.display_name()} ({self.profile['serial']}) and make it the live loop?"
            )
            box.setInformativeText(
                f"Save the show locally if needed and upload {len(items)} separate files ({duration:g} s) in timeline order."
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
        project["name"] = name
        entries = self.entries.copy()
        self.publish_timeout.stop()
        library = self.library
        report = self.publishing.emit
        destination = Path(self.tmp.name)
        display_name = self.display_name()
        self.online(
            lambda: publish_show(
                library,
                project,
                items,
                destination,
                entries,
                progress=report,
                expected_state=state,
                replace=bool(entries),
                reviewed_keep=keep,
                display_name=display_name,
            ),
            lambda result: self.found(result, started=True),
            "Preparing show • 0%", publish_stage="upload",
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
        whole = self.view.whole and self.view.item is self.items.currentItem()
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
        data = item.data(CLIP_DATA) or {}
        timing = item.data(Qt.UserRole + 1)
        color = self.color()

        def load_images():
            images = [
                read_image(file, tail[0] if tail else 0, tail[7:], side, duration)
                for file, tail, _ in selected_rows
            ]
            composite = None
            if data.get("stack") or any(g["stack"] for g in data.get("groups", [])):
                from scrub import decode
                clip = sequence_item(path, timing, selected_rows[1:], color, data)
                composite = decode(path, Path(path).stat().st_mtime_ns, side, color,
                                   clip[6:], 0, clip[5], duration)
            return images, composite

        self.run(
            load_images,
            lambda image: (
                self.view.edit(image[0], item, image[1], whole)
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
        if guard is not self.guard or self.closing:
            return
        if self.guard.stdin.closed:
            self.cancel_pending_publish("Connection closed.")
            return
        if not select.select([self.guard.stdout], [], [], 0)[0]:
            QTimer.singleShot(200, self, lambda: self.poll_network(guard))
            return
        self.connecting = False
        self.selector.setEnabled(not self.pending_publish)
        line = self.guard.stdout.readline().strip()
        if line == "ready":
            self.refresh()
        else:
            self.cancel_pending_publish(line or "Wi-Fi connection failed.")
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
        if self.closing or self.connecting or (not self.toggle.isEnabled() and not self.pending_publish):
            return
        if not self.guard or self.guard.stdin.closed or self.guard.poll() is not None:
            self.cancel_pending_publish("Connection closed.")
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
        if self.pending_publish:
            self.continue_publish()
            return
        self.online(playlist, self.found, "Reading the MS52 playlist…")


if __name__ == "__main__":
    if "--trace-clock" in sys.argv:
        import logging

        logging.basicConfig()
        logging.getLogger("spinshow.clock").setLevel(logging.DEBUG)
    from PySide6.QtGui import QIcon

    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("spinshow.png"))))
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
