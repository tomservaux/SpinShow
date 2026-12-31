from backdrop import fill_filter
from clip_transform import spatial_filter
from pathlib import Path
import subprocess, tempfile, os, re
from imageio_ffmpeg import get_ffmpeg_exe
from PySide6.QtCore import Qt, QStandardPaths, QRectF, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QPolygon
from PySide6.QtWidgets import QWidget, QToolTip
from PySide6.QtCore import QPoint


def length(path, default=5):
    if Path(path).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        return default
    p = subprocess.run(
        [
            get_ffmpeg_exe(),
            "-hide_banner",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            path,
        ],
        capture_output=True,
        timeout=10,
    )
    match = re.search(rb"Duration: (\d+):(\d+):([\d.]+)", p.stderr)
    if not match:
        return default
    h, m, s = map(float, match.groups())
    return max(0.2, round(h * 3600 + m * 60 + s, 2))


def plan(items):
    start = 0
    out = []
    for j, (path, dur, fadein, fadeout, cross, *offset) in enumerate(items):
        overlap = min(cross, dur / 2, items[j + 1][1] / 2) if j < len(items) - 1 else 0
        out.append(
            (path, start, dur, min(fadein, dur / 2), min(fadeout, dur / 2), overlap)
        )
        start += dur - overlap
    return out, round(start, 3)


from previews import Previews


class Strip(QWidget):
    seek = Signal(int, float)
    scrubStarted = Signal()
    scrubEnded = Signal()
    moved = Signal(int, int)
    resized = Signal(int, float, float)
    inserted = Signal(int, object)

    def __init__(self, remote=False):
        super().__init__()
        self.setMinimumHeight(56)
        self.remote = remote
        self.merge_target = None
        self.folded = {}
        self.starts = {}
        self.bands = {}
        self.numbers = {}
        self.tracking = False
        self.cue_mode = False
        self.snap = 0.0
        self.fit = False
        self.items = []
        self.index = -1
        self.total = self.position = 0
        self.action = None
        self.marker = None
        self.setAcceptDrops(not remote)
        self.setMouseTracking(True)
        self.previews = Previews(self)
        self.sources = []
        self.resolve = lambda path: path
        self.padding = "black"

    def leaveEvent(self, event):
        self.previews.hide()
        super().leaveEvent(event)

    def hideEvent(self, event):
        self.previews.hide()
        super().hideEvent(event)

    def sync(self, items, index):
        self.offsets = [it[5] if len(it) > 5 else 0 for it in items]
        self.items, self.total = plan(items)
        sources = self.sources if self.remote else [self.resolve(it[0]) for it in items]
        self.previews.sync(
            sources,
            self.offsets,
            self.padding,
            [tuple(it[6:]) for it in items],
        )
        self.index = index
        if not hasattr(self, "tree"):
            self.update_width()
        self.update()

    def update_width(self):
        self.visible_slots = [
            i
            for i in range(len(self.items))
            if i not in self.folded or self.folded[i].start == i
        ]
        self.setMinimumWidth(sum(self.slot_width(i) for i in self.visible_slots))

    def slot_width(self, i):
        return (142 if i in self.folded else 88) + 16 * max(
            0, len(self.starts.get(i, ())) - 1
        )

    def bounds(self):
        if not self.folded and not self.starts:
            extra = max(0, self.width() - 4 - 85 * len(self.items))
            edges = [2.0]
            for _, _, dur, _, _, cross in self.items:
                edges.append(
                    edges[-1] + 85 + extra * (dur - cross) / max(0.001, self.total)
                )
            return edges
        extra = max(0, self.width() - 4 - self.minimumWidth())
        edges = [2.0]
        for i in self.visible_slots:
            end = self.folded[i].end if i in self.folded else i + 1
            span = sum(row[2] - row[5] for row in self.items[i:end])
            rate = self.slot_width(i) / max(0.001, span) + extra / max(
                0.001, self.total
            )
            for row in self.items[i:end]:
                edges.append(edges[-1] + (row[2] - row[5]) * rate)
        return edges

    def toggle_at(self, pos):
        if not self.starts or pos.y() >= 14:
            return None
        i = self.hit(pos.x())
        if i in self.folded:
            i = self.folded[i].start
        offset = pos.x() - self.bounds()[i] - 8
        n = int(offset // 16)
        groups = self.starts.get(i, ())
        return groups[n] if 0 <= n < len(groups) else None

    def playhead_x(self):
        edges = self.bounds()
        for i, (_, start, duration, _, _, cross) in enumerate(self.items):
            span = duration - cross
            if self.position < start + span:
                progress = max(0, (self.position - start) / span)
                return round(edges[i] + progress * (edges[i + 1] - edges[i]))
        return round(edges[-1])

    def track(self, seconds, follow=True):
        self.position = min(self.total, max(0, seconds))
        self.tracking = True
        if follow and self.items and self.action is None and hasattr(self, "scroll"):
            self.scroll.ensureVisible(self.playhead_x(), 34, 32, 0)
        self.update()

    def quantize(self, seconds):
        if self.snap <= 0:
            return seconds
        return round(int(seconds / self.snap + 0.5) * self.snap, 2)

    def slot(self, x):
        b = self.bounds()
        if self.folded:
            i = self.hit(x)
            if i in self.folded:
                node = self.folded[i]
                return node.start if x < (b[node.start] + b[node.end]) / 2 else node.end
        if self.snap and self.items and not self.remote:
            i = self.hit(x)
            _, start, duration, _, _, cross = self.items[i]
            pos = start + (duration - cross) * max(
                0, min(1, (x - b[i]) / (b[i + 1] - b[i]))
            )
            quantized = self.quantize(pos)
            cuts = [it[1] for it in self.items] + [self.total]
            if x <= b[0] + 3:
                return 0
            if x >= b[-1] - 3:
                return len(self.items)
            return min(
                self.visible_slots + [len(self.items)],
                key=lambda k: abs(cuts[k] - quantized),
            )
        return sum(x >= (l + r) / 2 for l, r in zip(b, b[1:]))

    def hit(self, x):
        b = self.bounds()
        return min(len(self.items) - 1, max(0, sum(x >= v for v in b) - 1))

    def scrub(self, x):
        i = self.hit(x)
        b = self.bounds()
        _, start, dur, _, _, cross = self.items[i]
        self.seek.emit(
            i, start + (dur - cross) * max(0, min(1, (x - b[i]) / (b[i + 1] - b[i])))
        )

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.items:
            p.setPen(QColor("#b4c5d9"))
            p.drawText(
                self.rect(),
                Qt.AlignCenter,
                "Refresh to load the fan playlist"
                if self.remote
                else "Drop media here or copy Live to Preview",
            )
        font = p.font()
        font.setPixelSize(11)
        p.setFont(font)
        extra = max(0, self.height() - 56)
        mid = extra // 2
        b = self.bounds()
        for i, (path, start, dur, fi, fo, x) in enumerate(self.items):
            group = self.folded.get(i)
            if group and group.start != i:
                continue
            end = group.end if group else i + 1
            if group:
                last = self.items[end - 1]
                dur = round(last[1] + last[2] - start, 3)
                x = last[5]
            l = b[i]
            w = b[end] - l
            offset = 4
            for node in self.starts.get(i, ()):
                offset = max(offset, 8)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(node.tint))
                p.drawRoundedRect(QRectF(l + offset, 0, 14, 13), 3, 3)
                p.setPen(QPen(QColor("#101924"), 1.6))
                cx = int(l + offset + 7)
                p.drawLine(cx - 4, 6, cx + 4, 6)
                if not node.isExpanded():
                    p.drawLine(cx, 2, cx, 10)
                offset += 16
            p.setPen(QColor("#b8ccd8"))
            label = f"{start:g}s"
            if i in self.starts and not group:
                label += "  " + self.starts[i][-1].text(0)
            p.drawText(
                QRectF(l + offset, -1, w - offset - 2, 14),
                Qt.AlignLeft,
                p.fontMetrics().elidedText(label, Qt.ElideRight, int(w - offset - 2)),
            )
            p.setPen(
                QPen(QColor("#8ae2ce") if i == self.index else QColor("#536888"), 1)
            )
            p.setBrush(
                QColor(
                    "#20756e"
                    if i == self.index
                    else ["#314968", "#474168", "#294f60"][i % 3]
                )
            )
            if i in self.bands:
                tint = QColor(self.bands[i].tint)
                active = i in self.numbers if self.numbers else i <= self.index < end
                p.setBrush(tint.darker(200 if active else 295 if i % 2 else 260))
                p.setPen(
                    QPen(QColor("#ffffff") if active else tint, 2 if active else 1)
                )
            p.drawRoundedRect(QRectF(l + 1, 14, w - 3, 41 + extra), 5, 5)
            p.setPen(Qt.white)
            title = (
                path
                if self.remote
                else (
                    "↗ " + path.split("/", 3)[-1]
                    if path.startswith("ms52://")
                    else Path(path).stem
                )
            )
            title = re.sub(
                r"[_ -]+\d{3,5}x\d{3,5}(?:px)?(?:_en)?(?=_|$)", "", title, flags=re.I
            ).replace("_", " ")
            if group:
                title = group.text(0)
            elif (
                not self.remote and hasattr(self, "tree") and i < len(self.tree.leaves)
            ):
                from layers import CLIP_DATA

                title = (self.tree.leaves[i].clip.data(CLIP_DATA) or {}).get(
                    "clip"
                ) or title
            fm = p.fontMetrics()
            pad = 5 if self.remote else 9
            room = int(w) - 2 * pad - 1
            pic = self.previews.get(i)
            if pic:
                size = min((28 if w < 145 else 38) + extra, max(28, int(w * .4)))
                p.drawPixmap(int(l + pad), int(34 + mid - size / 2), size, size, pic)
                room -= size + 3
                pad += size + 3
            first = title
            second = ""
            if fm.horizontalAdvance(title) > room:
                k = 1
                while k < len(title) and fm.horizontalAdvance(title[: k + 1]) <= room:
                    k += 1
                space = title.rfind(" ", 0, k + 1)
                if space > k * 0.52 or (
                    space > 0 and fm.horizontalAdvance(title[space:].strip()) <= room
                ):
                    k = space
                first = title[:k]
                second = fm.elidedText(title[k:].strip(), Qt.ElideMiddle, room)
            p.drawText(
                QRectF(l + pad, mid + (14 if second else 19), room, 14), Qt.AlignLeft, first
            )
            if second:
                p.drawText(QRectF(l + pad, 26 + mid, room, 14), Qt.AlignLeft, second)
            p.setPen(QColor("#c2f5e8"))
            p.drawText(
                QRectF(l + pad, 39 + mid, room, 14),
                Qt.AlignLeft,
                f"{dur:g}s" + (f" ⇄ {x:g}s" if x and w > 108 else ""),
            )
            if not self.remote and not group:
                p.fillRect(QRectF(l + 3, 26 + mid, 2, 15), QColor("#bed4de"))
                p.fillRect(QRectF(b[i + 1] - 7, 26 + mid, 2, 15), QColor("#bed4de"))
            if i in self.numbers:
                num = str(self.numbers[i])
                width = max(18, p.fontMetrics().horizontalAdvance(num) + 8)
                badge = QRectF(l + 8, 16, width, 17)
                p.setBrush(QColor("#89f5dc"))
                p.setPen(QPen(QColor("#0b1c26"), 1))
                p.drawRoundedRect(badge, 5, 5)
                p.drawText(badge, Qt.AlignCenter, num)
        if self.items and (not self.remote or self.tracking):
            x = self.playhead_x()
            color = QColor("#ffb76e" if self.remote else "#65ffde")
            p.setPen(QPen(QColor(5, 12, 20, 200), 5))
            p.drawLine(x, 9, x, self.height() - 1)
            p.setPen(QPen(color, 2))
            p.drawLine(x, 8, x, self.height() - 1)
            p.setBrush(color)
            p.setPen(QPen(QColor("#101924"), 1))
            p.drawPolygon(
                QPolygon(
                    [
                        QPoint(x - 6, 0),
                        QPoint(x + 6, 0),
                        QPoint(x + 6, 7),
                        QPoint(x, 14),
                        QPoint(x - 6, 7),
                    ]
                )
            )
        if self.merge_target is not None and self.merge_target < len(self.items):
            i = self.merge_target
            box = QRectF(b[i] + 2, 15, b[i + 1] - b[i] - 5, 39 + extra)
            p.setBrush(QColor(9, 32, 35, 225))
            p.setPen(QPen(QColor("#80ffea"), 2))
            p.drawRoundedRect(box, 5, 5)
            p.drawText(box, Qt.AlignCenter, "+ Add layers")
        if self.marker is not None:
            at = int(b[min(self.marker, len(self.items))])
            p.setPen(QPen(QColor("#80ffea"), 4))
            p.drawLine(at, 0, at, self.height() - 1)
        p.end()

    def on_playhead(self, event):
        x = event.position().x()
        if self.cue_mode or event.position().y() < 14:
            return True
        if self.remote and not self.tracking:
            return False
        if self.hit(x) in self.folded:
            return abs(x - self.playhead_x()) <= 6
        # Keep edge grips available for trimming even at a cut.
        return abs(x - self.playhead_x()) <= (10 if self.remote else 6) and (
            self.remote or min(abs(x - b) for b in self.bounds()) >= 8
        )

    def mouseDoubleClickEvent(self, event):
        pos = event.position()
        if (self.remote or not self.items or not hasattr(self, "tree")
                or event.button() != Qt.LeftButton or event.modifiers()
                or self.toggle_at(pos) or pos.y() < 14 or pos.x() >= self.bounds()[-1]):
            return
        self.previews.hide()
        i = self.hit(pos.x())
        self.tree.activate_node(self.folded.get(i) or self.tree.leaves[i])

    def mousePressEvent(self, event):
        if (
            self.remote
            or not self.isEnabled()
            or not self.items
            or event.button() != Qt.LeftButton
        ):
            return
        x = event.position().x()
        i = self.hit(x)
        b = self.bounds()
        self.previews.hide()
        toggle = self.toggle_at(event.position())
        if toggle:
            self.tree.toggle(toggle)
            return
        if hasattr(self, "tree") and event.modifiers() & (
            Qt.ControlModifier | Qt.ShiftModifier
        ):
            self.tree.pick(i, event.modifiers())
            return
        self.anchor = x
        self.src = i
        self.original = self.items[i][2]
        self.initial_offset = self.offsets[i]
        self.rate = max(0.025, self.original / (b[i + 1] - b[i]))
        if self.on_playhead(event):
            self.action = "seek"
            self.setCursor(Qt.ClosedHandCursor)
            self.scrubStarted.emit()
            self.scrub(x)
        elif i in self.folded:
            self.action = "group"
        elif not self.remote and min(x - b[i], b[i + 1] - x) < 11:
            self.action = "trim"
            self.left = x - b[i] < 11
            self.popup(event)
        else:
            self.action = "move"

    def popup(self, event):
        _, start, duration, *_ = self.items[self.src]

        def stamp(seconds):
            ticks = round(seconds * 100)
            return f"{ticks // 6000:02}:{ticks // 100 % 60:02}.{ticks % 100:02}"

        note = f"Start  {stamp(start)}    End  {stamp(start + duration)}    Length  {stamp(duration)}"
        QToolTip.showText(
            event.globalPosition().toPoint() + QPoint(12, -64), note, self
        )

    def scroll_edge(self, x):
        viewport = self.parentWidget()
        if not viewport:
            return
        scroll = viewport.parentWidget()
        if not hasattr(scroll, "horizontalScrollBar"):
            return
        bar = scroll.horizontalScrollBar()
        if x - bar.value() < 24:
            bar.setValue(bar.value() - 16)
        elif x - bar.value() > viewport.width() - 24:
            bar.setValue(bar.value() + 16)

    def merge_hit(self, event):
        pos = event.position()
        if 14 <= pos.y() < self.height() and 2 <= pos.x() < self.bounds()[-1]:
            index = self.hit(pos.x())
        else:
            point = self.tree.viewport().mapFromGlobal(event.globalPosition().toPoint())
            node = (
                self.tree.itemAt(point)
                if self.tree.viewport().rect().contains(point)
                else None
            )
            if not node or node.group:
                return None
            index = node.start
        if index != self.src and index not in self.folded:
            return index

    def cancel_merge(self):
        self.merge_target = None
        self.action = None
        self.marker = None
        QToolTip.hideText()
        self.unsetCursor()
        self.update()

    def mouseMoveEvent(self, event):
        if not self.items:
            return
        x = event.position().x()
        if not self.action:
            if self.remote:
                self.previews.point(self.hit(x))
                self.setCursor(Qt.ArrowCursor)
                return
            toggle = self.toggle_at(event.position())
            if toggle:
                self.previews.hide()
                self.setCursor(Qt.PointingHandCursor)
                return
            if self.on_playhead(event):
                self.previews.hide()
                self.setCursor(Qt.OpenHandCursor)
                return
            i = self.hit(x)
            name, _, dur, *_ = self.items[i]
            self.previews.point(i)
            self.setCursor(
                Qt.SizeHorCursor
                if not self.remote
                and i not in self.folded
                and min(x - self.bounds()[i], self.bounds()[i + 1] - x) < 11
                else Qt.OpenHandCursor
            )
            return
        if (
            self.action == "move"
            and hasattr(self, "tree")
            and (event.position().y() < 0 or event.position().y() >= self.height())
        ):
            self.action = "merge"
            self.marker = None
        if self.action == "merge":
            self.merge_target = self.merge_hit(event)
            target = self.merge_target
            self.setCursor(
                Qt.DragCopyCursor if target is not None else Qt.ForbiddenCursor
            )
            note = (
                f"Layer on clip {target + 1}"
                if target is not None
                else "Drop on another clip to merge • Esc cancels"
            )
            QToolTip.showText(
                event.globalPosition().toPoint() + QPoint(10, -42), note, self
            )
            self.update()
            return
        if self.action == "seek":
            self.scroll_edge(x)
            self.scrub(x)
        elif self.action == "trim":
            delta = (x - self.anchor) * self.rate
            duration = round(
                min(3600, max(0.15, self.original + (-delta if self.left else delta))),
                2,
            )
            if self.snap:
                duration = min(
                    3600,
                    max(
                        self.snap if self.snap >= 0.15 else 0.15,
                        self.quantize(duration),
                    ),
                )
            offset = (
                max(0, self.initial_offset + self.original - duration)
                if self.left
                else self.initial_offset
            )
            self.resized.emit(self.src, duration, round(offset, 2))
            self.popup(event)
        elif abs(x - self.anchor) > 4:
            self.scroll_edge(x)
            self.marker = self.slot(x)
            if self.snap:
                cut = (
                    self.items[self.marker][1]
                    if self.marker < len(self.items)
                    else self.total
                )
                QToolTip.showText(
                    event.globalPosition().toPoint() + QPoint(12, -52),
                    f"Cut  {cut:g}s    Snap  {self.snap:g}s",
                    self,
                )
            self.update()

    def mouseReleaseEvent(self, event):
        QToolTip.hideText()
        action = self.action
        if action == "merge":
            target = self.merge_hit(event)
            self.cancel_merge()
            if target is not None:
                self.tree.merge(self.src, target)
            return
        if action == "seek":
            self.scrub(event.position().x())
            self.scrubEnded.emit()
            self.setCursor(Qt.OpenHandCursor)
        self.action = None
        mark = self.marker
        self.marker = None
        self.update()
        if action == "group" and self.src in self.folded:
            group = self.folded[self.src]
            if mark is None:
                self.tree.setCurrentItem(group)
            else:
                self.tree.move_folded(group, mark)
        if action == "move" and self.items:
            if mark is None:
                if self.numbers:
                    self.tree.select_row(self.src)
                    self.tree.selection_changed()
                self.scrub(event.position().x())
            else:
                dest = mark - int(mark > self.src)
                if dest != self.src:
                    self.moved.emit(self.src, dest)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() or event.mimeData().hasFormat(
            "application/x-ms52-index"
        ):
            event.setDropAction(Qt.CopyAction)
            event.accept()

    def dragMoveEvent(self, event):
        x = event.position().x()
        self.scroll_edge(x)
        self.marker = self.slot(x)
        self.update()
        event.setDropAction(Qt.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self.marker = None
        self.update()

    def dropEvent(self, event):
        index = self.slot(event.position().x())
        self.marker = None
        self.update()
        m = event.mimeData()
        if m.hasUrls():
            payload = [u.toLocalFile() for u in m.urls() if u.isLocalFile()]
        elif m.hasFormat("application/x-ms52-index"):
            try:
                payload = int(bytes(m.data("application/x-ms52-index")))
            except ValueError:
                return
        else:
            return
        event.setDropAction(Qt.CopyAction)
        event.accept()
        self.inserted.emit(index, payload)


def build(
    items,
    fit,
    destination=None,
    padding="black",
    *,
    preview_start=None,
    progress=None,
    segment=None,
    single_frame=False,
):
    clips, total = plan(items)
    if not clips:
        raise ValueError("Add media first.")
    root = (
        Path(QStandardPaths.writableLocation(QStandardPaths.MoviesLocation))
        / "SpinShow"
    )
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as temp:
        work = Path(temp)

        def run(args):
            command = [
                get_ffmpeg_exe(),
                "-v",
                "error",
                "-nostdin",
                "-y",
                "-filter_complex_threads",
                "2",
            ]
            if progress:
                command.extend(
                    ["-progress", "pipe:1", "-nostats", "-stats_period", "0.2"]
                )
            # Keep stderr separate so a long error message cannot block progress.
            with (
                tempfile.TemporaryFile() as errors,
                subprocess.Popen(
                    command + args, stdout=subprocess.PIPE, stderr=errors
                ) as proc,
            ):
                for line in proc.stdout:
                    if progress and line.startswith(b"frame="):
                        progress(int(line.split(b"=", 1)[1]))
                if proc.wait():
                    errors.seek(0)
                    raise ValueError(
                        errors.read().decode(errors="replace")[-400:]
                        or "Could not render the show."
                    )

        side = 450 if fit else 638
        args = []
        filters = []
        prev = "c0"
        # Jump over the leading portion of a long clip while retaining the
        # entire transition into the next input and the original fade clock.
        skip = 0
        if preview_start:
            skip = (
                max(0, int(min(preview_start, clips[0][2] - clips[0][5]) * 20) - 2) / 20
            )
            preview_start -= skip
        from composition import sources, composite, palette

        first = 0
        for i, (path, start, dur, fi, fo, cross) in enumerate(clips):
            skipped = skip if i == 0 else 0
            rows = sources(items[i])
            pose, color = palette(items[i][6:], padding)
            if color == "clear" and preview_start is None:
                color = "black"
            from composition import clip_fx, group_pose, layered, layer_groups

            if layered(pose):
                inputs, chain, out = composite(
                    rows,
                    side,
                    672,
                    color,
                    dur,
                    skip=skipped,
                    first=first,
                    tag=f"group{i}_",
                    effects=clip_fx(pose),
                    group_pose_values=group_pose(pose),
                    groups=layer_groups(pose),
                )
                args.extend(inputs)
                filters.extend(chain)
                f = f"{out}format=yuv444p,trim=duration={dur - skipped},settb=AVTB,setpts=PTS-STARTPTS"
            else:
                still = Path(path).suffix.lower() in (
                    ".png",
                    ".jpg",
                    ".jpeg",
                    ".webp",
                    ".bmp",
                )
                offset = (items[i][5] if len(items[i]) > 5 else 0) + skipped
                if offset and not still:
                    offset = offset % length(path)
                args += (
                    ["-protocol_whitelist", "file,pipe"]
                    + (
                        ["-loop", "1", "-framerate", "20"]
                        if still
                        else ["-stream_loop", "-1"]
                    )
                    + (["-ss", str(offset)] if offset and not still else [])
                    + ["-t", str(dur - skipped), "-i", path]
                )
                layout = spatial_filter(
                    side, 672, pose, skip=round(skipped * 20), duration=dur
                )
                f = (
                    f"[{first}:v]fps=20,{layout},split[b{i}][t{i}];"
                    f"[b{i}]{fill_filter(color, 672)}[bg{i}];[bg{i}][t{i}]overlay=shortest=1,format=yuv444p,"
                    f"trim=duration={dur - skipped},settb=AVTB,setpts=PTS-STARTPTS"
                )
            first += len(rows)
            if skipped and (fi or fo):
                f += f",setpts=PTS+{skipped}/TB"
            if fi:
                f += f",fade=in:d={fi}"
            if fo:
                f += f",fade=out:st={dur - fo}:d={fo}"
            if skipped and (fi or fo):
                f += ",setpts=PTS-STARTPTS"
            filters.append(f + f"[c{i}]")
            if i:
                overlap = clips[i - 1][-1]
                fx = (
                    f"xfade=transition=fade:duration={overlap}:offset={start - skip}"
                    if overlap
                    else "concat=n=2:v=1:a=0"
                )
                filters.append(
                    f"[{prev}][c{i}]{fx},fps=20,settb=AVTB,setpts=PTS-STARTPTS[out{i}]"
                )
            prev = f"out{i}" if i else "c0"
        if preview_start is not None:
            # Pace raw frames at playback speed without encoding a temporary movie.
            filters.append(
                f"[{prev}]trim=start={preview_start},setpts=PTS-STARTPTS,realtime[screen]"
            )
            return [
                get_ffmpeg_exe(),
                "-v",
                "error",
                "-nostdin",
                "-filter_complex_threads",
                "2",
                *args,
                "-filter_complex",
                ";".join(filters),
                "-map",
                "[screen]",
                "-an",
                "-threads",
                "1",
                "-pix_fmt",
                "rgb24",
                "-f",
                "rawvideo",
                "pipe:1",
            ]
        result = work / ("frame.png" if single_frame else "show.mp4")
        output = (
            ["-frames:v", "1", "-threads", "1", "-update", "1"]
            if single_frame
            else [
                "-t",
                str(segment[1] if segment else total),
                "-pix_fmt",
                "yuv420p",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "16",
                "-movflags",
                "+faststart",
            ]
        )
        run(
            args
            + ["-filter_complex", ";".join(filters), "-map", f"[{prev}]", "-an"]
            + (["-ss", str(segment[0])] if segment and segment[0] else [])
            + output
            + [str(result)]
        )
        if destination:
            import shutil

            shutil.copyfile(result, destination)
            return Path(destination)
        for n in range(1, 100000):
            dest = root / f"Show {n:03}.mp4"
            try:
                os.link(result, dest)
            except FileExistsError:
                continue
            return dest
