"""Explicit clip and show saves, local source associations and show covers."""

from copy import deepcopy
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QFileDialog, QMessageBox
from imageio_ffmpeg import get_ffmpeg_exe

from composition import extra_rows, sequence_item, palette, background
from history import CLIP_ID
from libraries import clip_document
from library import read_json, write_json
from packages import load_saved, write_package, validate
from previews import args
from showstore import safe_name

COLUMNS = (
    "items",
    "layers",
    "backgrounds",
    "clip_data",
    "layer_names",
    "chains",
    "clip_ids",
)


def subset(doc, start, end, depth, title):
    result = {
        k: deepcopy(v)
        for k, v in doc.items()
        if k in ("fit", "snap", "timing", "padding")
    }
    result["name"] = title
    for key in COLUMNS:
        if key in doc:
            result[key] = deepcopy(doc[key][start:end])
    paths = result.pop("chains", [])
    root = paths[0][depth - 1][0] if depth else ""
    children = [path[depth:] for path in paths]
    if any(children):
        result["chains"] = children
    keys = {key for path in children for key, _ in path}
    cards = {
        ("" if k == root else k): card
        for k, card in doc.get("cards", {}).items()
        if k == root or k in keys
    }
    if cards:
        result["cards"] = cards
    return result


def replace_range(doc, start, end, saved, prefix, single=False):
    """Build and validate the full replacement before touching the editor."""
    total = len(doc["items"])
    count = len(saved["items"])
    dest = deepcopy(doc)
    defaults = dict(
        layers=[],
        backgrounds=None,
        clip_data={},
        layer_names=[],
        chains=[],
        clip_ids=None,
    )
    for key in COLUMNS:
        fallback = defaults.get(key)
        left = dest.get(key, [fallback] * total)
        values = deepcopy(saved.get(key, [fallback] * count))
        if key == "chains":
            values = [prefix + ([] if single else p) for p in values]
        elif key == "clip_ids":
            if single:
                values = [left[start]]
            seen = set(left[:start] + left[end:])
            for i, uid in enumerate(values):
                if not uid or uid in seen:
                    values[i] = uuid4().hex
                seen.add(values[i])
        elif key == "backgrounds":
            values = [color or saved.get("padding", "clear") for color in values]
        left[start:end] = values
        if key in ("items", "clip_ids") or any(left):
            dest[key] = left
        else:
            dest.pop(key, None)
    if not single:
        key = prefix[-1][0]
        removed = {
            uid
            for path in doc["chains"][start:end]
            for uid, _ in path[len(prefix) - 1 :]
        }
        cards = {k: v for k, v in dest.get("cards", {}).items() if k not in removed}
        cards.update({k or key: v for k, v in saved.get("cards", {}).items()})
        if cards:
            dest["cards"] = cards
        else:
            dest.pop("cards", None)
    validate(dest)
    return dest


class SavedItems:
    def __init__(self, tree):
        self.tree = tree
        self.w = tree.w
        self.cards = {}
        self.registry = self.w.shows.parent / "Saved sources.json"
        self.links = read_json(self.registry)
        self.proc = None
        self.rendering = False

    def link(self, uid, path):
        if not uid:
            return
        self.links[uid] = str(Path(path).absolute())
        try:
            write_json(self.registry, self.links)
        except OSError as exc:
            self.w.status.setText(f"Could not remember saved source • {exc}")

    def document(self):
        w = self.w
        doc = w.project_data()
        ids = []
        for i in range(w.items.count()):
            item = w.items.item(i)
            uid = item.data(CLIP_ID)
            if not uid or uid in ids:
                uid = uuid4().hex
                item.setData(CLIP_ID, uid)
            ids.append(uid)
        doc["clip_ids"] = ids
        return doc

    def remember_root(self):
        w = self.w
        if w.store.folder and w.keys.saved_path:
            key = "working/" + str(w.store.folder)
            if self.links.get(key) != w.keys.saved_path:
                self.link(key, w.keys.saved_path)

    def source(self, node):
        if node.group and not node.path:
            return self.w.keys.saved_path
        uid = self.tree.group_key(node) if node.group else node.clip.data(CLIP_ID)
        path = self.links.get(uid)
        suffix = ".spinshow" if node.group else ".spinclip"
        return path if path and Path(path).suffix.lower() == suffix else None

    def menu(self, menu, node):
        linked = self.source(node)
        root = self.w.keys.saved_path
        menu.addAction("Save", lambda: self.save(node))
        action = menu.addAction("Reload", lambda: self.reload(node))
        action.setEnabled(bool(linked or root))
        if linked:
            action.setToolTip(str(linked))
            if root and (not node.group or node.path):
                menu.addAction(
                    "Reload from saved show", lambda: self.reload(node, True)
                )
        if not node.group:
            menu.addAction("Flatten", lambda: self.flatten(node)).setEnabled(
                not self.rendering
            )
        if node.group:
            cards = menu.addMenu("Title card")
            cards.addAction("Choose saved clip…", lambda: self.choose_card(node))
            choose = cards.addMenu("Use clip from show")
            choose.setEnabled(node.end > node.start)
            for i in range(node.start, node.end):
                choose.addAction(
                    self.tree.leaves[i].text(0).replace("&", "&&"),
                    lambda checked=False, row=i: self.set_card(node, row),
                )
            cards.addAction(
                "Remove title card", lambda: self.set_card(node, None)
            ).setEnabled(self.tree.group_key(node) in self.cards)
        menu.addSeparator()

    def flatten(self, node):
        from layers import CLIP_DATA, TIMING, LAYER_NAMES
        from timeline import build
        from handles import read_image

        w = self.w
        if w.live or w.sending or w.closing or self.rendering:
            return
        i = node.start
        item = w.items.item(i)
        if item is not node.clip or item is not w.items.currentItem():
            return
        if w.busy:
            QTimer.singleShot(
                100,
                w,
                lambda: (
                    self.flatten(node)
                    if i < len(self.tree.leaves) and self.tree.leaves[i] is node
                    else None
                ),
            )
            return
        w.cancel_preview()
        w.player.stop()
        w.paused = False
        w.keys.record()
        name = self.tree.editable_name(node)
        before = clip_document(w.project_data(), i, name)
        clip = w.sequence()[i]
        path = w.library.local_source(clip[0])
        if not Path(path).is_file():
            w.status.setText("Link the original before flattening.")
            return
        # Keep timeline transitions editable. Only the clip contents are baked.
        render = (path, clip[1], 0, 0, 0, *clip[5:])
        fit, padding = before["fit"] == 0, before["padding"]
        destination = (
            w.shows.parent / "Flattened" / f"{safe_name(name)}-{uuid4().hex}.mp4"
        )

        def encode():
            destination.parent.mkdir(parents=True, exist_ok=True)
            try:
                build([render], fit, destination, padding=padding)
                read_image(str(destination))
            except Exception:
                destination.unlink(missing_ok=True)
                raise
            return destination

        def complete(result):
            self.rendering = False
            if (
                w.live
                or w.sending
                or item is not w.items.currentItem()
                or w.items.currentRow() != i
                or clip_document(w.project_data(), i, name) != before
            ):
                result.unlink(missing_ok=True)
                w.status.setText("Clip changed during rendering • Flatten canceled")
                return
            w.keys.record()
            item.setData(CLIP_DATA, {"clip": name})
            item.setData(LAYER_NAMES, None)
            item.setData(TIMING, list(clip[1:5]))
            # The rendered square already includes the full 672-pixel canvas.
            scale = 672 / (450 if fit else 638)
            w.layers.write([[str(result), [0, scale], None]], 0)
            w.keys.record()
            w.save_working()
            w.status.setText("Flattened clip • Ctrl+Z to restore layers")

        self.rendering = True
        w.run(encode, complete, "Flattening clip…")
        w.job.finished.connect(lambda: setattr(self, "rendering", False))

    def confirm(self, title, message):
        return (
            QMessageBox.question(
                self.w, title, message, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
            )
            == QMessageBox.Yes
        )

    def save(self, node):
        w = self.w
        path = self.source(node)
        if not node.group:
            w.clip_library.save(replace=path)
            return
        if not node.path:
            w.save_project(path)
            return
        if path and Path(path).is_file():
            if not self.confirm(
                "Save show",
                f"Replace the saved show at {path}? Separate library clips will stay unchanged.",
            ):
                return
        else:
            path, _ = QFileDialog.getSaveFileName(
                w,
                "Save nested show",
                str(w.shows / (safe_name(node.text(0)) + ".spinshow")),
                "SpinShow (*.spinshow)",
            )
            if not path:
                return
            if not path.lower().endswith(".spinshow"):
                path += ".spinshow"
        if (
            w.keys.saved_path
            and Path(path).resolve() == Path(w.keys.saved_path).resolve()
        ):
            w.status.setText("Choose a different file from the parent show.")
            return
        try:
            doc = subset(
                self.document(), node.start, node.end, len(node.path), node.text(0)
            )
            write_package(path, doc, w.library)
            self.link(self.tree.group_key(node), path)
            w.library.remember(path)
            w.show_library.refresh(path)
            w.status.setText("Saved nested show • " + str(path))
        except Exception as exc:
            w.status.setText(f"Could not save show • {exc}")

    def reload(self, node, embedded=False):
        w = self.w
        linked = None if embedded else self.source(node)
        path = linked or w.keys.saved_path
        if not path or w.live or w.sending:
            return
        try:
            saved = load_saved(path, w.library)
            validate(saved, bool(linked and not node.group))
            current = self.document()
            start, end = node.start, node.end
            if node.group and not node.path:
                result = saved
            else:
                prefix = deepcopy(node.path)
                if not linked:
                    if node.group:
                        key = self.tree.group_key(node)
                        hits = [
                            (i, j, label)
                            for i, branch in enumerate(saved.get("chains", []))
                            for j, (uid, label) in enumerate(branch)
                            if uid == key
                        ]
                        if not hits:
                            raise ValueError("This branch is not in the saved show.")
                        i, j, label = hits[0]
                        saved = subset(saved, i, hits[-1][0] + 1, j + 1, label)
                    else:
                        uid = node.clip.data(CLIP_ID)
                        if uid not in saved.get("clip_ids", []):
                            raise ValueError("Save this clip or show first.")
                        i = saved["clip_ids"].index(uid)
                        saved = clip_document(saved, i, saved.get("name", "Clip"))
                if node.group:
                    if not saved["items"]:
                        raise ValueError("The saved branch is empty.")
                    prefix[-1][1] = saved.get("name") or node.text(0)
                result = replace_range(
                    current, start, end, saved, prefix, not node.group
                )
        except Exception as exc:
            w.status.setText(f"Cannot reload • {exc}")
            return
        if not self.confirm(
            "Reload",
            f"Replace edits to “{node.text(0)}” with the version saved in {path}?",
        ):
            return
        w.keys.record()
        w.title.setText(result.get("name", ""))
        w.restore_timeline(result, start)
        w.keys.record()
        w.save_working()
        w.status.setText("Reloaded • Ctrl+Z to undo")

    def choose_card(self, node):
        path, _ = QFileDialog.getOpenFileName(
            self.w,
            "Choose title card",
            str(self.w.shows.parent / "Clip Library"),
            "SpinShow clip (*.spinclip)",
        )
        if path:
            self.set_card(node, path)

    def set_card(self, node, source):
        w = self.w
        key = self.tree.group_key(node)
        w.keys.record()
        if source is None:
            self.cards.pop(key, None)
        else:
            try:
                if isinstance(source, int):
                    card = clip_document(
                        w.project_data(),
                        source,
                        self.tree.editable_name(self.tree.leaves[source]),
                    )
                else:
                    card = load_saved(source, w.library)
                validate(card, True)
                self.cards[key] = deepcopy(card)
            except Exception as exc:
                w.status.setText(f"Cannot set title card • {exc}")
                return
        w.keys.record()
        w.schedule_save()
        self.display(node)

    def stop(self):
        proc, self.proc = self.proc, None
        if proc:
            proc.kill()
            proc.waitForFinished(500)
            proc.deleteLater()

    def display(self, node):
        self.stop()
        w = self.w
        if w.live or w.stream or w.scrub_track or w.closing:
            return
        w.generation += 1
        w.pending = False
        w.empty_preview("Loading show preview…")
        card = self.cards.get(self.tree.group_key(node))
        if not card and node.start == node.end:
            w.empty_preview()
            return
        doc = card or w.project_data()
        i = 0 if card else node.start
        source, timing, _ = doc["items"][i]
        path = w.library.local_source(source)
        if not Path(path).is_file():
            w.empty_preview("Link the original to preview this show")
            return
        clip = sequence_item(
            path,
            timing,
            extra_rows(doc, i),
            background(doc, i),
            doc.get("clip_data", [{}] * len(doc["items"]))[i],
        )
        values, color = palette(clip[6:], doc.get("padding", "clear"))
        command = args(
            path,
            clip[5] if len(clip) > 5 else 0,
            672,
            bool(card),
            color,
            timing[0],
            values,
            doc["fit"] == 0,
        )
        proc = self.proc = QProcess(w)
        buf = bytearray()
        size = 672 * 672 * 3

        def active():
            return (
                self.proc is proc
                and self.tree.currentItem() is node
                and not (w.closing or w.live or w.stream or w.scrub_track)
            )

        def frame():
            buf.extend(bytes(proc.readAllStandardOutput()))
            end = len(buf) // size * size
            if end and active():
                w.show_image(
                    QImage(
                        bytes(buf[end - size : end]),
                        672,
                        672,
                        2016,
                        QImage.Format_RGB888,
                    ).copy()
                )
            del buf[:end]

        def play():
            if active():
                proc.start(get_ffmpeg_exe(), command)

        def finished(code, *_):
            if active():
                if code:
                    w.empty_preview("Show preview unavailable")
                elif card:
                    QTimer.singleShot(60, proc, play)

        proc.readyReadStandardOutput.connect(frame)
        proc.finished.connect(finished)
        play()
