"""Two tab groups for the SpinShow workspace, independent of show metadata."""

from PySide6.QtCore import Qt, QRect, QTimer, QPoint, QEvent
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QTabBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QMenu,
    QSplitter,
)
from library import read_json, write_json


class DockBar(QTabBar):
    def __init__(self, docks):
        super().__init__()
        self.docks = docks
        self.press = None
        self.setFocusPolicy(Qt.ClickFocus)
        self.setExpanding(False)
        self.currentChanged.connect(self.color_tab)

    def color_tab(self, index):
        self.setProperty("live", index >= 0 and self.tabText(index) == "Live")
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        i = self.tabAt(event.position().toPoint())
        if event.button() == Qt.LeftButton and i >= 0:
            self.press = (event.position().toPoint(), i)

    def mouseMoveEvent(self, event):
        if not self.press or not event.buttons() & Qt.LeftButton:
            return super().mouseMoveEvent(event)
        start, i = self.press
        pos = event.position().toPoint()
        if (
            self.docks.dragging
            or (pos - start).manhattanLength() >= QApplication.startDragDistance()
        ):
            self.setCursor(Qt.ClosedHandCursor)
            self.docks.hover(self.tabText(i), self.mapTo(self.docks.window, pos))

    def mouseReleaseEvent(self, event):
        dragging = self.docks.dragging
        press, self.press = self.press, None
        self.unsetCursor()
        super().mouseReleaseEvent(event)
        if dragging and press:
            pos = self.mapTo(self.docks.window, event.position().toPoint())
            self.docks.finish(self.tabText(press[1]), pos)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.press:
            self.press = None
            self.unsetCursor()
            self.docks.cancel()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        i = self.tabAt(event.pos())
        if i < 0:
            return
        name = self.tabText(i)
        menu = QMenu(self)
        left = menu.addAction("Dock left")
        right = menu.addAction("Dock right")
        reset = menu.addAction("Restore default layout")
        choice = menu.exec(event.globalPos())
        menu.deleteLater()
        if choice in (left, right):
            self.docks.dock(name, int(choice == right))
        elif choice == reset:
            self.docks.restore({})
            self.docks.save()


class Divider(QSplitter):
    def __init__(self, orientation, docks):
        super().__init__(orientation)
        self.docks = docks
        self.setChildrenCollapsible(False)
        self.setHandleWidth(7)
        self.setStyleSheet("""
            QSplitter::handle {background:#243344; border-radius:3px;}
            QSplitter::handle:hover, QSplitter::handle:pressed {background:#51bba9;}
        """)
        self.splitterMoved.connect(self.moved)

    def createHandle(self):
        handle = super().createHandle()
        handle.setToolTip("Drag to resize • Double-click to reset")
        handle.installEventFilter(self)
        return handle

    def eventFilter(self, obj, event):
        if event.type() == QEvent.MouseButtonDblClick and event.button() == Qt.LeftButton:
            if self.orientation() == Qt.Vertical:
                self.docks.extra = 0
            else:
                side = 0 if obj is self.handle(1) else 1
                self.docks.widths[side] = 340
            self.docks.fit()
            self.docks.save()
            return True
        return super().eventFilter(obj, event)

    def moved(self, position, index):
        d = self.docks
        if self.orientation() == Qt.Horizontal:
            side = 0 if index == 1 else 1
            d.widths[side] = self.sizes()[2 * side]
        else:
            d.extra = max(0, self.sizes()[1] - d.tracks.minimumSizeHint().height())
        d.save()
        d.window.paint_preview()


class Docks:
    def __init__(self, w):
        self.window = w
        self.path = w.shows.parent / "workspace.json"
        self.horizontal = Divider(Qt.Horizontal, self)
        self.vertical = Divider(Qt.Vertical, self)
        self.tracks = QWidget()
        self.rows = QVBoxLayout(self.tracks)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(4)
        self.dragging = False
        self.groups = []
        self.panels = []
        self.hints = []
        for side in range(2):
            panel = QWidget()
            panel.setMinimumWidth(265)
            layout = QVBoxLayout(panel)
            layout.setContentsMargins(0, 0, 0, 0)
            tabs = QTabWidget()
            tabs.setTabBar(DockBar(self))
            tabs.setObjectName("displayTabs")
            layout.addWidget(tabs, 1)
            self.panels.append(panel)
            self.groups.append(tabs)
            hint = QLabel(w)
            hint.setAlignment(Qt.AlignCenter)
            hint.setAttribute(Qt.WA_TransparentForMouseEvents)
            hint.hide()
            self.hints.append(hint)

    def setup(self):
        tabs = self.groups[0]
        self.pages = {tabs.tabText(i): tabs.widget(i) for i in range(tabs.count())}
        self.restore(read_json(self.path))
        QTimer.singleShot(0, self.window, self.layout)

    def restore(self, data):
        size = data.get("panel_sizes")
        if not isinstance(size, list) or len(size) != 3 or not all(
            type(n) is int and 0 <= n <= 16384 for n in size
        ):
            size = [340, 340, 0]
        self.widths = size[:2]
        self.extra = size[2]
        order = data.get("sides")
        if isinstance(order, list) and all(isinstance(side, list) for side in order):
            order = [
                ["Show" if n == "Preview" else n for n in side if n != "Layers"]
                for side in order
            ]
        if not (
            isinstance(order, list)
            and len(order) == 2
            and all(
                isinstance(side, list) and all(isinstance(n, str) for n in side)
                for side in order
            )
            and sorted(order[0] + order[1]) == sorted(self.pages)
        ):
            order = [list(self.pages), []]
        for tabs in self.groups:
            tabs.clear()
        for side, names in enumerate(order):
            for name in names:
                self.insert(name, side)
            self.groups[side].setCurrentIndex(0)
        self.layout()

    def insert(self, name, side, index=-1):
        tabs = self.groups[side]
        if index < 0:
            index = tabs.count()
        i = tabs.insertTab(index, self.pages[name], name)
        tabs.setTabToolTip(
            i, "Drag to dock left or right • Right-click for layout options"
        )
        tabs.setCurrentIndex(i)

    def layout(self):
        for tabs, panel in zip(self.groups, self.panels):
            tabs.tabBar().setUsesScrollButtons(True)
            panel.setVisible(tabs.count() > 0)
        QTimer.singleShot(0, self.window, self.fit)

    def fit(self):
        if self.vertical.count() != 2:
            return
        left, right = [width if tabs.count() else 0 for width, tabs in zip(self.widths, self.groups)]
        space = self.horizontal.width() - self.horizontal.handleWidth() * sum(bool(x) for x in (left, right))
        self.horizontal.setSizes([left, max(1, space - left - right), right])
        self.fit_tracks()

    def fit_tracks(self):
        if self.vertical.count() != 2:
            return
        height = self.tracks.minimumSizeHint().height() + self.extra
        self.vertical.setSizes([max(1, self.vertical.height() - self.vertical.handleWidth() - height), height])
        QTimer.singleShot(0, self.window.view, self.window.paint_preview)

    def reset_sizes(self):
        self.widths = [340, 340]
        self.extra = 0
        self.fit()
        self.save()

    def save(self):
        try:
            write_json(
                self.path,
                {
                    "panel_sizes": [*self.widths, self.extra],
                    "sides": [
                        [tabs.tabText(i) for i in range(tabs.count())]
                        for tabs in self.groups
                    ]
                },
            )
        except OSError as exc:
            self.window.status.setText(f"Could not save layout • {exc}")

    def dock(self, name, side, index=-1):
        for group in self.groups:
            i = group.indexOf(self.pages[name])
            if i >= 0:
                group.removeTab(i)
                break
        self.insert(name, side, index)
        self.layout()
        self.save()

    def targets(self):
        view = self.window.view
        top = view.mapTo(self.window, QPoint()).y()
        width = max(210, min(365, self.window.width() // 4))
        return [
            QRect(0, top, width, view.height() + 36),
            QRect(self.window.width() - width, top, width, view.height() + 36),
        ]

    def hover(self, name, pos):
        self.dragging = True
        for hint, rect, title in zip(self.hints, self.targets(), ("left", "right")):
            active = rect.contains(pos)
            hint.setGeometry(rect)
            hint.setText(f"Dock {name} {title}")
            color = "rgba(27,83,79,220)" if active else "rgba(20,34,48,190)"
            border = "#86ead2" if active else "#67929a"
            hint.setStyleSheet(
                f"background:{color};border:2px dashed {border};color:#e7fff9;font-weight:600;border-radius:9px;"
            )
            hint.show()
            hint.raise_()

    def cancel(self):
        self.dragging = False
        for hint in self.hints:
            hint.hide()

    def finish(self, name, pos):
        self.cancel()
        for side, rect in enumerate(self.targets()):
            if not rect.contains(pos):
                continue
            tabs = self.groups[side]
            bar = tabs.tabBar()
            index = bar.tabAt(bar.mapFrom(self.window, pos)) if tabs.isVisible() else -1
            if index >= 0 or tabs.indexOf(self.pages[name]) < 0:
                self.dock(name, side, index)
            return
