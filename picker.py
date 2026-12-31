from icons import Action
import json, emoji
from pathlib import Path
from PySide6.QtCore import QEvent, QTimer, Qt, QSize, QUrl, QStandardPaths
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QComboBox,
    QFileDialog,
)
from PySide6.QtGui import QMovie, QIcon, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from canvas import icon


def catalog(gif):
    seen = set()
    for group in json.loads(Path(__file__).with_name("emoji.json").read_text(encoding="utf-8")):
        for item in group["emoji"]:
            if gif and not item.get("animated"):
                continue
            char = "".join(map(chr, item["base"]))
            name = " ".join(item["shortcodes"]).replace(":", "").replace("-", " ")
            key = "_".join(format(n, "x") for n in item["base"] if n != 65039)
            seen.add(char)
            yield (
                name or emoji.demojize(char).strip(":").replace("_", " "),
                char,
                key,
                group["group"],
            )
    if not gif:
        for char, data in emoji.EMOJI_DATA.items():
            if char not in seen and data["status"] == 2 and data["E"] <= 15.1:
                yield data["en"].strip(":").replace("_", " "), char, "", ""


class Picker(QDialog):
    def __init__(self, parent, gif=False):
        super().__init__(parent)
        self.gif = gif
        self.setWindowTitle("Find animated GIFs" if gif else "Insert emoji")
        self.resize(710, 510)
        self.net = QNetworkAccessManager(self)
        self.serial = 0
        self.data = list(catalog(gif))
        self.local = []
        layout = QVBoxLayout(self)
        if gif:
            self.source = QComboBox()
            self.source.addItems(
                ["Google Noto • animated GIFs", "Search a local folder…"]
            )
            layout.addWidget(self.source)
            self.source.activated.connect(self.folder)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name, category or emoji")
        layout.addWidget(self.search)
        self.suggest = QLabel()
        self.suggest.setTextFormat(Qt.PlainText)
        self.suggest.setStyleSheet("text-align:left;color:#8ae2ce")
        self.suggest.mousePressEvent = lambda e: self.complete()
        self.suggest.hide()
        layout.addWidget(self.suggest)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.list = QListWidget()
        self.list.setIconSize(QSize(38, 38))
        row.addWidget(self.list)
        self.pic = QLabel("Select to preview")
        self.pic.setFixedSize(256, 256)
        self.pic.setAlignment(Qt.AlignCenter)
        row.addWidget(self.pic)
        self.go = Action("Add GIF to playlist" if gif else "Insert emoji")
        self.go.setEnabled(False)
        layout.addWidget(self.go)
        self.go.clicked.connect(self.accept)
        self.list.currentItemChanged.connect(self.choose)
        self.list.itemDoubleClicked.connect(
            lambda *_: self.accept() if self.go.isEnabled() else None
        )
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.preview)
        self.list.setMouseTracking(True)
        self.list.itemEntered.connect(self.list.setCurrentItem)
        self.search.installEventFilter(self)
        self.go.setAutoDefault(False)
        self.search.textChanged.connect(self.populate)
        self.populate()
        self.search.setFocus()

    def folder(self, index):
        if index:
            path = QFileDialog.getExistingDirectory(self, "Choose a GIF folder")
            if path:
                self.local = [
                    (f.stem, "", str(f), "")
                    for f in Path(path).rglob("*")
                    if f.suffix.lower() == ".gif" and f.is_file()
                ]
            else:
                self.source.setCurrentIndex(0)
        self.populate()

    def eventFilter(self, obj, event):
        if obj is self.search and event.type() == QEvent.KeyPress:
            key = event.key()
            if key in (Qt.Key_Up, Qt.Key_Down) and self.list.count():
                offset = 1 if key == Qt.Key_Down else -1
                self.list.setCurrentRow(
                    max(0, min(self.list.count() - 1, self.list.currentRow() + offset))
                )
                self.list.scrollToItem(self.list.currentItem())
                return True
            if (
                key in (Qt.Key_Tab, Qt.Key_Return, Qt.Key_Enter)
                and self.suggest.isVisible()
            ):
                self.complete()
                return True
        return super().eventFilter(obj, event)

    def complete(self):
        item = self.list.currentItem()
        if not item:
            return
        name = item.text()
        self.search.setText(name)
        self.search.setFocus()
        self.search.setCursorPosition(len(name))

    def populate(self, *_):
        self.delay.stop()
        self.serial += 1
        self.list.clear()
        self.suggest.hide()
        self.go.setEnabled(False)
        self.pic.setText("Select to preview")
        data = self.local if self.gif and self.source.currentIndex() else self.data
        query = self.search.text().strip().casefold()
        words = query.split()
        predictive = len(query) >= 3
        results = []
        for name, char, key, group in data:
            norm = name.casefold()
            if not all(w in f"{norm} {char} {group.casefold()}" for w in words):
                continue
            rank = (
                0
                if norm == query
                else 1
                if norm.startswith(query)
                else 2
                if any(w.startswith(query) for w in norm.split())
                else 3
                if query in norm
                else 4
            )
            results.append((rank, name, char, key))
        if predictive:
            results.sort(key=lambda r: (r[0], len(r[1]), r[1]))
        self.list.setUpdatesEnabled(False)
        for _, name, char, key in results:
            item = QListWidgetItem(name)
            item.setData(Qt.UserRole, (name, char, key))
            self.list.addItem(item)
        self.list.setUpdatesEnabled(True)
        self.list.scrollToTop()
        self.icons()
        if not hasattr(self, "listening"):
            self.list.verticalScrollBar().valueChanged.connect(self.icons)
            self.listening = True
        if not results:
            self.pic.setText("No matches")
        elif predictive:
            self.list.setCurrentRow(0)

    def icons(self, *_):
        i = max(0, self.list.indexAt(self.list.rect().topLeft()).row())
        for j in range(i, min(i + 24, self.list.count())):
            item = self.list.item(j)
            if item and item.icon().isNull():
                c = item.data(Qt.UserRole)[1]
                if c:
                    item.setIcon(QIcon(QPixmap.fromImage(icon(c))))

    def choose(self, item, *_):
        self.serial += 1
        self.delay.stop()
        if hasattr(self, "movie"):
            self.movie.stop()
        self.go.setEnabled(False)
        self.suggest.hide()
        if not item:
            return
        query = self.search.text().strip()
        if len(query) >= 3 and item.text().casefold() != query.casefold():
            self.suggest.setText(
                f"{item.text()[:48]}    •    Tab to complete     ↑ ↓ to browse"
            )
            self.suggest.show()
        if self.gif:
            self.pic.setText("Loading preview…")
            self.delay.start(180)
        else:
            self.preview()

    def preview(self):
        serial = self.serial
        item = self.list.currentItem()
        if not item:
            return
        name, c, key = item.data(Qt.UserRole)
        if not self.gif:
            self.result_value = c
            self.pic.setPixmap(QPixmap.fromImage(icon(c)))
            self.go.setEnabled(True)
            return
        if not c:
            self.play(Path(key))
            return
        path = (
            Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
            / "noto-gifs"
            / f"{key}.gif"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            self.play(path)
            return
        self.pic.setText("Loading GIF…")
        request = QNetworkRequest(
            QUrl(f"https://fonts.gstatic.com/s/e/notoemoji/latest/{key}/512.gif")
        )
        request.setTransferTimeout(15000)
        reply = self.net.get(request)

        def done():
            data = bytes(reply.readAll())
            reply.deleteLater()
            if self.serial != serial:
                return
            if data.startswith(b"GIF") and len(data) < 20000000:
                path.write_bytes(data)
                self.play(path)
            else:
                self.pic.setText("GIF unavailable. Try another.")

        reply.finished.connect(done)

    def play(self, path):
        self.movie = QMovie(str(path))
        self.movie.jumpToFrame(0)
        size = self.movie.currentPixmap().size()
        if size.isValid():
            self.movie.setScaledSize(size.scaled(250, 250, Qt.KeepAspectRatio))
        if not self.movie.isValid():
            self.pic.setText("Cannot read GIF")
            return
        self.pic.setMovie(self.movie)
        self.movie.finished.connect(self.movie.start)
        self.movie.start()
        self.result_value = str(path)
        self.go.setEnabled(True)
