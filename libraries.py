"""Reusable editable clip packages and local show browsing."""

from pathlib import Path
from PySide6.QtCore import Qt, QSize, QMimeData, QUrl, QBuffer, QIODevice
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QInputDialog,
    QMessageBox,
    QLabel,
)
from composition import background, extra_rows, sequence_item
from packages import write_package, metadata
from showstore import safe_name
from library import read_json
from icons import Action, icon
from timeline import plan
from scrub import render_frame


def clip_document(project, index, name):
    doc = dict(
        name=name,
        items=[project["items"][index]],
        fit=project["fit"],
        padding=background(project, index) or project.get("padding", "clear"),
    )
    if project.get("clip_data") and project["clip_data"][index]:
        doc["clip_data"] = [project["clip_data"][index]]
    if project.get("layer_names") and project["layer_names"][index]:
        doc["layer_names"] = [project["layer_names"][index]]
    extra = extra_rows(project, index)
    if extra:
        doc["layers"] = [extra]
    return doc


def save_clip(library, project, index, name, replace=None):
    doc = clip_document(project, index, name)
    extra = extra_rows(doc, 0)
    root = library.shows.parent / "Clip Library"
    root.mkdir(parents=True, exist_ok=True)
    title = safe_name(name)
    path = root / (title + ".spinclip")
    n = 1
    while path.exists():
        n += 1
        path = root / f"{title} ({n}).spinclip"
    if replace:
        path = Path(replace)
        if path.suffix.lower() != ".spinclip":
            raise ValueError("Select a SpinShow clip.")
    file, times, _ = doc["items"][0]
    items = [
        sequence_item(
            library.local_source(file),
            times,
            extra,
            clip_data=doc.get("clip_data", [{}])[0],
        )
    ]
    thumb = None
    try:
        color = doc["padding"]
        image = render_frame(
            items,
            plan(items)[0],
            min(times[0] * 0.4, 1),
            doc["fit"] == 0,
            color,
        )
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        image.scaled(128, 128, Qt.KeepAspectRatio, Qt.SmoothTransformation).save(
            buf, "PNG"
        )
        thumb = bytes(buf.data())
    except Exception:
        pass
    return write_package(path, doc, library, thumb=thumb)


class PackageList(QListWidget):
    def mimeData(self, items):
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(i.data(Qt.UserRole)) for i in items])
        return data

    def supportedDropActions(self):
        return Qt.CopyAction


class Browser(QWidget):
    def __init__(self, w, clip):
        super().__init__()
        self.w = w
        self.clip = clip
        self.root = w.shows.parent / "Clip Library" if clip else w.shows
        self.root.mkdir(parents=True, exist_ok=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText(
            "Search saved clips" if clip else "Search saved shows"
        )
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        layout.addWidget(self.search)
        self.list = PackageList()
        self.list.setDragEnabled(True)
        self.list.setDefaultDropAction(Qt.CopyAction)
        self.list.setIconSize(QSize(42, 42) if clip else QSize(28, 28))
        self.list.setTextElideMode(Qt.ElideMiddle)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemActivated.connect(lambda _: self.open_selected())
        self.list.currentRowChanged.connect(self.selection)
        layout.addWidget(self.list)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.count = QLabel()
        bar.addWidget(self.count)
        bar.addStretch()

        def action(name, fn):
            b = Action(name)
            b.clicked.connect(lambda: fn())
            bar.addWidget(b)
            return b

        action("Refresh library", self.refresh)
        action("Save clip" if clip else "Save Show", self.save)
        self.open_button = action(
            "Insert clip" if clip else "Load Show", self.open_selected
        )
        self.open_button.setEnabled(False)
        if not clip:
            self.chain_button = action("Chain show", self.chain_selected)
            self.chain_button.setEnabled(False)
            self.chain_button.setToolTip(
                "Append this show to Preview as an editable copy"
            )

            self.publish_button = action("Publish", self.publish_selected)
            self.publish_button.setObjectName("publish")
            self.publish_button.setFixedSize(53, 30)
            self.publish_button.setToolTip(
                "Publish the selected saved show to the active display after confirmation • Keep Preview unchanged"
            )
            self.publish_button.setEnabled(False)
            self.list.itemSelectionChanged.connect(self.update_publish)

    def selected_show(self):
        selected = self.list.selectedItems()
        if len(selected) == 1 and not selected[0].isHidden():
            return selected[0].data(Qt.UserRole)

    def update_publish(self):
        self.publish_button.setEnabled(not self.w.publish_stage and bool(self.selected_show()))

    def publish_selected(self):
        path = self.selected_show()
        if path:
            self.w.publish(path)

    def chain_selected(self):
        item = self.list.currentItem()
        if item and not item.isHidden():
            self.w.tree.chain_show(item.data(Qt.UserRole))

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def selection(self, index):
        self.open_button.setEnabled(index >= 0 and not self.list.item(index).isHidden())
        if not self.clip:
            self.chain_button.setEnabled(self.open_button.isEnabled())
            self.update_publish()

    def filter(self, *_):
        key = self.search.text().casefold()
        visible = []
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(key not in item.text().casefold())
            if not item.isHidden():
                visible.append(i)
        if self.list.currentRow() not in visible:
            self.list.setCurrentRow(visible[0] if self.clip and visible else -1)
        self.count.setText(f"{len(visible)} " + ("clips" if self.clip else "shows"))
        self.selection(self.list.currentRow())

    def refresh(self, preferred=None):
        if not preferred and self.list.currentItem() and self.list.currentItem().isSelected():
            preferred = self.list.currentItem().data(Qt.UserRole)
        self.list.clear()
        if self.clip:
            paths = list(self.root.glob("*.spinclip"))
        else:
            paths = set(self.w.library.saved_paths())
            paths.update(self.root.glob("*/Working copy.json"))
            for catalog in (self.root.parent / "Displays").glob("*/shows.json"):
                paths.update(
                    Path(p)
                    for p in read_json(catalog).get("paths", [])
                    if isinstance(p, str)
                    and p.endswith((".spinshow", ".fanstudio"))
                    and Path(p).is_file()
                )
        existing = {p.resolve() for p in paths if p.is_file()}
        for path in sorted(existing, key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                doc, thumbnail = (
                    metadata(path, True)
                    if path.suffix in (".spinshow", ".spinclip")
                    else (read_json(path), None)
                )
                items = doc["items"]
                if not items:
                    continue
                title = path.stem if self.clip else doc.get("name") or path.parent.name
                if self.clip:
                    n = len(extra_rows(doc, 0)) + 1
                    detail = (
                        f"{n} layer"
                        + ("s" if n != 1 else "")
                        + f"   ·   {items[0][1][0]:g} s"
                    )
                else:
                    total = plan([(p, *t) for p, t, _ in items])[1]
                    detail = f"{len(items)} clips   ·   {total:g} s" + (
                        "   ·   Autosave" if path.suffix == ".json" else ""
                    )
            except Exception:
                continue
            pic = icon("Insert clip" if self.clip else "Load Show")
            if thumbnail:
                pix = QPixmap()
                if pix.loadFromData(thumbnail, "PNG"):
                    pic = QIcon(pix)
            item = QListWidgetItem(pic, f"{title}\n{detail}")
            item.setToolTip(str(path))
            item.setData(Qt.UserRole, str(path))
            self.list.addItem(item)
            if preferred and path == Path(preferred).resolve():
                self.list.setCurrentItem(item)
        self.filter()

    def save(self, replace=None):
        w = self.w
        if w.live or w.sending:
            return
        if not self.clip:
            w.save_project()
            self.refresh()
            return
        i = w.items.currentRow()
        if i < 0 or w.busy:
            w.status.setText("Select a Preview clip and wait for it to load.")
            return
        if replace:
            if (
                QMessageBox.question(
                    w,
                    "Save clip",
                    f"Replace the standalone clip at {replace}? Saved shows will stay unchanged.",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                != QMessageBox.Yes
            ):
                return
            name, ok = Path(replace).stem, True
        else:
            name, ok = QInputDialog.getText(
                w,
                "Save clip to library",
                "Clip name",
                text=Path(w.tree.editable_name(w.tree.leaves[i])).stem,
            )

        if not ok or not name.strip():
            return
        project = w.tree.saved.document()
        uid = project["clip_ids"][i]
        library = w.library

        def saved(path):
            w.tree.saved.link(uid, path)
            self.search.clear()
            self.refresh(path)
            w.status.setText("Saved clip • " + path.stem)

        w.run(
            lambda: save_clip(library, project, i, name.strip(), replace),
            saved,
            "Saving clip and layer files…",
        )

    def open_selected(self):
        w = self.w
        if w.live or w.sending or not self.list.currentItem():
            return
        path = self.list.currentItem().data(Qt.UserRole)
        if not self.clip:
            if w.open_project(path):
                self.refresh(path)
            return
        at, chain = w.tree.destination()
        w.insert([path], at, chain=chain)
