"""Per-clip layer controls. Media is stored back to front, listed front first."""

from pathlib import Path
from PySide6.QtCore import Qt, QSignalBlocker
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
)
from icons import Action, icon
from graphics import Lettering
from motion import effect_label, motions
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
CLIP_DATA = PATH + 8


def effect_names(item, stack=None):
    saved = (item.data(CLIP_DATA) or {}).get("effects", [])
    result = []
    for i, (_, tail, _) in enumerate(rows(item) if stack is None else stack):
        count = len(motions(tail[7:]))
        names = saved[i] if i < len(saved) else []
        result.append((names + [""] * count)[:count])
    return result


def set_effect_names(item, names):
    labels = item.data(CLIP_DATA) or {}
    if any(any(layer) for layer in names):
        labels["effects"] = names
    else:
        labels.pop("effects", None)
    item.setData(CLIP_DATA, labels or None)


# Layer indices are nonnegative. -1 targets the clip, -2 and below its groups.
def groups(item):
    return (item.data(CLIP_DATA) or {}).get("groups", []) if item else []


def save_groups(item, entries):
    labels = item.data(CLIP_DATA) or {}
    if entries:
        labels["groups"] = entries
    else:
        labels.pop("groups", None)
    item.setData(CLIP_DATA, labels or None)


def compatible_selection(item, selected):
    # Only siblings can be combined. Never tear a child out of another branch.
    for group in groups(item):
        members = set(group["members"])
        if selected & members and not (selected < members or members < selected):
            return False
    return True


def permute_names(item, order):
    retained = []
    # If deletion leaves a parent with just one subgroup, retain the child.
    entries = groups(item)
    for group in entries:
        members = [i for i, old in enumerate(order) if old in group["members"]]
        if len(members) >= 2 and not any(
            set(child["members"]) < set(group["members"])
            and all(order[i] in child["members"] for i in members)
            for child in entries
        ):
            retained.append(dict(group, members=members))
    save_groups(item, retained)
    names = layer_names(item)
    effects = effect_names(item)
    set_names(item, [names[i] for i in order])
    set_effect_names(item, [effects[i] for i in order])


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
        node = self.parent().itemFromIndex(index)
        editor.setMaxLength(72)
        editor.setText(self.parent().editable_name(node))
        editor.selectAll()

    def setModelData(self, editor, model, index):
        tree = self.parent()
        tree.commit_name(tree.itemFromIndex(index), editor.text().strip())


class LayerPanel(QWidget):
    def __init__(self, w, tabs, pane):
        super().__init__()
        self.w = w
        live = QWidget()
        live.setLayout(pane)
        pane.setContentsMargins(0, 3, 0, 0)
        self.tabs = tabs
        self.tabs.addTab(live, "Live")
        self.page = self.tabs.widget(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 3, 0, 0)
        layout.setSpacing(5)
        self.list = w.tree
        self.list.setItemDelegate(LayerDelegate(self.list))
        self.list.setEditTriggers(QTreeWidget.NoEditTriggers)
        self.index = self.animation = -1
        self.multiple = set()
        self.clip_selected = False
        self.anchor = -1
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
        self.select_all_button = button("Select all layers", self.select_all)
        self.all = button("Show all borders", lambda: self.select(-1))
        self.effects = button("Clip animation", w.animate_selected)
        self.effects.setToolTip("Add animations or effects to the selected clip or layer")
        self.item = None
        self.refresh()

    def activate(self, *_):
        if self.w.live or self.w.sending:
            return
        if self.index < -1 or (self.animation >= 0 and self.index == -1):
            self.list.fx.edit(self.w.items.currentRow(), self.animation, layer=self.index)
        elif self.animation >= 0:
            self.w.animate_clip()
        elif self.index >= 0:
            self.select(self.index)
            node = self.list.currentItem()
            if node and hasattr(node, "layer"):
                self.list.editItem(node, 0)

    def renamed(self, node, column):
        if column or not hasattr(node, "layer") or node.effect >= 0 or not self.item:
            return
        if node.layer < -1:
            entries = groups(self.item)
            group = entries[-2-node.layer]
            group["name"] = node.text(0).strip() or group["name"]
            save_groups(self.item, entries)
            node.setText(0, group["name"])
            node.setData(0, Qt.UserRole, group["name"])
            return
        self.rename(node.layer, node.text(0))
        with QSignalBlocker(self.list):
            node.setData(0, Qt.UserRole, layer_names(self.item)[node.layer])
            node.setText(0, self.name(node.layer))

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

    def populate(self, leaf, item):
        stack = rows(item)
        names = layer_names(item)
        aliases = effect_names(item, stack)
        leaf.layer_nodes = {}
        leaf.group_nodes = {}
        containers = {}
        for i, group in sorted(enumerate(groups(item)), key=lambda p: -len(p[1]["members"])):
            for member in group["members"]:
                containers.setdefault(member, []).append((-2-i, group))
        for index in reversed(range(len(stack))):
            path, tail, design = stack[index]
            custom = names[index]
            parent = leaf
            for key, group in containers.get(index, ()):
                if key not in leaf.group_nodes:
                    parent = QTreeWidgetItem(parent, [group["name"]])
                    parent.setIcon(0, icon("Group layers", "#ffbd76"))
                    parent.setFlags((parent.flags() | Qt.ItemIsEditable) & ~Qt.ItemIsDragEnabled)
                    parent.setData(0, Qt.UserRole, group["name"])
                    parent.setToolTip(0, "Layer group • Edit the group or expand to edit a child")
                    parent.setText(2, f'{len(group["members"])} layers · {len(group["stack"])} FX')
                    self.bind(parent, leaf, key, -1)
                    leaf.group_nodes[key] = parent
                parent = leaf.group_nodes[key]
            entry = QTreeWidgetItem(parent, [display_name(index, path, design, custom)])
            leaf.layer_nodes[index] = entry
            entry.setData(0, Qt.UserRole, custom)
            entry.setFlags((entry.flags() | Qt.ItemIsEditable) & ~Qt.ItemIsDragEnabled)
            entry.setIcon(0, icon("Text graphic" if design else "Add media"))
            entry.setToolTip(0, path)
            self.bind(entry, leaf, index, -1)
            for effect, values in enumerate(motions(tail[7:])):
                child = QTreeWidgetItem(
                    entry, [aliases[index][effect] or effect_label(values)]
                )
                child.setIcon(0, icon("Clip animation", "#72cab5"))
                child.setToolTip(0, "Double-click to edit " + effect_label(values))
                child.setFlags(child.flags() | Qt.ItemIsEditable | Qt.ItemIsDragEnabled)
                self.bind(child, leaf, index, effect)
            entry.setExpanded(index not in getattr(item, "closed_layers", set()))
        for key, group_node in leaf.group_nodes.items():
            group_node.fx_offset = group_node.childCount()
            for i, (alias, values) in enumerate(groups(item)[-2-key]["stack"]):
                child = QTreeWidgetItem(group_node, [alias or effect_label(values)])
                child.setIcon(0, icon("Clip animation", "#ffbd76"))
                child.setToolTip(0, "Group • " + effect_label(values))
                child.setFlags(child.flags() | Qt.ItemIsEditable | Qt.ItemIsDragEnabled)
                self.bind(child, leaf, key, i)
            group_node.setExpanded(key not in getattr(item, "closed_layers", set()))
        leaf.setExpanded(getattr(item, "open_layers", False))

    @staticmethod
    def bind(node, leaf, index, effect):
        node.start, node.end, node.path = leaf.start, leaf.end, leaf.path
        node.group = False
        node.layer, node.effect = index, effect

    def refresh(self, index=None):
        item = self.w.items.currentItem()
        stack = rows(item)
        if index is not None or item is not self.item or self.index >= len(stack):
            self.multiple.clear()
            self.clip_selected = False
            self.anchor = -1
            self.index = index if index is not None else (0 if len(stack) == 1 else -1)
            self.animation = -1
        self.item = item
        if self.index < -1:
            if -2-self.index >= len(groups(item)):
                self.index = self.animation = -1
                self.multiple.clear()
            else:
                self.multiple = set(groups(item)[-2-self.index]["members"])
        self.buttons()

    def buttons(self):
        stack = rows(self.w.items.currentItem())
        n = len(stack)
        i = self.index
        self.plus.setEnabled(bool(n))
        can_cut = (
            0 <= i < len(stack)
            and not stack[i][2]
            and Path(self.w.library.local_source(stack[i][0])).suffix.lower() in STILLS
        )
        self.w.background_button.setEnabled(can_cut and self.isEnabled())
        self.w.crop_button.setEnabled(self.crop_index(stack) is not None and self.isEnabled())
        effect = self.animation
        branch = effect >= 0
        self.minus.setText("Remove animation" if branch else "Remove layer")
        self.up.setText("Move animation up" if branch else "Raise layer")
        self.down.setText("Move animation down" if branch else "Lower layer")
        self.minus.setEnabled(branch or (n > 1 and i >= 0))
        self.up.setEnabled(effect > 0 if branch else 0 <= i < n - 1)
        self.down.setEnabled(
            0 <= i < n and effect + 1 < len(motions(stack[i][1][7:])) if branch else i > 0
        )
        if branch and i < 0:
            from effect_tree import entries_for

            self.down.setEnabled(effect + 1 < len(entries_for(self.item, i)))
        self.select_all_button.setEnabled(bool(n))
        if not branch and (self.multiple or i >= 0) and groups(self.item):
            self.up.setEnabled(bool(self.stack_order(1)))
            self.down.setEnabled(bool(self.stack_order(-1)))
        elif self.multiple and not branch:
            self.up.setEnabled(max(self.multiple) < n - 1)
            self.down.setEnabled(min(self.multiple) > 0)
        if self.multiple and not branch:
            self.minus.setEnabled(len(self.multiple) < n)
            self.minus.setToolTip(
                "Remove selected layers"
                if len(self.multiple) < n
                else "Keep at least one layer or remove the clip"
            )
        self.all.setEnabled(i >= 0 or bool(self.multiple))
        can_animate = bool(n) and (i < -1 or not self.multiple or len(self.multiple) == n)
        self.effects.setEnabled(can_animate)
        self.w.animate_button.setEnabled(can_animate and self.isEnabled())
        for b in (
            self.w.edit_button,
            self.w.center_button,
            self.w.reset_button,
        ):
            b.setEnabled(i >= 0 and self.isEnabled())
        for b in (
            self.w.save_clip_button,
            self.w.duplicate_button,
            self.w.delete_button,
        ):
            b.setEnabled(bool(n) and self.isEnabled())

    def select_all(self):
        count = len(rows(self.w.items.currentItem()))
        if count:
            self.select_many(set(range(count)), count - 1)

    def pick(self, index, modifiers):
        if index == -1:
            return

        def members(key):
            return set(groups(self.item)[-2-key]["members"]) if key < -1 else {key}

        target = members(index)
        anchor = self.anchor if self.anchor != -1 else self.index
        if modifiers & Qt.ShiftModifier and anchor != -1:
            ends = members(anchor) | target
            chosen = set(range(min(ends), max(ends)+1))
        else:
            chosen = self.multiple.copy() or ({self.index} if self.index >= 0 else set())
            if target <= chosen:
                chosen -= target
            else:
                chosen |= target
            anchor = index
        self.select_many(chosen, anchor)

    def select_many(self, chosen, anchor):
        row = self.w.items.currentRow()
        if self.w.live or self.w.sending or not 0 <= row < len(self.list.leaves):
            return
        if row in self.w.strip.folded:
            for group in self.list.groups:
                if group.start <= row < group.end:
                    group.setExpanded(True)
        if len(chosen) < 2:
            self.select(next(iter(chosen), -1))
            self.anchor = anchor
            return
        self.clip_selected = False
        self.multiple = set(chosen)
        self.index = self.animation = -1
        self.anchor = anchor
        with QSignalBlocker(self.list):
            self.highlight(self.list.leaves[row], expand=True)
        self.list.selection_changed()
        self.changed()

    def select(self, index, effect=-1, *, clip=False):
        row = self.w.items.currentRow()
        if not 0 <= row < len(self.list.leaves):
            return
        leaf = self.list.leaves[row]
        self.multiple.clear()
        if index < -1:
            self.multiple = set(groups(self.item)[-2-index]["members"])
        self.clip_selected = clip or (index == -1 and effect >= 0)
        self.anchor = index
        self.index, self.animation = index, effect
        with QSignalBlocker(self.list):
            self.highlight(leaf, expand=True)
        self.list.selection_changed()
        self.changed()

    @staticmethod
    def expand_parents(node, leaf):
        while node is not leaf:
            node = node.parent()
            node.setExpanded(True)

    def highlight(self, leaf, expand=False):
        entry = leaf.layer_nodes.get(self.index) or leaf.group_nodes.get(self.index)
        node = leaf
        self.list.clearSelection()
        # Keep the clip loaded without selecting its row or whole-clip handles.
        if self.index == -1 and not self.multiple and not self.clip_selected:
            self.list.setCurrentItem(None)
            self.list.last_click = None
            return
        if leaf.start in self.w.strip.folded:
            self.list.setCurrentItem(self.w.strip.folded[leaf.start])
            return
        if (
            self.index == -1
            and self.animation >= 0
            and self.animation < leaf.childCount() - leaf.layer_count
        ):
            leaf.setExpanded(True)
            current = leaf.child(leaf.layer_count + self.animation)
            self.list.setCurrentItem(current)
            current.setSelected(True)
            return
        if self.multiple and self.index == -1:
            leaf.setExpanded(True)
            leaf.clip.open_layers = True
            self.list.setCurrentItem(
                leaf.layer_nodes[max(self.multiple)]
            )
            self.list.clearSelection()
            remaining = self.multiple.copy()
            for key, node in leaf.group_nodes.items():
                ids = set(groups(self.item)[-2-key]["members"])
                if ids <= remaining:
                    node.setSelected(True)
                    remaining -= ids
                    self.expand_parents(node, leaf)
            for i in remaining:
                self.expand_parents(leaf.layer_nodes[i], leaf)
                leaf.layer_nodes[i].setSelected(True)
            return
        if entry and (expand or leaf.isExpanded()):
            leaf.setExpanded(True)
            leaf.clip.open_layers = True
            node = entry
            self.expand_parents(entry, leaf)
            offset = getattr(entry, "fx_offset", 0)
            if 0 <= self.animation < entry.childCount() - offset:
                entry.setExpanded(True)
                node = entry.child(offset + self.animation)
        self.list.setCurrentItem(node)
        node.setSelected(True)

    def change_animation(self, step=0):
        node = self.list.currentItem()
        if getattr(node, "effect", -1) >= 0:
            self.list.fx.change(node, node.effect + step if step else None)

    def changed(self, *_):
        self.cancel_crop()
        self.buttons()
        w = self.w
        if w.live or w.sending:
            return
        if (
            w.view.source is not None
            and w.view.item is self.item
            and len(w.view.images) == len(rows(self.item))
        ):
            w.view.select_layer(self.index)
        elif self.item:
            w.cancel_preview()
            w.preview()

    def group_selected(self):
        w, item = self.w, self.item
        chosen = sorted(self.multiple)
        if w.live or w.sending or w.scrub_track or len(chosen) < 2 or item is not w.items.currentItem():
            return
        if not compatible_selection(item, self.multiple):
            w.status.setText("Select two or more layers or groups under the same parent.")
            return
        media = rows(item)
        # Place nonadjacent selections at the frontmost selected layer.
        order = [i for i in range(max(chosen)) if i not in self.multiple]
        members = list(range(len(order), len(order) + len(chosen)))
        order += chosen + list(range(max(chosen) + 1, len(media)))
        if order[0] and media[0][0].startswith("ms52://"):
            local = w.library.local_source(media[0][0])
            if not Path(local).is_file():
                w.status.setText("Link the original before moving the base layer.")
                return
            media[0][0] = local
        w.keys.record()
        permute_names(item, order)
        entries = groups(item)
        n = 1
        while any(g["name"] == f"Group {n}" for g in entries):
            n += 1
        entries.append(dict(name=f"Group {n}", members=members, stack=[]))
        save_groups(item, entries)
        key = -1-len(entries)
        self.write([media[i] for i in order], key)
        self.select(key)
        w.keys.record()

    def selected_groups(self):
        entries = groups(self.item)
        if self.index < -1:
            return [entries[-2-self.index]]
        if self.index != -1 or self.animation >= 0:
            return []
        remaining = self.multiple.copy()
        selected = []
        for group in sorted(entries, key=lambda g: -len(g["members"])):
            if set(group["members"]) <= remaining:
                selected.append(group)
                remaining.difference_update(group["members"])
        return selected

    def ungroup(self):
        if (self.w.live or self.w.sending or self.w.scrub_track
                or self.item is not self.w.items.currentItem()):
            return
        targets = self.selected_groups()
        if not targets:
            return
        losses = []
        for group in targets:
            if group["stack"]:
                names = [alias or effect_label(effect) for alias, effect in group["stack"]]
                losses.append(group["name"] + " — " + ", ".join(names))
        if losses and QMessageBox.question(
            self, "Ungroup layers",
            "Ungrouping will delete these group animations and effects:\n\n"
            + "\n".join(losses)
            + "\n\nChild groups and layers keep their own edits. Ungroup?",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel
        ) != QMessageBox.Yes:
            return
        self.w.keys.record()
        selected = self.multiple.copy()
        save_groups(self.item, [g for g in groups(self.item) if g not in targets])
        self.write(rows(self.item), max(selected))
        self.select_many(selected, max(selected))
        self.w.keys.record()

    def group_actions(self, menu):
        if self.index < -1:
            menu.addAction(icon("Clip animation"), "Add Animation/Effect",
                           lambda: self.list.fx.edit(self.w.items.currentRow(), layer=self.index))
            menu.addAction("Rename", self.list.menu_rename)
            self.list.fx.paste_action(menu, self.list.currentItem())
            menu.addAction("Duplicate group", lambda: self.w.keys.layer_key(self.list.currentItem(), Qt.Key_D))
            menu.addAction("Ungroup layers", self.ungroup)
        else:
            action = menu.addAction(icon("Group layers"), "Group layers", self.group_selected)
            action.setEnabled(compatible_selection(self.item, self.multiple))
            if self.selected_groups():
                menu.addAction("Ungroup layers", self.ungroup)

    def context(self, pos):
        if self.multiple and self.animation < 0:
            menu = QMenu(self)
            self.group_actions(menu)
            menu.addAction("Select all layers", self.select_all)
            self.stacking_menu(menu)
            menu.addAction("Remove selected layers…", self.remove).setEnabled(
                self.minus.isEnabled()
            )
            menu.exec(self.list.viewport().mapToGlobal(pos))
            menu.deleteLater()
            return
        self.list.setCurrentItem(self.list.itemAt(pos))
        if self.animation >= 0:
            menu = QMenu(self)
            node = self.list.currentItem()
            menu.addAction("Rename", self.list.menu_rename)
            menu.addAction("Edit", self.activate)
            menu.addAction("Copy", lambda: self.list.fx.copy(node))
            self.list.fx.paste_action(menu, node)
            menu.addAction("Remove", self.remove)
            menu.exec(self.list.viewport().mapToGlobal(pos))
            menu.deleteLater()
            return
        self.menu(self.list.viewport().mapToGlobal(pos))

    def add_motion_action(self, menu):
        menu.addAction(icon("Clip animation"), "Add Animation/Effect",
                       lambda: self.w.animate_clip(adding=True))

    def menu(self, pos=None):
        menu = QMenu(self)
        media = menu.addAction(icon("Add media"), "Add Image or Video")
        text = menu.addAction(icon("Text graphic"), "Add Text")
        if pos and self.index >= 0:
            menu.addSeparator()
            menu.addAction("Select all layers", self.select_all)
            menu.addAction("Edit layer", self.w.edit_current)
            self.crop_action(menu)
            menu.addAction("Rename", self.list.menu_rename)
            self.list.fx.paste_action(menu, self.list.currentItem())
            self.add_motion_action(menu)
            self.stacking_menu(menu)
            if len(rows(self.item)) > 1:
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
        set_effect_names(item, effect_names(item, stack))
        path, tail, design = stack[0]
        item.setText(("↗ " if path.startswith("ms52://") else "") + Path(path).name)
        item.setToolTip(path)
        item.setData(PATH, path)
        item.setData(TIMING, item.data(TIMING)[:4] + tail)
        item.setData(DESIGN, design)
        item.setData(LAYERS, stack[1:] or None)
        self.refresh(index)
        item.open_layers = True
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
            if group.indexOf(self.page) >= 0:
                group.setCurrentWidget(self.page)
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

    def crop_index(self, stack):
        if self.multiple or self.index < -1 or self.animation >= 0:
            return None
        index = 0 if len(stack) == 1 else self.index
        if 0 <= index < len(stack) and not stack[index][2]:
            source = self.w.library.local_source(stack[index][0])
            if Path(source).suffix.lower() in STILLS:
                return index
        return None

    def crop_action(self, menu):
        if self.crop_index(rows(self.w.items.currentItem())) is not None:
            menu.addAction(icon("Crop image"), "Crop image…", self.crop)

    crop_editor = None

    def cancel_crop(self):
        if self.crop_editor is not None:
            self.crop_editor.reject()

    def crop(self):
        from image_crop import CropDialog
        from PIL import Image

        w = self.w
        if self.crop_editor is not None:
            self.cancel_crop()
            return
        item = w.items.currentItem()
        stack = rows(item)
        index = self.crop_index(stack)
        if index is None or w.live or w.sending or w.scrub_track:
            return
        source = Path(w.library.local_source(stack[index][0]))
        w.stop()
        try:
            editor = CropDialog(w.view, source)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            w.status.setText(f"Cannot crop image • {exc}")
            return

        def finished(accepted):
            self.crop_editor = None
            w.view.layout().removeWidget(editor)
            editor.deleteLater()
            w.crop_button.setToolTip("Crop a still image • Keep the original file")
            if not accepted or editor.canvas.box == editor.canvas.full:
                return
            if w.items.currentItem() is not item or rows(item) != stack or w.live or w.sending:
                w.status.setText("Layer changed • Crop canceled")
                return
            try:
                folder = w.store.directory(w.project_data()) / "Clips"
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / f"{source.stem[:40]} crop {uuid4().hex}.png"
                result = editor.result_image()
                result.save(path)
                w.keys.record()
                stack[index][0] = str(path)
                self.write(stack, index)
                w.keys.record()
                w.view.setFocus()
                w.status.setText(f"Cropped to {result.width} × {result.height} px • Ctrl+Z to undo")
            except OSError as exc:
                w.status.setText(f"Could not save crop • {exc}")

        editor.finished.connect(finished)
        self.crop_editor = editor
        editor.mount()
        w.crop_button.setToolTip("Cancel crop • Esc")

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
        if self.multiple:
            if self.w.live or self.w.sending or len(self.multiple) >= len(stack):
                return
            if (
                QMessageBox.question(
                    self,
                    "Remove layers",
                    f"Remove {len(self.multiple)} selected layers from this clip? Groups left with fewer than two children lose their group effects. Source files will be kept.",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                != QMessageBox.Yes
            ):
                return
            keep = [j for j in range(len(stack)) if j not in self.multiple]
            permute_names(self.item, keep)
            self.write([stack[j] for j in keep], min(min(self.multiple), len(keep) - 1))
            return
        if i < 0 or len(stack) < 2:
            return
        dissolves = any(i in g["members"] and (len(g["members"]) == 2 or any(
            set(g["members"]) - {i} == set(child["members"]) for child in groups(self.item)
        )) for g in groups(self.item))
        note = " This also removes the enclosing group and its effects." if dissolves else ""
        if (
            QMessageBox.question(
                self,
                "Remove layer",
                f"Remove {self.name(i)} from this clip? The source file will be kept." + note,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        permute_names(self.item, [j for j in range(len(stack)) if j != i])
        stack.pop(i)
        self.write(stack, min(i, len(stack) - 1))

    def stacking_menu(self, menu):
        menu.addSeparator()
        for label, direction, edge in (
            ("Move back", -1, False),
            ("Move to back", -1, True),
            ("Move forward", 1, False),
            ("Move to front", 1, True),
        ):
            action = menu.addAction(label)
            action.setEnabled(bool(self.stack_order(direction, edge)))
            action.triggered.connect(
                lambda checked=False, d=direction, end=edge: self.reorder(d, end)
            )
        menu.addSeparator()

    def stack_order(self, direction, edge=False):
        selected = self.multiple or {self.index}
        order = list(range(len(rows(self.item))))
        if min(selected) < 0 or max(selected) >= len(order):
            return []
        # Move whole sibling units inside the nearest common parent.
        ranges = [set(g["members"]) for g in groups(self.item)]
        if any(selected & g and not (selected <= g or g <= selected) for g in ranges):
            return []
        scope = min((g for g in ranges if selected < g), key=len, default=set(order))
        blocks = {}
        for g in sorted(ranges, key=len, reverse=True):
            if g < scope and min(g) not in blocks:
                block = sorted(g)
                for i in block:
                    blocks[i] = block
        units = [blocks.get(i, [i]) for i in sorted(scope)
                 if i not in blocks or i == blocks[i][0]]
        moving = [i for i, unit in enumerate(units) if unit[0] in selected]
        if not moving:
            return []
        if edge:
            units.sort(key=lambda unit: direction * (unit[0] in selected))
        else:
            if min(moving)+direction < 0 or max(moving)+direction >= len(units):
                return []
            for i in sorted(moving, reverse=direction > 0):
                j = i+direction
                units[i], units[j] = units[j], units[i]
        order[min(scope):max(scope)+1] = [i for unit in units for i in unit]
        return order if order != list(range(len(order))) else []

    def reorder(self, direction, edge=False):
        if self.animation >= 0:
            return self.change_animation(-direction)
        if self.w.live or self.w.sending or self.item is not self.w.items.currentItem():
            return
        order = self.stack_order(direction, edge)
        if not order:
            return
        stack = rows(self.item)
        selected = self.multiple or {self.index}
        moved = {j for j, i in enumerate(order) if i in selected}
        if order[0] != 0 and stack[0][0].startswith("ms52://"):
            local = self.w.library.local_source(stack[0][0])
            if not Path(local).is_file():
                self.w.status.setText(
                    "Link the display original before reordering layers."
                )
                return
            stack[0][0] = local
        active = self.index
        permute_names(self.item, order)
        self.write([stack[i] for i in order], active if active < -1 else max(moved))
        if len(moved) > 1 and active == -1:
            self.select_many(moved, max(moved))
