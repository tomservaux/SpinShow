"""Per-clip layer controls. Media is stored back to front, listed front first."""

from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QTreeWidget,
    QStyledItemDelegate,
    QTreeWidgetItem,
    QMenu,
    QMessageBox,
    QFileDialog,
    QLabel,
)
from icons import Action, icon
from graphics import Lettering
from motion import NAMES
from composition import STILLS
from uuid import uuid4
from cutout import cutouts, CutoutPreview
from clip_transform import DEFAULT

PATH = Qt.UserRole
TIMING = PATH + 1
DESIGN = PATH + 2
LAYERS = PATH + 3
BACKGROUND = PATH + 5
LAYER_NAMES = PATH + 6


def layer_names(item):
    return item.data(LAYER_NAMES) or [""] * (1 + len(item.data(LAYERS) or []))


def set_names(item, names):
    item.setData(LAYER_NAMES, names if any(names) else None)


def rows(item):
    if not item or not item.data(TIMING):
        return []
    return [
        [item.data(PATH), item.data(TIMING)[4:], item.data(DESIGN)],
        *(item.data(LAYERS) or []),
    ]


def display_name(index, path, design, custom):
    if custom:
        return custom
    suffix = Path(path).suffix.lower()
    kind = (
        "Text"
        if design
        else "GIF"
        if suffix == ".gif"
        else "Image"
        if suffix in STILLS
        else "Video"
    )
    return f"{kind} {index + 1}"


class LayerDelegate(QStyledItemDelegate):
    def setEditorData(self, editor, index):
        super().setEditorData(editor, index)
        if not index.data(Qt.UserRole):
            editor.setText(Path(index.data(Qt.ToolTipRole)).name)
            editor.selectAll()


class LayerList(QTreeWidget):
    def keyPressEvent(self, event):
        if self.state() == QTreeWidget.State.EditingState:
            return super().keyPressEvent(event)
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_F2, Qt.Key_Delete):
            if not event.isAutoRepeat() and self.currentItem():
                if event.key() == Qt.Key_Delete:
                    self.parentWidget().remove()
                else:
                    self.parentWidget().activate()
            return
        super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, event):
        node = self.itemAt(event.position().toPoint())
        if node and event.button() == Qt.LeftButton:
            self.setCurrentItem(node)
            self.parentWidget().activate()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event):
        if not self.itemAt(event.position().toPoint()):
            self.setCurrentItem(None)
            return
        super().mousePressEvent(event)


class LayerPanel(QWidget):
    def __init__(self, w, tabs, pane):
        super().__init__()
        self.w = w
        live = QWidget()
        live.setLayout(pane)
        pane.setContentsMargins(0, 3, 0, 0)
        self.tabs = tabs
        self.tabs.addTab(live, "Live")
        self.tabs.addTab(self, "Layers")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 3, 0, 0)
        layout.setSpacing(5)
        self.title = QLabel()
        self.title.setObjectName("previewTitle")
        layout.addWidget(self.title)
        self.list = LayerList()
        self.list.setItemDelegate(LayerDelegate(self.list))
        self.list.setHeaderHidden(True)
        self.list.setIndentation(16)
        self.list.setExpandsOnDoubleClick(False)
        self.list.setTextElideMode(Qt.ElideMiddle)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setAccessibleName("Clip layers, front to back")
        layout.addWidget(self.list)
        bar = QHBoxLayout()
        bar.setSpacing(4)
        layout.addLayout(bar)

        def button(name, fn):
            b = Action(name)
            bar.addWidget(b)
            b.clicked.connect(lambda: fn())
            return b

        self.plus = button("Add layer", self.menu)
        self.minus = button("Remove layer", self.remove)
        self.up = button("Raise layer", lambda: self.reorder(1))
        self.down = button("Lower layer", lambda: self.reorder(-1))
        bar.addStretch()
        self.all = button("Show all borders", lambda: self.select(-1))
        self.effects = button("Clip animation", w.animate_clip)
        self.effects.setToolTip("Add animations or effects to the selected layer")
        self.list.currentItemChanged.connect(self.changed)
        self.list.setEditTriggers(QTreeWidget.NoEditTriggers)

        self.list.itemChanged.connect(self.renamed)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.context)
        self.item = None
        self.refresh()

    @property
    def index(self):
        node = self.list.currentItem()
        if node is None:
            return -1
        return (
            self.list.topLevelItemCount()
            - 1
            - self.list.indexOfTopLevelItem(node.parent() or node)
        )

    @property
    def animation(self):
        node = self.list.currentItem()
        return node.parent().indexOfChild(node) if node and node.parent() else -1

    def activate(self, *_):
        if self.animation >= 0:
            self.w.animate_clip()
        else:
            if self.list.currentItem() and not self.w.live and not self.w.sending:
                self.list.editItem(self.list.currentItem(), 0)

    def renamed(self, node, *_):
        if node.parent() or not self.item:
            return
        index = self.list.topLevelItemCount() - 1 - self.list.indexOfTopLevelItem(node)
        name = node.text(0).strip()
        self.rename(index, name)
        value = self.name(index)
        self.list.blockSignals(True)
        node.setData(0, Qt.UserRole, layer_names(self.item)[index])
        node.setText(0, value)
        self.list.blockSignals(False)

    def name(self, index):
        path, _, design = rows(self.item)[index]
        return display_name(index, path, design, layer_names(self.item)[index])

    def rename(self, index, value):
        if self.w.live or self.w.sending or self.item is not self.w.items.currentItem():
            return
        names = layer_names(self.item)
        value = value.strip()
        if value == Path(rows(self.item)[index][0]).name:
            value = ""
        if value != self.name(index):
            names[index] = value
            set_names(self.item, names)
            self.w.schedule_save()

    def refresh(self, index=None):
        item = self.w.items.currentItem()
        stack = rows(item)
        same = item is self.item
        effect = self.animation if same and index is None else -1
        if index is None:
            index = self.index if same else (0 if len(stack) == 1 else -1)
        collapsed = set()
        if same:
            for r in range(self.list.topLevelItemCount()):
                node = self.list.topLevelItem(r)
                if node.childCount() and not node.isExpanded():
                    collapsed.add((r, node.toolTip(0)))
        self.item = item
        self.list.blockSignals(True)
        self.list.clear()
        names = layer_names(item) if item else []
        for r, (path, tail, design) in enumerate(reversed(stack)):
            custom = names[-1 - r]
            entry = QTreeWidgetItem(
                self.list, [display_name(len(stack) - 1 - r, path, design, custom)]
            )
            entry.setData(0, Qt.UserRole, custom)
            entry.setFlags(entry.flags() | Qt.ItemIsEditable)
            entry.setIcon(0, icon("Text graphic" if design else "Add media"))
            entry.setToolTip(0, path)
            for k in tail[7::5]:
                child = QTreeWidgetItem(entry, [NAMES[int(k)]])
                child.setIcon(0, icon("Clip animation", "#72cab5"))
                child.setToolTip(0, "Double-click to edit " + child.text(0))
            entry.setExpanded((r, path) not in collapsed)
        self.select(index, effect)
        self.list.blockSignals(False)
        self.buttons()

    def buttons(self):
        n = self.list.topLevelItemCount()
        i = self.index
        self.title.setText(
            f"CLIP {self.w.items.currentRow() + 1}   /   {n} layer{'s' if n != 1 else ''}"
            if n
            else "Select a Preview clip"
        )
        stack = rows(self.w.items.currentItem())
        can_cut = (
            0 <= i < len(stack)
            and not stack[i][2]
            and Path(self.w.library.local_source(stack[i][0])).suffix.lower() in STILLS
        )
        self.w.background_button.setEnabled(can_cut and self.isEnabled())
        effect = self.animation
        branch = effect >= 0
        self.minus.setText("Remove animation" if branch else "Remove layer")
        self.up.setText("Move animation up" if branch else "Raise layer")
        self.down.setText("Move animation down" if branch else "Lower layer")
        self.minus.setEnabled(branch or (n > 1 and i >= 0))
        self.up.setEnabled(effect > 0 if branch else 0 <= i < n - 1)
        self.down.setEnabled(
            effect + 1 < self.list.currentItem().parent().childCount()
            if branch
            else i > 0
        )
        self.all.setEnabled(i >= 0)
        self.effects.setEnabled(i >= 0)
        for b in (
            self.w.edit_button,
            self.w.animate_button,
            self.w.center_button,
            self.w.reset_button,
        ):
            b.setEnabled(i >= 0 and self.isEnabled())
        for b in (
            self.w.media_layer,
            self.w.text_layer,
            self.w.save_clip_button,
            self.w.duplicate_button,
            self.w.delete_button,
        ):
            b.setEnabled(bool(n) and self.isEnabled())

    def select(self, index, effect=-1):
        node = (
            self.list.topLevelItem(self.list.topLevelItemCount() - 1 - index)
            if index >= 0
            else None
        )
        if node and 0 <= effect < node.childCount():
            node = node.child(effect)
        self.list.setCurrentItem(node)

    def change_animation(self, step=0):
        i, j = self.index, self.animation
        stack = rows(self.w.items.currentItem())
        if i < 0 or j < 0 or self.w.live or self.w.sending:
            return
        tail = stack[i][1]
        from motion import motions

        effects = motions(tail[7:])
        if not 0 <= j + step < len(effects):
            return
        current = effects.pop(j)
        if step:
            effects.insert(j + step, current)
        tail[7:] = [v for effect in effects for v in effect]
        self.write(stack, i)
        self.select(i, j + step if step else -1)

    def changed(self, *_):
        self.buttons()
        w = self.w
        if w.live or w.sending:
            return
        if w.view.source is not None and w.view.item is self.item:
            w.view.select_layer(self.index)
        elif self.item:
            w.cancel_preview()
            w.preview()

    def context(self, pos):
        self.list.setCurrentItem(self.list.itemAt(pos))
        if self.animation >= 0:
            menu = QMenu(self)
            menu.addAction("Edit animation", self.activate)
            menu.addAction("Remove animation", self.remove)
            menu.exec(self.list.viewport().mapToGlobal(pos))
            menu.deleteLater()
            return
        self.menu(self.list.viewport().mapToGlobal(pos))

    def menu(self, pos=None):
        menu = QMenu(self)
        media = menu.addAction(icon("Add media"), "Add Image or Video")
        text = menu.addAction(icon("Text graphic"), "Add Text")
        if pos and self.index >= 0:
            menu.addSeparator()
            menu.addAction("Edit layer", self.w.edit_current)
            menu.addAction("Rename layer", self.activate)
            menu.addAction("Animate layer", self.w.animate_clip)
            if self.list.topLevelItemCount() > 1:
                menu.addAction("Remove layer", self.remove)
        action = menu.exec(pos or self.plus.mapToGlobal(self.plus.rect().bottomLeft()))
        menu.deleteLater()
        if action == media:
            self.add_media()
        elif action == text:
            self.text()

    def write(self, stack, index, reload=True):
        item = self.w.items.currentItem()
        if not stack or not item or self.w.live or self.w.sending:
            return
        names = layer_names(item)
        set_names(item, (names + [""] * len(stack))[: len(stack)])
        path, tail, design = stack[0]
        item.setText(("↗ " if path.startswith("ms52://") else "") + Path(path).name)
        item.setToolTip(path)
        item.setData(PATH, path)
        item.setData(TIMING, item.data(TIMING)[:4] + tail)
        item.setData(DESIGN, design)
        item.setData(LAYERS, stack[1:] or None)
        self.refresh(index)
        self.w.sync()
        self.buttons()
        self.w.position(round(self.w.strip.items[self.w.items.currentRow()][1] * 1000))
        if reload:
            self.w.preview()

    def add_media(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Add Image or Video",
            "",
            "Media (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.mp4 *.mkv *.webm *.mov *.avi *.m4v *.JPG *.PNG *.MP4)",
        )
        if files:
            self.append(files)

    def append(self, files, design=None):
        w = self.w
        if not files or w.live or w.sending:
            return
        for group in self.w.docks.groups:
            if group.indexOf(self) >= 0:
                group.setCurrentWidget(self)
        if not w.items.currentItem():
            w.insert(files[:1])
            if design:
                w.items.currentItem().setData(DESIGN, design)
            files = files[1:]
            self.refresh(0)
        stack = rows(w.items.currentItem())
        if not files:
            return
        stack.extend([[file, [0, 0.65, *DEFAULT[1:]], design] for file in files])
        self.write(stack, len(stack) - 1)

    def text(self, edit=False):
        w = self.w
        if w.live or w.sending:
            return
        w.cancel_preview()
        stack = rows(w.items.currentItem())
        index = self.index
        dlg = Lettering(w)
        if edit:
            dlg.load(stack[index][2])
            dlg.setWindowTitle("Edit text · " + Path(stack[index][0]).name)
            dlg.layer_name.setText(self.name(index))
            dlg.name_label.show()
            dlg.layer_name.show()
        dlg.text.setFocus()
        if dlg.exec():
            if edit:
                self.rename(index, dlg.layer_name.text())
                stack[index] = [dlg.path, stack[index][1], dlg.settings()]
                self.write(stack, index)
            else:
                self.append([dlg.path], dlg.settings())
        dlg.timer.stop()
        dlg.deleteLater()

    def cutout(self):
        w = self.w
        index = self.index
        item = w.items.currentItem()
        stack = rows(item)
        if index < 0 or w.live or w.sending or not w.background_button.isEnabled():
            return
        if w.busy:
            w.status.setText("Wait for the current operation to finish.")
            return
        source = Path(w.library.local_source(stack[index][0]))
        w.cancel_preview()

        def done(options):
            if (
                w.items.currentItem() is not item
                or rows(item) != stack
                or w.sending
                or w.live
            ):
                w.status.setText("Layer changed • Background removal canceled")
                return
            dlg = CutoutPreview(w, options)
            if dlg.exec():
                try:
                    folder = w.store.directory(w.project_data()) / "Clips"
                    folder.mkdir(parents=True, exist_ok=True)
                    path = folder / f"{source.stem[:40]} cutout {uuid4().hex[:8]}.png"
                    dlg.result_image().save(path)
                    stack[index][0] = str(path)
                    self.write(stack, index)
                except OSError as exc:
                    w.status.setText(str(exc))
            dlg.deleteLater()

        w.run(lambda: cutouts(source), done, "Removing image background locally…")

    def reset_pose(self, center):
        stack = rows(self.w.items.currentItem())
        i = self.index
        if i < 0:
            return
        tail = stack[i][1]
        from clip_transform import geometry

        pose = list(geometry(tail[1:])) if center else list(DEFAULT)
        pose[1:3] = [0, 0]
        offset = tail[0] if tail else 0
        stack[i][1] = (
            [offset, *pose, *tail[7:]]
            if offset or tuple(pose) != DEFAULT or tail[7:]
            else []
        )
        self.write(stack, i)

    def remove(self):
        if self.animation >= 0:
            return self.change_animation()
        stack = rows(self.w.items.currentItem())
        i = self.index
        if i < 0 or len(stack) < 2:
            return
        if (
            QMessageBox.question(
                self,
                "Remove layer",
                f"Remove {self.name(i)} from this clip? The source file will be kept.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        names = layer_names(self.item)
        names.pop(i)
        set_names(self.item, names)
        stack.pop(i)
        self.write(stack, min(i, len(stack) - 1))

    def reorder(self, direction):
        if self.animation >= 0:
            return self.change_animation(-direction)
        stack = rows(self.w.items.currentItem())
        i = self.index
        j = i + direction
        if i < 0 or not 0 <= j < len(stack):
            return
        if 0 in (i, j) and stack[0][0].startswith("ms52://"):
            local = self.w.library.local_source(stack[0][0])
            if not Path(local).is_file():
                self.w.status.setText(
                    "Link the display original before reordering layers."
                )
                return
            stack[0][0] = local
        names = layer_names(self.item)
        names[i], names[j] = names[j], names[i]
        set_names(self.item, names)
        stack[i], stack[j] = stack[j], stack[i]
        self.write(stack, j)
