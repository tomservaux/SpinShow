"""Session history. Clip identity follows its item, even after reordering."""

from dataclasses import dataclass, replace
from uuid import uuid4
from pathlib import Path
from datetime import datetime
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QListWidget
from icons import Action
from composition import extra_rows, background

CLIP_ID = Qt.UserRole + 4


@dataclass(frozen=True)
class Track:
    versions: tuple
    cursor: int

    def trim(self, limit):
        if len(self.versions) <= limit + 1:
            return self
        first = max(0, self.cursor - limit)
        return Track(self.versions[first : first + limit + 1], self.cursor - first)


@dataclass
class Revision:
    project: dict
    row: int
    ids: tuple
    tracks: dict
    label: str

    def limited(self, limit):
        return replace(self, tracks={k: v.trim(limit) for k, v in self.tracks.items()})


def describe(old, new):
    (a, t, d), layers, old_bg, old_names, _ = old
    (b, u, e), more, bg, names = new
    if b != a and Path(b).parent.name == "Flattened":
        return "Flatten clip"
    if old_names[1].get("pose") != names[1].get("pose"):
        return "Transform all layers"
    if old_bg != bg:
        return "Clip background"
    if len(layers) != len(more):
        return "Add layer" if len(more) > len(layers) else "Remove layer"
    if t[:4] != u[:4]:
        return "Timing or fade"
    if [a] + [x[0] for x in layers] != [b] + [x[0] for x in more]:
        before = [a] + [x[0] for x in layers]
        after = [b] + [x[0] for x in more]
        if sorted(before) == sorted(after):
            return "Reorder layers"
        return (
            "Remove background"
            if any(" cutout " in name for name in set(after) - set(before))
            else "Change media or text"
        )
    for i, ((_, tail, design), (_, other, modified)) in enumerate(
        zip([(a, t[4:], d), *layers], [(b, u[4:], e), *more])
    ):
        if design != modified:
            return "Edit text"
        if tail == other:
            continue
        if tail[7:] != other[7:]:
            return "Layer animation"
        if tail[0:1] != other[0:1] and (tail or [0])[0] != (other or [0])[0]:
            return "Trim clip"
        from clip_transform import geometry

        old_pose = geometry(tail[1:])
        pose = geometry(other[1:])
        if pose[5] != old_pose[5]:
            return f"Rotate {pose[5]:g}°"
        if pose[0] != old_pose[0]:
            return f"Scale {pose[0]:.0%}"
        if pose[3:5] != old_pose[3:5]:
            return "Skew layer"
        return "Move layer"
    if old_names[1].get("clip") != names[1].get("clip"):
        return "Rename clip"
    if old_names[1].get("groups") != names[1].get("groups"):
        return "Layer groups"
    if old_names[1].get("stack") != names[1].get("stack"):
        return "Clip effects"
    if old_names[1] != names[1]:
        return "Rename animation or effect"
    if old_names != names:
        return "Rename layer"
    return "Edit clip"


def capture(w, previous, limit):
    project = w.project_data()
    ids = []
    tracks = {}
    label = "Initial show"
    for i, row in enumerate(project["items"]):
        item = w.items.item(i)
        uid = item.data(CLIP_ID)
        if not uid or uid in tracks:
            uid = uuid4().hex
            item.setData(CLIP_ID, uid)
        ids.append(uid)
        names = project["layer_names"][i] if project.get("layer_names") else []
        labels = project["clip_data"][i] if project.get("clip_data") else {}
        state = (row, extra_rows(project, i), background(project, i), (names, labels))
        old = previous.tracks.get(uid) if previous else None
        if old is None:
            track = Track(((*state, "Initial clip"),), 0)
        elif old.versions[old.cursor][:4] == state:
            track = old
        else:
            action = describe(old.versions[old.cursor], state)
            label = f"{action} · {Path(row[0]).name}"
            versions = old.versions[: old.cursor + 1] + ((*state, action),)
            track = Track(versions, len(versions) - 1).trim(limit)
        tracks[uid] = track
    if previous:
        delta = len(ids) - len(previous.ids)
        if delta:
            label = (
                ("Add" if delta > 0 else "Remove")
                + f" {abs(delta)} clip"
                + ("s" if abs(delta) > 1 else "")
            )
            if delta < 0 and any(
                len(track.versions[track.cursor][1])
                > len(previous.tracks[uid].versions[previous.tracks[uid].cursor][1])
                for uid, track in tracks.items()
                if uid in previous.tracks
            ):
                label = "Merge clips"
        elif tuple(ids) != previous.ids:
            label = "Reorder clips"
        elif label == "Initial show":
            label = next(
                (
                    name
                    for key, name in (
                        ("name", "Rename show"),
                        ("cards", "Change title card"),
                        ("fit", "Framing"),
                        ("snap", "Snap interval"),
                        ("padding", "Show background"),
                        ("timing", "Show defaults"),
                    )
                    if project.get(key) != previous.project.get(key)
                ),
                "Edit show",
            )
    return Revision(project, w.items.currentRow(), tuple(ids), tracks, label)


class HistoryPanel(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self.sections = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 3, 0, 0)
        layout.setSpacing(4)
        for clip in (True, False):
            bar = QHBoxLayout()
            layout.addLayout(bar)
            title = QLabel()
            title.setObjectName("previewTitle")
            bar.addWidget(title)
            bar.addStretch()
            buttons = []
            for redo in (False, True):
                button = Action(
                    ("Redo " if redo else "Undo ") + ("clip" if clip else "show")
                )
                button.setFixedSize(28, 24)
                button.clicked.connect(lambda _, c=clip, r=redo: w.keys.history(r, c))
                bar.addWidget(button)
                buttons.append(button)
            listing = QListWidget()
            listing.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            listing.setTextElideMode(Qt.ElideRight)
            listing.setAccessibleName("Clip history" if clip else "Show history")
            listing.setToolTip("Click a revision to restore it")
            listing.itemClicked.connect(
                lambda item, c=clip, l=listing: w.keys.jump(l.row(item), c)
            )
            layout.addWidget(listing, 1)
            self.sections.append((title, listing, *buttons))

        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.saved_title = QLabel("AUTOSAVES")
        self.saved_title.setObjectName("previewTitle")
        bar.addWidget(self.saved_title)
        bar.addStretch()
        self.restore_button = Action("Undo show")
        self.restore_button.setAccessibleName("Restore autosave")
        self.restore_button.setToolTip("Restore the selected timeline autosave")
        self.restore_button.setFixedSize(28, 24)
        self.restore_button.setEnabled(False)
        bar.addWidget(self.restore_button)
        self.autosaves = QListWidget()
        self.autosaves.setAccessibleName("Timeline autosaves")
        self.autosaves.setToolTip("Double-click or press Enter to restore a timeline")
        self.autosaves.currentRowChanged.connect(lambda row: self.restore_button.setEnabled(row >= 0))
        self.autosaves.itemActivated.connect(self.restore_saved)
        self.restore_button.clicked.connect(lambda: self.restore_saved(self.autosaves.currentItem()))
        layout.addWidget(self.autosaves, 1)

    def list_saved(self, paths):
        self.autosaves.clear()
        self.saved_title.setText(f"AUTOSAVES   /   {len(paths)}")
        for path in paths:
            stamp = datetime.fromtimestamp(int(path.stem[9:]) / 1e9)
            self.autosaves.addItem(stamp.strftime("%Y-%m-%d   %H:%M:%S"))
            item = self.autosaves.item(self.autosaves.count() - 1)
            item.setData(Qt.UserRole, str(path))
            item.setToolTip("Restore timeline from " + stamp.strftime("%c"))

    def restore_saved(self, item):
        w = self.w
        if item is None or w.live or w.sending or w.scrub_track or w.strip.action or w.view.drag:
            return
        w.open_project(item.data(Qt.UserRole), autosave=True)

    def update_history(self, keys):
        current = keys.current
        row = current.row
        track = (
            current.tracks[current.ids[row]] if 0 <= row < len(current.ids) else None
        )
        states = [*keys.back, current, *reversed(keys.forward)]
        data = [
            (
                f"CLIP {row + 1}" if track else "NO CLIP",
                [v[-1] for v in track.versions] if track else [],
                track.cursor if track else -1,
            ),
            ("SHOW", [s.label for s in states], len(keys.back)),
        ]
        for (title, listing, undo, redo), (name, labels, cursor) in zip(
            self.sections, data
        ):
            title.setText(
                name + (f"   /   {cursor + 1} of {len(labels)}" if labels else "")
            )
            listing.clear()
            listing.addItems(labels)
            listing.setCurrentRow(cursor)
            if cursor >= 0:
                listing.scrollToItem(listing.item(cursor))
            undo.setEnabled(cursor > 0)
            redo.setEnabled(0 <= cursor < len(labels) - 1)
