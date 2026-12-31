"""Edit a shared ordered effect list on a layer or on the composite clip."""

from copy import deepcopy
from pathlib import Path
from PySide6.QtCore import Qt, QMimeData
from PySide6.QtWidgets import QApplication, QTreeWidgetItem
from icons import icon
from layers import CLIP_DATA, TIMING, rows, effect_names, set_effect_names, groups, save_groups
from clip_transform import DEFAULT, geometry
from motion import CHOICES, effect_label, motions, pack
from layer_filters import FILTERS
from motion_dialog import MotionDialog

MIME = "application/x-spinshow-effect"


def stack(item, layer=-1):
    if layer < -1:
        return groups(item)[-2-layer]["stack"]
    return (item.data(CLIP_DATA) or {}).get("stack", [])


def save_stack(item, entries, layer=-1):
    if layer < -1:
        all_groups = groups(item)
        all_groups[-2-layer]["stack"] = entries
        save_groups(item, all_groups)
        return
    data = item.data(CLIP_DATA) or {}
    if entries:
        data["stack"] = entries
    else:
        data.pop("stack", None)
    item.setData(CLIP_DATA, data or None)


def entries_for(item, layer):
    if layer < 0:
        return stack(item, layer)
    return [
        [name, list(values)]
        for name, values in zip(
            effect_names(item)[layer], motions(rows(item)[layer][1][7:])
        )
    ]


class EffectTree:
    def __init__(self, tree):
        self.tree = tree
        self.w = tree.w
        self.copied = None

    def populate(self, leaf):
        leaf.layer_count = leaf.childCount()
        for i, (name, values) in enumerate(stack(leaf.clip)):
            default = effect_label(values)
            node = QTreeWidgetItem(leaf, [name or default])
            node.setIcon(0, icon("Clip animation", "#ffb671"))
            node.setToolTip(0, "Whole clip • " + default)
            node.setFlags(node.flags() | Qt.ItemIsEditable | Qt.ItemIsDragEnabled)
            self.w.layers.bind(node, leaf, -1, i)

    def clip_menu(self, menu, row):
        for title, visual in (("Add effect", True), ("Add animation", False)):
            sub = menu.addMenu(title)
            for kind, name in CHOICES:
                if (kind in FILTERS) == visual:
                    sub.addAction(
                        name, lambda checked=False, k=kind: self.edit(row, add=k)
                    )
        menu.addAction(icon("Clip animation"), "Add Animation/Effect", lambda: self.edit(row))
        self.paste_action(menu, self.tree.leaves[row])

    def edit(self, row, selected=-1, add=None, layer=-1, *, edit_clip=False):
        w = self.w
        if w.live or w.sending or w.scrub_track:
            return
        item = w.items.item(row)
        sequence = w.sequence()[row]
        path = w.library.local_source(sequence[0])
        if not Path(path).is_file():
            w.status.setText("Link the original to edit clip effects.")
            return
        w.stop()
        entries = stack(item, layer)
        timing = [
            *sequence[1:5],
            0,
            *DEFAULT,
            *pack(effect for _, effect in entries),
        ]
        dlg = MotionDialog(w, path, timing, edit=edit_clip)
        dlg.setWindowTitle("Edit clip" if edit_clip else "Clip animations and effects")
        dlg.layer_name.hide()
        dlg.name_label.hide()
        dlg.clip_inputs = sequence[6:]
        if layer < -1:
            from composition import sources, group_center
            dlg.group_index = -2-layer
            group = groups(item)[dlg.group_index]
            dlg.setWindowTitle(group["name"] + " • Group animations and effects")
            members = group["members"]
            dlg.group_center = group_center(sources(sequence)[members[0]:members[-1]+1])
        dlg.offset = sequence[5] if len(sequence) > 5 else 0
        dlg.aliases = [name for name, _ in entries]
        if add is not None:
            dlg.add_effect(add)
        else:
            dlg.display_stack(0 if edit_clip and entries else selected)
        if dlg.exec():
            updated = [
                [name, list(values)] for name, values in zip(dlg.aliases, dlg.stack)
            ]
            times = [field.value() for field in dlg.timing_fields] if edit_clip else None
            if updated != entries or (times and times != timing[:4]):
                self.write(row, layer, updated, dlg.stack_list.currentRow(), times=times)
        dlg.deleteLater()

    def write(self, row, layer, entries, selected, *, times=None):
        w = self.w
        if w.live or w.sending or w.scrub_track:
            return
        item = w.items.item(row)
        w.keys.record()
        if layer < 0:
            if times is not None:
                item.setData(TIMING, times + item.data(TIMING)[4:])
            save_stack(item, entries, layer)
            item.open_layers = True
            w.sync()
            w.preview()
        else:
            media = rows(item)
            tail = media[layer][1]
            aliases = effect_names(item)
            aliases[layer] = [name for name, _ in entries]
            set_effect_names(item, aliases)
            values = pack(effect for _, effect in entries)
            tail[:] = [tail[0] if tail else 0, *geometry(tail[1:]), *values]
            w.layers.write(media, layer)
        w.layers.select(layer, selected, clip=layer == -1)
        if times is not None:
            w.selected()
        w.keys.record()

    def change(self, node, dest=None):
        row, layer, i = node.start, node.layer, node.effect
        entries = entries_for(self.w.items.item(row), layer)
        if dest is not None and (dest == i or not 0 <= dest < len(entries)):
            return
        entry = entries.pop(i)
        if dest is not None:
            entries.insert(dest, entry)
        self.write(
            row, layer, entries, dest if dest is not None else min(i, len(entries) - 1)
        )

    def copy(self, node):
        self.copied = entries_for(self.w.items.item(node.start), node.layer)[
            node.effect
        ]
        mime = QMimeData()
        mime.setData(MIME, b"1")
        mime.setText(node.text(0))
        QApplication.clipboard().setMimeData(mime)
        self.w.status.setText("Copied " + node.text(0))

    def available(self):
        mime = QApplication.clipboard().mimeData()
        return self.copied is not None and mime is not None and mime.hasFormat(MIME)

    def paste_action(self, menu, node):
        if not node:
            return
        title = "Paste effect or animation"
        if self.available():
            title = "Paste " + (self.copied[0] or effect_label(self.copied[1])).replace(
                "&", "&&"
            )
        if node.group:
            title += f" to all clips ({node.end - node.start})"
        menu.addAction(title, lambda: self.paste(node)).setEnabled(
            self.available() and node.end > node.start
        )

    def paste(self, node, duplicate=False):
        w = self.w
        if w.live or w.sending or w.scrub_track or node.end <= node.start:
            return
        if duplicate:
            source = entries_for(w.items.item(node.start), node.layer)[node.effect]
        elif self.available():
            source = self.copied
        else:
            return
        start, end = node.start, node.end
        if not node.group:
            layer = getattr(node, "layer", -1)
            entries = entries_for(w.items.item(start), layer)
            entries.append(deepcopy(source))
            self.write(start, layer, entries, len(entries) - 1)
        else:
            key = self.tree.group_key(node)
            w.keys.record()
            for row in range(start, end):
                item = w.items.item(row)
                save_stack(item, [*stack(item), deepcopy(source)])
            w.sync()
            self.tree.setCurrentItem(
                next(n for n in self.tree.groups if self.tree.group_key(n) == key)
            )
            w.keys.record()
        count = end - start
        w.status.setText(
            f"Applied to {count} clip{'s' if count != 1 else ''} • Ctrl+Z to undo"
        )

    def drop(self, node, target, below):
        if (
            not target
            or node.parent() is not target.parent()
            or getattr(target, "effect", -1) < 0
        ):
            return False
        slot = target.effect + int(below)
        self.change(node, slot - int(slot > node.effect))
        return True

    def key(self, node, key):
        if key == Qt.Key_V and self.available():
            self.paste(node)
            return True
        if getattr(node, "effect", -1) < 0:
            if hasattr(node, "layer") and key in (Qt.Key_Up, Qt.Key_Down):
                self.w.layers.reorder(1 if key == Qt.Key_Up else -1)
                return True
            return False
        if key in (Qt.Key_C, Qt.Key_X):
            self.copy(node)
            if key == Qt.Key_X:
                self.change(node)
        elif key == Qt.Key_D:
            self.paste(node, duplicate=True)
        elif key in (Qt.Key_Up, Qt.Key_Down):
            self.change(node, node.effect + (1 if key == Qt.Key_Down else -1))
        else:
            return False
        return True
