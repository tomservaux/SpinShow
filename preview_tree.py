"""Show branches refer to contiguous ranges in the editor's playback order."""

from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QTimer, Qt, QSignalBlocker, QEvent
from PySide6.QtGui import QDrag, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHeaderView,
    QMenu,
    QMessageBox,
    QTreeWidget,
    QTreeWidgetItem,
)

from composition import background, extra_rows
from motion import motions
from icons import icon
from layers import (
    CLIP_DATA, groups, save_groups,
    effect_names,
    set_effect_names,
    LAYERS,
    LAYER_NAMES,
    BACKGROUND,
    rows,
    layer_names,
    set_names,
)
from packages import load_saved, validate
from layer_filters import FILTERS
from saved_items import SavedItems
from effect_tree import EffectTree, stack as clip_stack, save_stack

CHAIN = Qt.UserRole + 7


def branch(item):
    return (item.data(CHAIN) or []) if item else []


class PreviewTree(QTreeWidget):
    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.fx = EffectTree(self)
        self.saved = SavedItems(self)
        self.leaves = []
        self.colors = {}
        self.anchor = None
        self.last_click = self.pressed_name = None
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.itemSelectionChanged.connect(self.selection_changed)
        self.setAccessibleName("Shows, clips, layers and animations")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setColumnCount(3)
        self.header().moveSection(2, 1)
        self.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.setHeaderHidden(True)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.setIndentation(15)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDropIndicatorShown(True)
        self.setAutoExpandDelay(500)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.menu)
        self.itemExpanded.connect(self.expansion)
        self.itemCollapsed.connect(self.expansion)
        self.setExpandsOnDoubleClick(False)
        self.rename_delay = QTimer(self)
        self.rename_delay.setSingleShot(True)
        self.rename_delay.timeout.connect(self.finish_name_click)
        self.currentItemChanged.connect(self.select_node)
        w.items.currentRowChanged.connect(self.follow_row)
        w.title.textChanged.connect(self.title_changed)
        w.show_heading.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize and obj is self.w.show_heading:
            self.update_heading()
        return super().eventFilter(obj, event)

    def update_heading(self):
        title = self.w.title.text().strip() or "Untitled show"
        heading = self.w.show_heading
        heading.setMinimumWidth(heading.fontMetrics().horizontalAdvance("Untitled show") + 10)
        heading.setToolTip(title)
        heading.setText(
            heading.fontMetrics().elidedText(
                title, Qt.ElideMiddle, max(1, heading.contentsRect().width() - 4)
            )
        )
        return title

    def title_changed(self):
        title = self.update_heading()
        if self.topLevelItemCount():
            self.topLevelItem(0).setText(0, title)
            self.topLevelItem(0).setToolTip(0, title)
            self.w.strip.update()

    @staticmethod
    def count_label(node, text, detail):
        node.setText(2, text)
        node.setToolTip(2, detail)
        node.setTextAlignment(2, Qt.AlignRight | Qt.AlignVCenter)
        node.setForeground(2, QColor("#afc2d5"))

    def clip_counts(self, leaf, item):
        layers = len(leaf.layer_nodes)
        total = len(clip_stack(item)) + sum(len(g["stack"]) for g in groups(item))
        for i, (_, tail, _) in enumerate(rows(item)):
            entry = leaf.layer_nodes[i]
            filters = sum(row[0] in FILTERS for row in motions(tail[7:]))
            count = entry.childCount()
            total += count
            animations = count - filters
            detail = (
                f"{filters} effect{'s' if filters != 1 else ''} • "
                f"{animations} animation{'s' if animations != 1 else ''}"
            )
            self.count_label(entry, f"{count} FX", detail)
        label = f"{layers} layer{'s' if layers != 1 else ''}"
        self.count_label(
            leaf,
            f"{label} · {total} FX",
            f"{label} • {total} effects and animations combined",
        )

    def group(self, parent, name, path, start):
        node = QTreeWidgetItem(parent, [name, ""])
        node.setFlags(node.flags() | Qt.ItemIsEditable)
        node.path = path
        node.start = node.end = start
        node.group = True
        node.setIcon(0, icon("Chain show" if path else "Load Show"))
        node.setToolTip(0, name)
        if not path:
            node.setFlags(node.flags() & ~Qt.ItemIsDragEnabled)
        return node

    def refresh(self):
        self.saved.stop()
        self.last_click = self.pressed_name = None
        w = self.w
        collapsed = {
            self.group_key(n) for n in getattr(self, "groups", []) if not n.isExpanded()
        }
        with QSignalBlocker(self):
            self.clear()
            self.leaves = []
            root = self.group(self, "", [], 0)
            self.title_changed()
            self.groups = [root]
            stack = [root]
            for i, (_, start, duration, *_) in enumerate(w.strip.items):
                item = w.items.item(i)
                path = branch(item)
                while stack[-1].path != path[: len(stack) - 1]:
                    stack.pop()
                for depth in range(len(stack) - 1, len(path)):
                    group = self.group(stack[-1], path[depth][1], path[: depth + 1], i)
                    stack.append(group)
                    self.groups.append(group)
                for parent in stack:
                    parent.end = i + 1
                leaf = QTreeWidgetItem(stack[-1], ["", f"{duration:g} s"])
                leaf.setFlags(leaf.flags() | Qt.ItemIsEditable)
                leaf.start, leaf.end, leaf.path, leaf.group = i, i + 1, path, False
                leaf.setToolTip(0, item.toolTip() or item.text())
                leaf.setToolTip(1, f"Starts at {start:g} s")
                self.leaves.append(leaf)
                leaf.clip = item
                self.update_clip_name(leaf)
                self.w.layers.populate(leaf, item)
                self.fx.populate(leaf)
                self.clip_counts(leaf, item)
            for group in self.groups:
                count = group.end - group.start
                label = f"{count} clip{'s' if count != 1 else ''}"
                self.count_label(group, label, f"{label} including nested shows")
                if group.end:
                    first = w.strip.items[group.start][1]
                    last = w.strip.items[group.end - 1]
                    group.setText(
                        1,
                        f"{last[1] + last[2] - first:.2f}".rstrip("0").rstrip(".")
                        + " s",
                    )
                group.setExpanded(self.group_key(group) not in collapsed)
            self.layout_strip()
            current = w.items.currentRow()
            if (
                0 <= current < len(self.leaves)
                and current not in w.strip.folded
                and w.layers.item is w.items.currentItem()
            ):
                w.layers.highlight(self.leaves[current])
            else:
                self.select_row(current)

        self.selection_changed()

    def group_key(self, node):
        return node.path[-1][0] if node.path else ""

    def path_at_cut(self, at):
        a = branch(self.w.items.item(at - 1))
        b = branch(self.w.items.item(at))
        common = []
        for left, right in zip(a, b):
            if left != right:
                break
            common.append(left)
        return common

    def expansion(self, node):
        if node.group:
            self.layout_strip()
            row = self.w.items.currentRow()
            if node.start <= row < node.end:
                self.select_row(row)
            self.selection_changed()
        elif hasattr(node, "layer"):
            clip = self.leaves[node.start].clip
            closed = getattr(clip, "closed_layers", set())
            if node.isExpanded():
                closed.discard(node.layer)
            else:
                closed.add(node.layer)
            clip.closed_layers = closed
        else:
            node.clip.open_layers = node.isExpanded()

    def selection_changed(self):
        if not hasattr(self.w, "strip"):
            return
        selected = sorted(
            node.start
            for node in self.selectedItems()
            if not node.group
            and not hasattr(node, "layer")
            and node.start not in self.w.strip.folded
        )
        strip = self.w.strip
        strip.numbers = (
            {row: i + 1 for i, row in enumerate(selected)} if len(selected) > 1 else {}
        )
        self.w.merge_button.setEnabled(bool(strip.numbers) and self.isEnabled())
        strip.update()

    def pick(self, row, modifiers):
        strip = self.w.strip
        if row in strip.folded:
            return
        active = self.w.items.currentRow()
        selected = {
            n.start
            for n in self.selectedItems()
            if not n.group and not hasattr(n, "layer")
        }
        if modifiers & Qt.ShiftModifier:
            origin = self.anchor if self.anchor is not None else active
            if not 0 <= origin < len(self.leaves):
                origin = row
            self.anchor = origin
            selected = set(range(min(origin, row), max(origin, row) + 1))
        else:
            self.anchor = row
            if not selected and active >= 0 and active != row:
                selected.add(active)
            selected.symmetric_difference_update([row])
        selected.difference_update(strip.folded)
        with QSignalBlocker(self):
            self.clearSelection()
            for index in sorted(selected):
                self.leaves[index].setSelected(True)
        self.selection_changed()

    def merge_menu(self, row, where):
        if row not in self.w.strip.numbers:
            return False
        menu = QMenu(self)
        menu.addAction(
            icon("Merge clips"), "Merge selected clips…", self.merge_selected
        )
        menu.exec(where)
        menu.deleteLater()
        return True

    def editable_name(self, node):
        if node.group:
            return node.text(0) if node.path else self.w.title.text()
        if hasattr(node, "layer"):
            if node.effect < 0 and not node.data(0, Qt.UserRole):
                return Path(node.toolTip(0)).name
            return node.text(0)
        return node.text(0).partition("  ")[2]

    def menu_rename(self):
        QTimer.singleShot(0, self, self.rename_current)

    def rename_current(self):
        node = self.currentItem()
        self.last_click = None
        if node and not (self.w.live or self.w.sending or self.w.scrub_track):
            self.editItem(node, 0)

    def commit_name(self, node, value):
        w = self.w
        if not node or w.live or w.sending or value == self.editable_name(node):
            return
        w.keys.record()
        if node.group:
            if not node.path:
                w.title.setText(value)
            elif value:
                depth = len(node.path) - 1
                for i in range(node.start, node.end):
                    item = w.items.item(i)
                    path = branch(item)
                    path[depth][1] = value
                    item.setData(CHAIN, path)
                for other in self.groups + self.leaves:
                    if node.start <= other.start < node.end and len(other.path) > depth:
                        other.path[depth][1] = value
                node.setText(0, value)
                node.setToolTip(0, value)
        elif not hasattr(node, "layer"):
            labels = node.clip.data(CLIP_DATA) or {}
            if value:
                labels["clip"] = value
            else:
                labels.pop("clip", None)
            node.clip.setData(CLIP_DATA, labels or None)
            self.update_clip_name(node)
        elif node.effect < 0:
            node.setText(0, value)
            w.layers.renamed(node, 0)
            self.update_clip_name(self.leaves[node.start])
        else:
            from motion import effect_label

            item = self.leaves[node.start].clip
            if node.layer < 0:
                entries = clip_stack(item, node.layer)
                default = effect_label(entries[node.effect][1])
                entries[node.effect][0] = value if value != default else ""
                save_stack(item, entries, node.layer)
            else:
                names = effect_names(item)
                default = effect_label(motions(rows(item)[node.layer][1][7:])[node.effect])
                names[node.layer][node.effect] = value if value != default else ""
                set_effect_names(item, names)
            node.setText(0, value or default)
        w.strip.update()
        w.schedule_save()
        w.keys.record()

    def update_clip_name(self, leaf):
        item = leaf.clip
        design = item.data(Qt.UserRole + 2)
        title = (
            (item.data(CLIP_DATA) or {}).get("clip")
            or layer_names(item)[0]
            or (design and str(design[0]).partition("\n")[0])
            or item.text()
        )
        leaf.setText(0, f"{leaf.start + 1}  {title}")

    def finish_name_click(self):
        if self.last_click is not None and self.last_click is self.currentItem():
            self.rename_current()

    def mouseDoubleClickEvent(self, event):
        self.rename_delay.stop()
        self.last_click = self.pressed_name = None
        pos = event.position().toPoint()
        node = self.itemAt(pos)
        if (event.button() == Qt.LeftButton and not event.modifiers()
                and node and pos.x() >= self.visualItemRect(node).left()):
            event.accept()
            self.activate_node(node)
            return
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event):
        point = event.position().toPoint()
        node = self.pressed_name
        self.pressed_name = None
        super().mouseReleaseEvent(event)
        if (
            node
            and node is self.itemAt(point)
            and node is self.currentItem()
            and len(self.selectedItems()) == 1
        ):
            if node is self.last_click:
                # A second single click can still become the start of a double-click.
                self.rename_delay.start(QApplication.doubleClickInterval())
            else:
                self.last_click = node
        else:
            self.last_click = None

    def mousePressEvent(self, event):
        self.rename_delay.stop()
        point = event.position().toPoint()
        node = self.itemAt(point)
        self.pressed_name = (
            node
            if (
                node
                and event.button() == Qt.LeftButton
                and not event.modifiers()
                and self.visualItemRect(node).contains(point)
            )
            else None
        )
        if node and getattr(node, "layer", -1) != -1 and node.effect < 0:
            layers = self.w.layers
            if (
                event.button() == Qt.RightButton
                and node.isSelected()
                and layers.multiple
            ):
                return
            if event.button() == Qt.LeftButton and event.modifiers() & (
                Qt.ControlModifier | Qt.ShiftModifier
            ):
                if self.w.items.currentRow() != node.start:
                    self.setCurrentItem(node)
                else:
                    layers.pick(node.layer, event.modifiers())
                return
            if layers.multiple and node is self.currentItem():
                layers.select(node.layer)
        if node and not node.group and not hasattr(node, "layer"):
            if event.button() == Qt.RightButton and node.start in self.w.strip.numbers:
                return
            if event.button() == Qt.LeftButton and event.modifiers() & (
                Qt.ControlModifier | Qt.ShiftModifier
            ):
                self.pick(node.start, event.modifiers())
                return
            self.anchor = node.start
            if node is self.currentItem() and not self.w.layers.clip_selected:
                self.select_node(node)
        if (
            not self.itemAt(event.position().toPoint())
            and event.button() == Qt.LeftButton
        ):
            self.w.layers.select(-1)
            return
        super().mousePressEvent(event)

    def activate_node(self, node, *_):
        w = self.w
        if w.live or w.sending or w.scrub_track:
            return
        self.rename_delay.stop()
        self.last_click = self.pressed_name = None
        if self.currentItem() is not node:
            self.setCurrentItem(node)
        else:
            self.select_node(node)
        if node.group:
            if node.path:
                node.setExpanded(True)
                self.rename_current()
            else:
                w.show_settings()
        elif not hasattr(node, "layer"):
            self.fx.edit(node.start, edit_clip=True)
        elif node.effect >= 0:
            w.layers.activate()
        elif node.layer < -1:
            self.fx.edit(node.start, layer=node.layer)
        else:
            w.edit_current()

    def layout_strip(self, *_):
        strip = self.w.strip
        strip.folded = {}
        strip.bands = {}
        strip.starts = {}
        palette = ["#79dcc9", "#ffb367", "#87bcff", "#e8a1d3", "#a7da85", "#c0a6ff"]
        for node in self.groups:
            if node.end == node.start or node.start in strip.folded:
                continue
            key = self.group_key(node)
            node.tint = self.colors.setdefault(
                key, palette[len(self.colors) % len(palette)]
            )
            node.setForeground(0, QColor(node.tint))
            strip.starts.setdefault(node.start, []).append(node)
            for index in range(node.start, node.end):
                strip.bands[index] = node
                if not node.isExpanded():
                    strip.folded[index] = node
        strip.update_width()
        strip.update()

    def toggle(self, group):
        group.setExpanded(not group.isExpanded())

    def move_folded(self, group, slot):
        if not group.path:
            return
        self.move_branch(group, slot, self.path_at_cut(slot))

    def follow_row(self, row):
        if not self.signalsBlocked():
            self.select_row(row)
            self.anchor = row
            self.selection_changed()

    def select_row(self, row):
        with QSignalBlocker(self):
            node = self.leaves[row] if 0 <= row < len(self.leaves) else None
            self.setCurrentItem(self.w.strip.folded.get(row, node))
            if node and row not in self.w.strip.folded:
                self.scrollToItem(node)

    def select_node(self, node):
        self.saved.stop()
        if node:
            with QSignalBlocker(self):
                self.w.items.setCurrentRow(-1 if node.group else node.start)
                if not node.group:
                    layer = self.w.layers
                    layer.index = getattr(node, "layer", -1)
                    layer.clip_selected = layer.index == -1
                    layer.animation = getattr(node, "effect", -1)
                    layer.multiple.clear()
                    if layer.index < -1:
                        layer.multiple = set(groups(layer.item)[-2-layer.index]["members"])
                    layer.anchor = layer.index
                    layer.changed()
            if node.group:
                self.w.paused = False
                self.w.cancel_preview()
                self.saved.display(node)

    def destination(self):
        n = self.currentItem()
        return (n.end, n.path) if n else (self.w.items.count(), [])

    def add_clip(self):
        at, path = self.destination()
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Add clips",
            str(self.w.shows.parent),
            "Clips (*.spinclip *.png *.jpg *.jpeg *.webp *.bmp *.gif *.mp4 *.mkv *.webm *.mov *.avi *.m4v);;All files (*)",
        )
        if files:
            self.w.insert(files, at, chain=path)

    def choose_show(self):
        file, _ = QFileDialog.getOpenFileName(
            self, "Chain show", str(self.w.shows), "SpinShow (*.spinshow)"
        )
        if file:
            self.chain_show(file)

    def chain_show(self, file, at=None, path=None):
        w = self.w
        if w.live or w.sending or w.scrub_track:
            return
        if at is None:
            at = w.items.count()
        path = path or []
        try:
            doc = load_saved(file, w.library)
            validate(doc)
            if not doc["items"]:
                raise ValueError("This show has no clips.")
            name = str(doc.get("name") or Path(file).stem)
            prefix = path + [[uuid4().hex, name]]
            ids = {}
            paths = []
            for i, (source, times, design) in enumerate(doc["items"]):
                for media in [source, *(r[0] for r in extra_rows(doc, i))]:
                    if not media.startswith("ms52://") and not Path(media).is_file():
                        raise ValueError(f"Missing media • {media}")
                children = doc["chains"][i] if doc.get("chains") else []
                if len(prefix) + len(children) > 32:
                    raise ValueError("Too many nested shows.")
                paths.append(
                    prefix
                    + [
                        [ids.setdefault(key, uuid4().hex), label]
                        for key, label in children
                    ]
                )
        except Exception as exc:
            w.status.setText(f"Cannot chain show • {exc}")
            return
        for i, (source, times, design) in enumerate(doc["items"]):
            w.items.insertItem(at + i, Path(source).name)
            it = w.items.item(at + i)
            it.setToolTip(source)
            it.setData(Qt.UserRole, source)
            it.setData(Qt.UserRole + 1, times)
            it.setData(Qt.UserRole + 2, design)
            it.setData(LAYERS, extra_rows(doc, i) or None)
            if doc.get("clip_data"):
                it.setData(CLIP_DATA, doc["clip_data"][i] or None)
            if doc.get("layer_names"):
                it.setData(LAYER_NAMES, doc["layer_names"][i] or None)
            it.setData(BACKGROUND, background(doc, i) or doc.get("padding", "clear"))
            it.setData(CHAIN, paths[i])
        self.saved.link(prefix[-1][0], file)
        for key, card in doc.get("cards", {}).items():
            if not key or key in ids:
                self.saved.cards[ids[key] if key else prefix[-1][0]] = card
        self.finish(at)
        w.status.setText(f"Chained an editable copy of {name} • {len(paths)} clips")
        return True

    def finish(self, row):
        w = self.w
        w.sync()
        w.items.setCurrentRow(min(row, w.items.count() - 1))
        w.selected()
        w.preview()

    def remove_selected(self):
        node = self.currentItem()
        if not node or self.w.live or self.w.sending or self.w.scrub_track:
            return
        if not node.group:
            self.w.remove()
        elif node.path:
            start, end = node.start, node.end
            if (
                QMessageBox.question(
                    self,
                    "Remove chained show",
                    f"Remove this branch and its {end - start} clips from Preview? The saved show will stay unchanged.",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                == QMessageBox.Yes
            ):
                self.move_branch(node, start, [], remove=True)

    def merge_selected(self):
        indices = sorted(self.w.strip.numbers)
        if len(indices) > 1:
            return self.merge_order(indices, indices[0], review=True)

    def merge(self, source, target):
        selected = self.w.strip.numbers
        if source in selected:
            order = [i for i in sorted(selected) if i != target] + [target]
            return self.merge_order(order, target, review=True)
        return self.merge_order([source, target], target)

    def merge_order(self, order, target, review=False):
        w = self.w
        if (
            w.live
            or w.sending
            or w.scrub_track
            or w.strip.action
            or len(set(order)) != len(order)
            or len(order) < 2
            or target not in order
            or any(i in w.strip.folded or not 0 <= i < w.items.count() for i in order)
        ):
            return False
        if review:
            from merge_clips import MergeDialog

            w.strip.previews.hide()
            dialog = MergeDialog(w, order, target)
            accepted = dialog.exec()
            result = dialog.front_to_back()
            dialog.deleteLater()
            if not accepted or sorted(result) != sorted(order):
                return False
            order = result
        base = w.items.item(target)
        stack = []
        names = []
        aliases = []
        merged_groups = []
        for index in reversed(order):
            item = w.items.item(index)
            media = rows(item)
            layer_aliases = effect_names(item)
            if index != target and clip_stack(item):
                # A merged source becomes layers. Carry its clip effects with
                # those layers instead of changing the destination clip.
                from clip_transform import geometry

                for j, (_, tail, _) in enumerate(media):
                    tail[:] = [tail[0] if tail else 0, *geometry(tail[1:]), *tail[7:]]
                    for alias, effect in clip_stack(item):
                        from motion import pack
                        tail.extend(pack([effect]))
                        layer_aliases[j].append(alias)
            for g in groups(item):
                merged_groups.append(dict(g, members=[i+len(stack) for i in g["members"]]))
            stack.extend(media)
            names.extend(layer_names(item))
            aliases.extend(layer_aliases)
        for row in stack:
            row[0] = w.library.local_source(row[0])
            if not Path(row[0]).is_file():
                w.status.setText("Link the missing original before merging clips.")
                return False
        w.keys.record()
        w.invalidate_scrub()
        with QSignalBlocker(w.items):
            for index in sorted(order, reverse=True):
                if index != target:
                    w.items.takeItem(index)
            w.items.setCurrentItem(base)
            set_names(base, names)
            set_effect_names(base, aliases)
            save_groups(base, merged_groups)
        w.layers.write(stack, len(stack) - 1)
        w.selected()
        w.keys.record()
        w.status.setText(f"Merged clips • {len(stack)} layers • Ctrl+Z to undo")
        return True

    def move_branch(self, node, at, path, remove=False):
        w = self.w
        if w.live or w.sending or w.scrub_track or not node.parent():
            return
        start, end = node.start, node.end
        if not remove and (
            start < at < end or (node.group and path[: len(node.path)] == node.path)
        ):
            return
        before = node.parent().path
        if not remove and any(
            len(path) + len(branch(w.items.item(i))) - len(before) > 32
            for i in range(start, end)
        ):
            w.status.setText("Too many nested shows.")
            return
        if not remove and at in (start, end) and before == path:
            return
        if at >= end:
            at -= end - start
        with QSignalBlocker(w.items):
            clips = [w.items.takeItem(start) for _ in range(end - start)]
            if not remove:
                for j, item in enumerate(clips):
                    item.setData(CHAIN, path + branch(item)[len(before) :] or None)
                    w.items.insertItem(at + j, item)
        self.finish(at)

    def menu(self, pos):
        if self.w.live or self.w.sending or self.w.scrub_track:
            return
        node = self.itemAt(pos)
        if (
            node
            and not node.group
            and self.merge_menu(node.start, self.viewport().mapToGlobal(pos))
        ):
            return
        if (
            node
            and hasattr(node, "layer")
            and node.isSelected()
            and self.w.layers.multiple
        ):
            self.w.layers.context(pos)
            return
        self.setCurrentItem(node)
        if node and hasattr(node, "layer"):
            self.w.layers.context(pos)
            return
        if node and not node.group:
            self.w.clip_menu(self, pos)
            return
        self.group_menu(node, self.viewport().mapToGlobal(pos))

    def group_menu(self, node, where):
        self.setCurrentItem(node)
        menu = QMenu(self)
        if node:
            menu.addAction("Rename", self.menu_rename)
            self.saved.menu(menu, node)
            self.fx.paste_action(menu, node)
            menu.addAction(
                "Collapse show" if node.isExpanded() else "Expand show",
                lambda: self.toggle(node),
            )
        menu.addAction(icon("Add clip"), "Add clips…", self.add_clip)
        menu.addAction(icon("Chain show"), "Append show…", self.choose_show)
        if node and node.path:
            menu.addAction(
                icon("Remove clip"), "Remove chained show…", self.remove_selected
            )
        menu.exec(where)
        menu.deleteLater()

    def startDrag(self, actions):
        node = self.currentItem()
        self.last_click = self.pressed_name = None
        if self.w.live or self.w.sending or self.w.scrub_track:
            return
        if node and node.parent() and (not hasattr(node, "layer") or node.effect >= 0):
            drag = QDrag(self)
            drag.setMimeData(self.mimeData([node]))
            drag.exec(Qt.MoveAction)
            drag.deleteLater()

    def dragEnterEvent(self, e):
        if e.source() is self or e.mimeData().hasUrls():
            e.setDropAction(Qt.MoveAction if e.source() is self else Qt.CopyAction)
            e.accept()

    def dragMoveEvent(self, e):
        super().dragMoveEvent(e)
        self.dragEnterEvent(e)

    def dropEvent(self, e):
        pos = e.position().toPoint()
        n = self.itemAt(pos)
        source = self.currentItem()
        if self.w.live or self.w.sending or self.w.scrub_track:
            e.ignore()
            return
        if e.source() is self and getattr(source, "effect", -1) >= 0:
            if n and self.fx.drop(
                source, n, pos.y() >= self.visualItemRect(n).center().y()
            ):
                e.setDropAction(Qt.MoveAction)
                e.accept()
            else:
                e.ignore()
            return
        if n and hasattr(n, "layer"):
            n = self.leaves[n.start]
        at, path = self.w.items.count(), []
        if n:
            rect = self.visualItemRect(n)
            y = (pos.y() - rect.top()) / max(1, rect.height())
            if n.group and (not n.path or 0.25 <= y <= 0.75):
                at, path = n.end, n.path
            else:
                at = n.start if y < 0.5 else n.end
                path = n.parent().path
        if e.source() is self:
            self.move_branch(self.currentItem(), at, path)
            e.setDropAction(Qt.MoveAction)
        elif e.mimeData().hasUrls():
            files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
            self.w.insert(files, at, chain=path)
            e.setDropAction(Qt.CopyAction)
        else:
            return
        e.accept()
