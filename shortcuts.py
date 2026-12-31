"""Keyboard commands scoped to the editor, with local timeline history."""

from collections import deque
from pathlib import Path

from PySide6.QtCore import QObject, QEvent, QTimer, Qt, QMimeData
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import QApplication, QAbstractSpinBox, QMessageBox
from icons import Action
from layers import BACKGROUND, LAYER_NAMES
from history import capture, CLIP_ID, Track
from dataclasses import replace


HELP = """<b>Preview</b><br>
Space &nbsp; Play or pause &nbsp; · &nbsp; Esc &nbsp; Stop<br>
← / → &nbsp; Seek one second &nbsp; · &nbsp; Shift &nbsp; Five seconds<br>
, / . &nbsp; Step one frame &nbsp; · &nbsp; Home / End &nbsp; First / last frame<br>
Up / Down &nbsp; Select previous / next clip<br><br>
<b>Clips</b><br>
Enter or F2 &nbsp; Edit &nbsp; · &nbsp; Delete &nbsp; Remove with confirmation<br>
Ctrl + Up / Down &nbsp; Move the selected clip<br>
Ctrl + C / X / V &nbsp; Copy, cut or paste &nbsp; · &nbsp; Ctrl + D &nbsp; Duplicate<br>
Ctrl + Z &nbsp; Undo &nbsp; · &nbsp; Ctrl + Shift + Z or Ctrl + Y &nbsp; Redo<br><br>
<b>Shows</b><br>
Ctrl + N &nbsp; New show &nbsp; · &nbsp; Ctrl + , &nbsp; Settings<br>Ctrl + O &nbsp; Open &nbsp; · &nbsp; Ctrl + I &nbsp; Import media<br>
Ctrl + S &nbsp; Save &nbsp; · &nbsp; Ctrl + Shift + S &nbsp; Save as<br>
Ctrl + E &nbsp; Export video &nbsp; · &nbsp; Ctrl + T &nbsp; New text graphic<br><br>
Tab or Shift + Tab moves focus. Press Esc in an input to return to Preview.<br>
Timeline shortcuts apply to Preview. Publishing requires confirmation."""


class EditorKeys(QObject):
    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.saved_path = None
        self.clip = None
        self.pending = QTimer(self)
        self.pending.setSingleShot(True)
        self.pending.timeout.connect(self.record)
        self.reset()
        model = w.items.model()
        for signal in (
            model.rowsInserted,
            model.rowsRemoved,
            model.rowsMoved,
            model.dataChanged,
            w.snap.valueChanged,
            w.title.editingFinished,
            w.mode.currentIndexChanged,
        ):
            signal.connect(self.changed)
        w.items.currentRowChanged.connect(self.selection)
        for widget in (w, w.items, w.strip, w.view, w.title, w.snap, *w.timing):
            widget.installEventFilter(self)
        for widget in (w.strip, w.view):
            widget.setFocusPolicy(Qt.StrongFocus)
        w.strip.setAccessibleName("Preview timeline")
        w.view.setAccessibleName("Preview canvas")
        w.items.setAccessibleName("Preview clips")
        w.title.setAccessibleName("Show name")
        w.title.returnPressed.connect(lambda: w.strip.setFocus())
        for b in w.findChildren(Action):
            b.setFocusPolicy(Qt.TabFocus)
        for key, fn in (
            ("F1", self.help),
            ("Ctrl+N", w.new_show),
            ("Ctrl+,", w.settings_dialog),
            ("Ctrl+O", w.open_project),
            ("Ctrl+S", lambda: w.save_project(self.saved_path)),
            ("Ctrl+Shift+S", w.save_project),
            ("Ctrl+I", w.add),
            ("Ctrl+E", w.export),
            ("Ctrl+T", w.lettering),
        ):
            shortcut = QShortcut(QKeySequence(key), w)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(lambda fn=fn: self.command(fn))
        w.items.setFocus()

    def command(self, fn):
        if self.w.live or self.w.sending or self.w.scrub_track:
            return
        focused = QApplication.focusWidget()
        if isinstance(focused, QAbstractSpinBox):
            focused.interpretText()
        fn()

    def help(self):
        QMessageBox.information(self.w, "Keyboard shortcuts", HELP)

    def reset(self, path=None):
        self.pending.stop()
        self.saved_path = (
            str(path) if path and Path(path).suffix == ".spinshow" else None
        )
        self.limit = self.w.config.get("history_size", 60)
        self.back = deque(maxlen=self.limit)
        self.forward = deque(maxlen=self.limit)
        self.current = capture(self.w, None, self.limit)
        self.pending.stop()
        self.refresh()

    def refresh(self):
        self.w.history_panel.update_history(self)

    def resize_history(self, limit):
        self.limit = limit
        self.back = deque((s.limited(limit) for s in self.back), maxlen=limit)
        self.forward = deque((s.limited(limit) for s in self.forward), maxlen=limit)
        self.current = self.current.limited(limit)
        self.refresh()

    def selection(self, index):
        if not self.pending.isActive():
            self.current.row = index
            self.refresh()

    def changed(self, *_):
        self.pending.start(0)

    def record(self):
        self.pending.stop()
        if self.w.strip.action == "trim" or self.w.view.drag:
            self.pending.start(80)
            return
        new = capture(self.w, self.current, self.limit)
        self.pending.stop()
        if self.current.project != new.project or self.current.ids != new.ids:
            self.back.append(self.current)
            self.forward.clear()
            self.current = new
        else:
            self.current.row = new.row
        self.refresh()

    def history(self, redo, clip=False):
        self.jump(None, clip, 1 if redo else -1)

    def jump(self, target, clip=False, delta=0):
        w = self.w
        if w.sending or w.live or w.scrub_track or w.strip.action or w.view.drag:
            return
        self.record()
        row = self.current.row
        if clip:
            if not 0 <= row < len(self.current.ids):
                return
            uid = self.current.ids[row]
            track = self.current.tracks[uid]
            if target is None:
                target = track.cursor + delta
            if not 0 <= target < len(track.versions) or target == track.cursor:
                return
            (path, timing, design), extra, bg, names, _ = track.versions[target]
            stack = [[path, timing[4:], design], *extra]
            item = w.items.currentItem()
            item.setData(LAYER_NAMES, names or None)
            item.setData(BACKGROUND, bg)
            item.setData(Qt.UserRole + 1, timing)
            w.layers.write(stack, min(max(w.layers.index, 0), len(stack) - 1))
            w.selected()
            self.back.append(self.current)
            self.forward.clear()
            tracks = dict(self.current.tracks)
            tracks[uid] = Track(track.versions, target)
            self.current = replace(
                self.current,
                project=w.project_data(),
                tracks=tracks,
                label=f"Restore clip {row + 1} · step {target + 1}",
            )
        else:
            if target is None:
                target = len(self.back) + delta
            if not 0 <= target <= len(self.back) + len(self.forward) or target == len(
                self.back
            ):
                return
            while target < len(self.back):
                self.forward.append(self.current)
                self.current = self.back.pop()
            while target > len(self.back):
                self.back.append(self.current)
                self.current = self.forward.pop()
            w.title.setText(self.current.project["name"])
            w.restore_timeline(self.current.project, self.current.row)
            for i, uid in enumerate(self.current.ids):
                w.items.item(i).setData(CLIP_ID, uid)
        self.pending.stop()
        self.refresh()
        w.schedule_save()
        w.status.setText(
            "Restored " + ("clip" if clip else "show") + f" · Step {target + 1}"
        )

    def copy(self):
        item = self.w.items.currentItem()
        if not item:
            return
        self.clip = item.clone()
        mime = QMimeData()
        mime.setText(item.text())
        mime.setData("application/x-fan-studio-clip", b"1")
        QApplication.clipboard().setMimeData(mime)
        self.w.status.setText("Clip copied")

    def paste(self, duplicate=False):
        w = self.w
        row = w.items.currentRow() + 1
        if duplicate:
            item = w.items.currentItem()
        else:
            mime = QApplication.clipboard().mimeData()
            if not mime:
                return
            if mime.hasUrls():
                w.insert([u.toLocalFile() for u in mime.urls() if u.isLocalFile()], row)
                return
            item = (
                self.clip if mime.hasFormat("application/x-fan-studio-clip") else None
            )
        if not item:
            return
        duplicate_item = item.clone()
        duplicate_item.setData(CLIP_ID, None)
        w.items.insertItem(row, duplicate_item)
        w.sync()
        w.items.setCurrentRow(row)
        w.selected()

    def seek(self, t, frame_step=False):
        w = self.w
        if not w.strip.items:
            return
        last = max(0, w.strip.total - 0.05)
        t = round(max(0, min(t, last)), 3)
        index = max(i for i, clip in enumerate(w.strip.items) if clip[1] <= t)
        w.begin_scrub(w.strip)
        if frame_step:
            w.resume_after_drag = False
            w.paused = True
        w.seek(index, t)
        w.end_scrub()
        w.strip.track(t)

    def eventFilter(self, obj, event):
        if event.type() != QEvent.KeyPress:
            return False
        w = self.w
        if QApplication.activeModalWidget() or QApplication.activePopupWidget():
            return False
        key = event.key()
        mod = event.modifiers() & ~Qt.KeypadModifier
        if obj is w.title or isinstance(obj, QAbstractSpinBox):
            if key == Qt.Key_Escape:
                if isinstance(obj, QAbstractSpinBox):
                    obj.setValue(obj.value())
                w.strip.setFocus()
                return True
            return False
        if obj is w and QApplication.focusWidget() not in (
            None,
            w,
            w.items,
            w.strip,
            w.view,
        ):
            if key == Qt.Key_Escape and not w.sending:
                w.strip.setFocus()
                return True
            if not (key == Qt.Key_Escape and w.live):
                return False
        if w.live:
            if key == Qt.Key_Escape:
                w.stop()
                return True
            return False
        if w.sending or w.scrub_track or w.strip.action or w.view.drag:
            return False
        if event.isAutoRepeat() and key not in (
            Qt.Key_Left,
            Qt.Key_Right,
            Qt.Key_Up,
            Qt.Key_Down,
            Qt.Key_Comma,
            Qt.Key_Period,
        ):
            return True
        row = w.items.currentRow()
        if mod == Qt.ControlModifier:
            if key in (Qt.Key_Up, Qt.Key_Down):
                target = row + (1 if key == Qt.Key_Down else -1)
                if row >= 0 and 0 <= target < w.items.count():
                    w.reorder(row, target)
            elif key == Qt.Key_D:
                self.paste(True)
            elif key == Qt.Key_C:
                self.copy()
            elif key == Qt.Key_X:
                self.copy()
                w.remove()
            elif key == Qt.Key_V:
                self.paste()
            elif key in (Qt.Key_Z, Qt.Key_Y):
                self.history(key == Qt.Key_Y)
            else:
                return False
        elif mod == (Qt.ControlModifier | Qt.ShiftModifier) and key == Qt.Key_Z:
            self.history(True)
        elif mod in (Qt.NoModifier, Qt.ShiftModifier) and key in (
            Qt.Key_Left,
            Qt.Key_Right,
        ):
            self.seek(
                w.strip.position
                + (1 if key == Qt.Key_Right else -1)
                * (5 if mod == Qt.ShiftModifier else 1)
            )
        elif mod != Qt.NoModifier:
            return False
        elif key == Qt.Key_Space:
            w.toggle_play()
        elif key == Qt.Key_Escape:
            w.stop()
        elif key in (Qt.Key_Delete, Qt.Key_Backspace):
            w.remove()
        elif key in (Qt.Key_Enter, Qt.Key_Return, Qt.Key_F2):
            w.edit_current()
        elif key in (Qt.Key_Home, Qt.Key_End):
            self.seek(0 if key == Qt.Key_Home else w.strip.total)
        elif key in (Qt.Key_Comma, Qt.Key_Period):
            self.seek(
                w.strip.position + (0.05 if key == Qt.Key_Period else -0.05), True
            )
        elif key in (Qt.Key_Up, Qt.Key_Down):
            if w.items.count():
                w.items.setCurrentRow(
                    max(
                        0,
                        min(
                            w.items.count() - 1, row + (1 if key == Qt.Key_Down else -1)
                        ),
                    )
                )
        else:
            return False
        return True
