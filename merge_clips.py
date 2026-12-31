"""Stage clip order without touching the timeline until the user commits."""

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QAbstractItemView,
)
from icons import Action, icon
from layers import rows


class MergeDialog(QDialog):
    def __init__(self, w, indices, anchor):
        super().__init__(w)
        self.setWindowTitle("Merge clips")
        self.setMinimumWidth(405)
        layout = QVBoxLayout(self)
        heading = QLabel(f"Merge {len(indices)} clips")
        heading.setObjectName("heading")
        layout.addWidget(heading)
        layout.addWidget(
            QLabel("Drag rows to set the layer order. Numbers follow timeline order.")
        )
        layout.addWidget(QLabel("FRONT  •  Top layer"))
        self.order = QListWidget()
        self.order.setAccessibleName("Layer order, front to back")
        self.order.setDragDropMode(QAbstractItemView.InternalMove)
        self.order.setDefaultDropAction(Qt.MoveAction)
        self.order.setDragDropOverwriteMode(False)
        self.order.setIconSize(QSize(44, 44))
        self.order.setTextElideMode(Qt.ElideMiddle)
        self.order.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.order.setSpacing(2)
        layout.addWidget(self.order, 1)
        numbers = {row: i + 1 for i, row in enumerate(sorted(indices))}
        for row in indices:
            leaf = w.tree.leaves[row]
            name = leaf.text(0).partition("  ")[2]
            n = len(rows(leaf.clip))
            text = f"{numbers[row]}    {name}\n      {leaf.text(1)}  •  {n} layer{'s' if n != 1 else ''}"
            thumb = w.strip.previews.get(row)
            entry = QListWidgetItem(
                QIcon(thumb) if thumb else icon("Insert clip"), text
            )
            entry.setData(Qt.UserRole, row)
            entry.setToolTip(f"Timeline clip {row + 1} • {name}")
            entry.setFlags(entry.flags() & ~Qt.ItemIsDropEnabled)
            entry.setSizeHint(QSize(0, 54))
            self.order.addItem(entry)
        self.order.setCurrentRow(0)
        layout.addWidget(QLabel("BACK  •  Bottom layer"))
        note = QLabel(
            f"Clip {numbers[anchor]} keeps its position, {w.tree.leaves[anchor].text(1)} duration, fades and background."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        bar = QHBoxLayout()
        layout.addLayout(bar)

        def button(name, hint, callback):
            b = Action(name)
            b.setAccessibleName(hint)
            b.setToolTip(hint)
            b.setAutoDefault(False)
            b.clicked.connect(lambda: callback())
            bar.addWidget(b)
            return b

        self.up = button("Raise layer", "Move toward front", lambda: self.move_row(-1))
        self.down = button("Lower layer", "Move toward back", lambda: self.move_row(1))
        bar.addStretch()
        button("Cancel", "Cancel merge", self.reject)
        self.apply = button("Apply settings", "Merge clips in this order", self.accept)
        self.apply.setObjectName("primary")
        self.apply.setIcon(icon("Apply settings", "#09231f"))
        self.order.currentRowChanged.connect(self.buttons)
        self.order.model().rowsMoved.connect(self.buttons)
        self.buttons()
        self.resize(440, min(630, 220 + 58 * len(indices)))

    def buttons(self, *_):
        row = self.order.currentRow()
        self.up.setEnabled(row > 0)
        self.down.setEnabled(0 <= row < self.order.count() - 1)

    def move_row(self, step):
        row = self.order.currentRow()
        target = row + step
        if row >= 0 and 0 <= target < self.order.count():
            item = self.order.takeItem(row)
            self.order.insertItem(target, item)
            self.order.setCurrentRow(target)
            self.buttons()

    def front_to_back(self):
        return [self.order.item(i).data(Qt.UserRole) for i in range(self.order.count())]
