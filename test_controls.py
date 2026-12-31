import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import sys, io, json, unittest, tempfile
from unittest.mock import patch, Mock
from PIL import Image
from PySide6.QtCore import Qt, QTimer, QEventLoop, QPointF
from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog
from PySide6.QtTest import QTest
from studio import Studio
from preferences import Preferences, EditDisplay
from profiles import settings, selected, on_display
from library import Library, reference, DEVICE
from publication import stored_cues
from display import Display
import network

ORIGINAL = dict(
    name="MS52",
    wifi="00000000-0000-4000-8000-000000000001",
    ssid="Example",
    serial=DEVICE[5:],
)
OTHER = dict(
    name="Lobby",
    wifi="11111111-2222-3333-4444-555555555555",
    serial="0123456789AB",
    ssid="Test fan",
)


def wait(ms=30):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        from library import write_json

        write_json(
            self.folder / "settings.json",
            dict(
                settings(self.folder / "settings.json"),
                displays=[ORIGINAL],
                default=ORIGINAL["wifi"],
                active=ORIGINAL["wifi"],
            ),
        )
        with patch.object(sys, "argv", ["studio", "--offline"]):
            self.w = Studio(self.folder / "Shows")
        self.w.show()
        wait()

    def tearDown(self):
        self.w.guard = None
        self.w.close()
        wait(120)
        self.w.tmp.cleanup()
        self.w.deleteLater()
        wait()
        self.tmp.cleanup()

    def test_live_clock_and_show_actions(self):
        w = self.w
        items = [("First", b"12345678", 10), ("Second", b"87654321", 10)]
        with patch("studio.time") as clock:
            clock.monotonic.return_value = 50
            w.found((items, (0, 1)))
            self.assertFalse(w.fanstrip.tracking)
            clock.monotonic.return_value = 50.4
            w.observe((0, 2), 50.4)
            self.assertEqual(w.fanstrip.position, 10)
            for i in range(1, 6):
                clock.monotonic.return_value = 50.4 + i
                w.observe((0, 2), 50.4 + i)
            w.found((items, (0, 2)))
            self.assertAlmostEqual(w.fanstrip.position, 15)
            self.assertEqual(w.fanstrip.total, 20)
        wait()
        self.assertEqual(w.copy_up.parentWidget(), w.load_playlist.parentWidget())
        self.assertEqual(w.copy_up.y(), w.load_playlist.y())
        self.assertTrue(0 < w.copy_up.x() - w.load_playlist.geometry().right() < 20)
        self.assertGreater(w.copy_up.width(), w.load_playlist.width())
        self.assertGreater(
            w.copy_up.iconSize().width(), w.load_playlist.iconSize().width()
        )
        self.assertIn("Copy to Preview", w.load_playlist.toolTip())
        self.assertIn("replace", w.copy_up.toolTip())

    def test_filter_controls(self):
        from motion_dialog import MotionDialog
        from layer_filters import DISSOLVE, PIXELATE, BLUR
        from clip_transform import valid_timing

        path = self.folder / "pic.png"
        Image.new("RGBA", (80, 80), "red").save(path)
        dlg = MotionDialog(self.w, str(path), [4, 0, 0, 0])
        dlg.add_effect(DISSOLVE)
        dlg.pixel_size.setValue(24)
        dlg.phase.setCurrentIndex(1)
        dlg.pattern.setCurrentText("Lightning")
        dlg.add_effect(PIXELATE)
        dlg.pixel_size.setValue(13)
        dlg.pixel_mode.setCurrentIndex(3)
        dlg.span.setValue(1.5)
        dlg.end_size.setValue(42)
        dlg.add_effect(BLUR)
        dlg.amount.setValue(7)
        dlg.add_effect(1)
        timing = dlg.result_timing()
        self.assertTrue(valid_timing(timing))
        dlg.shutdown()
        restored = MotionDialog(self.w, str(path), timing)
        self.assertEqual(restored.pattern.currentText(), "Lightning")
        self.assertEqual(restored.phase.currentIndex(), 1)
        self.assertEqual(restored.pixel_size.value(), 24)
        restored.stack_list.setCurrentRow(1)
        self.assertEqual(restored.pixel_size.value(), 13)
        self.assertEqual(restored.end_size.value(), 42)
        self.assertEqual(restored.span.value(), 1.5)
        self.assertEqual(restored.result_timing(), timing)
        restored.move_effect(-1)
        restored.stack_list.setCurrentRow(1)
        self.assertFalse(restored.grid_link.isHidden())
        self.assertIn("13 → 42", restored.grid_link.text())
        self.assertTrue(restored.pixel_size.isHidden())
        restored.move_effect(-1)
        self.assertTrue(restored.grid_link.isHidden())
        self.assertEqual(restored.pixel_size.value(), 24)
        self.assertEqual(restored.result_timing(), timing)
        restored.shutdown()

    def test_stack_tree_and_rename(self):
        from motion_dialog import MotionDialog
        from motion import ROTATE
        from clip_transform import valid_timing
        from PySide6.QtWidgets import QLineEdit
        from layers import rows

        w = self.w
        path = self.folder / "image.png"
        Image.new("RGB", (120, 50), "red").save(path)
        w.insert([str(path)])
        wait(150)
        dlg = MotionDialog(w, str(path), [4, 0, 0, 0])
        dlg.add_effect(1)
        dlg.fields[1].setValue(40)
        dlg.add_effect(ROTATE)
        dlg.rpm.setValue(30)
        dlg.add_effect(5)
        dlg.move_effect(-1)
        dlg.remove_effect()
        timing = json.loads(json.dumps(dlg.result_timing()))
        self.assertTrue(valid_timing(timing))
        self.assertEqual(timing[13], 40)
        self.assertEqual(timing[-1], 30)
        dlg.shutdown()
        w.layers.write([[str(path), timing[4:], None]], 0)
        w.tabs.setCurrentWidget(w.layers)
        wait(180)
        tree = w.layers.list
        root = tree.topLevelItem(0)
        self.assertEqual(root.childCount(), 2)
        self.assertEqual(root.text(0), "Image 1")
        self.assertTrue(root.toolTip(0).endswith("image.png"))
        pos = tree.visualItemRect(root).center()
        QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=pos)
        QTest.mouseDClick(tree.viewport(), Qt.LeftButton, pos=pos)
        wait()
        field = tree.findChild(QLineEdit)
        self.assertTrue(field and field.isVisible())
        self.assertEqual(field.text(), "image.png")
        field.setText("Logo")
        QTest.keyClick(field, Qt.Key_Return)
        wait()
        self.assertEqual(w.layers.name(0), "Logo")
        tree.setCurrentItem(root.child(1))

        def apply():
            editor = QApplication.activeModalWidget()
            if editor:
                editor.layer_name.setText("Badge")
                editor.rpm.setValue(26)
                editor.accept()

        QTimer.singleShot(60, apply)
        w.layers.activate()
        self.assertEqual(w.layers.name(0), "Badge")
        self.assertEqual(rows(w.items.currentItem())[0][1][-1], 26)
        w.layers.select(0, 1)
        w.layers.up.click()
        self.assertEqual(w.layers.animation, 0)
        w.layers.minus.click()
        self.assertEqual(tree.topLevelItem(0).childCount(), 1)
        self.assertEqual(rows(w.items.currentItem())[0][1][7], 1)
        w.layers.append([str(path)])
        w.layers.reorder(-1)
        self.assertEqual(w.layers.name(1), "Badge")
        wait(180)

    def test_spiral_settings(self):
        from motion_dialog import MotionDialog
        from motion import SPIRAL_BOTH, ROTATE
        from clip_transform import valid_timing

        path = self.folder / "image.png"
        Image.new("RGB", (80, 80), "red").save(path)
        dialog = MotionDialog(self.w, str(path), [5, 0, 0, 0])
        dialog.effects.setCurrentIndex(SPIRAL_BOTH)
        self.assertEqual(dialog.values()[-1], 0)
        dialog.spin.setChecked(True)
        dialog.rpm.setValue(24)
        dialog.spin_direction.setCurrentIndex(1)
        dialog.path_direction.setCurrentIndex(1)
        timing = json.loads(json.dumps(dialog.result_timing()))
        self.assertTrue(valid_timing(timing))
        self.assertEqual(timing[-1], -24)
        self.assertLess(timing[-3], 0)
        restored = MotionDialog(self.w, str(path), timing)
        self.assertEqual(restored.values(), dialog.values())
        restored.effects.setCurrentIndex(1)
        restored.effects.setCurrentIndex(ROTATE)
        self.assertTrue(valid_timing(restored.result_timing()))
        dialog.shutdown()
        restored.shutdown()

    def test_layers_background_history(self):
        from layers import rows
        from scrub import render_frame
        from timeline import plan

        w = self.w
        files = []
        for c in ("red", "blue", "green"):
            path = self.folder / (c + ".png")
            Image.new("RGB", (120, 100), c).save(path)
            files.append(str(path))
        w.insert(files[:2])
        wait(100)
        w.layers.append([files[2]])
        wait(250)
        self.assertEqual(w.layers.index, 1)
        self.assertEqual(len(w.view.images), 2)
        w.view.apply_angle(17.25)
        wait()
        self.assertEqual(rows(w.items.currentItem())[1][1][6], 17.25)
        self.assertEqual(rows(w.items.currentItem())[0][1], [])
        w.layers.all.click()
        self.assertFalse(w.view.controls)
        self.assertEqual(len(w.view.polygons), 2)
        w.layers.select(1)
        w.set_padding("#fedcba")
        wait(100)
        w.items.setCurrentRow(1)
        w.timing[0].setValue(9)
        wait(100)
        w.items.setCurrentRow(0)
        wait(100)
        items = w.sequence()
        self.assertEqual(
            render_frame(items, plan(items)[0], 0.3, True, "black")
            .pixelColor(100, 150)
            .name(),
            "#fedcba",
        )
        self.assertEqual(
            render_frame(items, plan(items)[0], 15.5, True, "black")
            .pixelColor(100, 150)
            .name(),
            "#000000",
        )
        w.keys.history(False, True)
        wait(220)
        self.assertNotIn("backgrounds", w.project_data())
        self.assertEqual(w.sequence()[1][1], 9)
        w.keys.history(True, True)
        wait(200)
        self.assertEqual(w.project_data()["backgrounds"], ["#fedcba", None])
        w.keys.history(False)
        wait(250)
        self.assertNotIn("backgrounds", w.project_data())
        w.keys.history(True)
        wait(250)
        self.assertEqual(w.project_data()["backgrounds"], ["#fedcba", None])
        w.layers.select(1)
        w.layers.reorder(-1)
        wait(250)
        self.assertEqual(w.sequence()[0][0], files[2])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            w.layers.remove()
        wait(200)
        self.assertEqual(w.sequence()[0][0], files[0])
        self.assertNotIn("layers", w.project_data())
        w.keys.resize_history(2)
        for i in range(5):
            w.timing[0].setValue(i + 2)
            wait()
        self.assertEqual(len(w.keys.back), 2)
        self.assertEqual(w.history_panel.sections[0][1].count(), 3)

    def test_pick_background_and_tolerance(self):
        from cutout import CutoutPreview, Cutouts
        from PySide6.QtCore import QPoint

        image = Image.new("RGBA", (800, 200), (8, 20, 30, 255))
        image.paste((10, 30, 45, 160), (400, 0, 800, 200))
        d = CutoutPreview(self.w, Cutouts(image, image, (200, 90, 30), False))
        d.show()
        wait()
        self.assertFalse(d.slider.isEnabled())
        QTest.mouseClick(d.source, Qt.LeftButton, pos=QPoint(60, 10))
        self.assertEqual(d.key, (200, 90, 30))
        QTest.mouseClick(d.source, Qt.LeftButton, pos=QPoint(60, 160))
        self.assertEqual(d.key, (8, 20, 30))
        self.assertTrue(d.slider.isEnabled())
        d.slider.setValue(0)
        before = d.view.pixmap().toImage()
        result = d.result_image()
        self.assertEqual(result.size, image.size)
        self.assertEqual(result.getpixel((20, 100))[3], 0)
        self.assertEqual(result.getpixel((720, 100))[3], 160)
        d.slider.setValue(15)
        self.assertNotEqual(before, d.view.pixmap().toImage())
        self.assertEqual(d.result_image().getpixel((720, 100))[3], 0)
        QTest.mouseClick(d.view, Qt.LeftButton, pos=QPoint(300, 160))
        self.assertEqual(d.key, (10, 30, 45))
        self.assertEqual(d.hex.text(), "#0A1E2D")
        d.slider.setValue(0)
        self.assertEqual(d.result_image().getpixel((20, 100))[3], 255)
        self.assertEqual(image.getpixel((720, 100))[3], 160)
        d.reject()

    def test_show_defaults_and_cutout(self):
        from preferences import ShowSettings
        from layers import rows
        from cutout import CutoutPreview, Cutouts

        w = self.w
        path = self.folder / "subject.png"
        im = Image.new("RGB", (80, 80), "white")
        im.paste("blue", (20, 20, 60, 60))
        im.save(path)
        w.insert([str(path)])
        wait(100)
        w.set_padding("#aa0000")
        wait(100)

        def settings(dialog):
            dialog.background.setText("#00ff00")
            dialog.timing[0].setValue(7)
            return True

        with patch.object(ShowSettings, "exec", settings):
            w.show_settings()
        wait(200)
        self.assertEqual(w.color(), "#aa0000")
        w.insert([str(path)])
        wait(200)
        self.assertEqual(w.sequence()[1][1], 7)
        self.assertEqual(w.color(), "#00ff00")
        self.assertTrue(w.background_button.isEnabled())
        with (
            patch(
                "layers.cutouts",
                return_value=Cutouts(
                    im.convert("RGBA"), im.convert("RGBA"), (255, 255, 255), False
                ),
            ),
            patch.object(CutoutPreview, "exec", return_value=True),
        ):
            w.background_button.click()
            wait(250)
        self.assertNotEqual(rows(w.items.currentItem())[0][0], str(path))
        self.assertEqual(w.sequence()[0][0], str(path))
        self.assertTrue(path.is_file())

    def test_tabs(self):
        w = self.w
        tabs, other = w.docks.groups
        self.assertEqual(tabs.count(), 6)

        def drag(group, name, target):
            bar = group.tabBar()
            start = bar.tabRect(group.indexOf(w.docks.pages[name])).center()
            end = bar.mapFrom(w, w.docks.targets()[target].center())
            QTest.mousePress(bar, Qt.LeftButton, pos=start)
            QTest.mouseMove(bar, end)
            self.assertTrue(w.docks.dragging)
            QTest.mouseRelease(bar, Qt.LeftButton, pos=end)
            wait()

        drag(tabs, "Layers", 1)
        self.assertIs(other.currentWidget(), w.layers)
        saved = json.loads(w.docks.path.read_text())
        drag(other, "Layers", 0)
        self.assertFalse(w.docks.panels[1].isVisible())
        w.docks.restore(saved)
        self.assertIs(other.currentWidget(), w.layers)
        w.docks.dock("Live", 1)
        self.assertIs(w.docks.actions.parent(), w.docks.panels[0])
        self.assertIs(w.copy_up.parent(), w.load_playlist.parent())
        self.assertEqual(w.docks.actions.layout().count(), 7)
        while tabs.count():
            w.docks.dock(tabs.tabText(0), 1)
        self.assertIs(w.docks.actions.parent(), w.docks.panels[1])

    def test_portable_clip_and_show(self):
        from libraries import save_clip
        from packages import unpack
        from motion import ROTATE
        from layers import rows
        from PySide6.QtCore import QMimeData, QUrl
        from PySide6.QtGui import QDropEvent
        from zipfile import ZipFile

        w = self.w
        paths = []
        for color in ("red", "blue"):
            path = self.folder / (color + ".png")
            Image.new("RGB", (80, 80), color).save(path)
            paths.append(str(path))
        w.insert([paths[0]])
        wait(80)
        stack = rows(w.items.currentItem())
        stack.append(
            [
                paths[1],
                [0, 0.6, 0, 0, 0, 0, 15, ROTATE, 0, 0, 0, -20, 1, 0.4, 35, 60, 180],
                None,
            ]
        )
        w.layers.write(stack, 1)
        wait(250)
        w.layers.rename(1, "Foreground")
        w.set_padding("#ff9900")
        wait(80)
        project = w.project_data()
        clip = save_clip(w.library, project, 0, "Badge")
        show = w.shows / "Full.spinshow"
        w.save_project(str(show))
        for p in (clip, show):
            with ZipFile(p) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(
                    len([k for k in z.namelist() if k.startswith("media/")]), 2
                )
        w.defaults()
        for path in paths:
            Path(path).unlink()
        w.clip_library.refresh()
        listing = w.clip_library.list
        mime = listing.mimeData([listing.item(0)])
        self.assertEqual(mime.urls()[0].toLocalFile(), str(clip))

        def drop(panel, data):
            event = QDropEvent(
                QPointF(1, 2), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier
            )
            panel.dropEvent(event)
            self.assertTrue(event.isAccepted())
            wait(250)

        drop(w.strip, mime)
        self.assertEqual(w.items.count(), 1)
        self.assertEqual(rows(w.items.currentItem())[1][1], stack[1][1])
        self.assertEqual(w.layers.name(1), "Foreground")
        self.assertEqual(w.color(), "#ff9900")
        w.clip_library.open_selected()
        wait(200)
        self.assertEqual(w.items.count(), 2)
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(show))])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            drop(w, data)
        self.assertEqual(w.items.count(), 1)
        self.assertEqual(len(w.view.images), 2)
        self.assertEqual(w.keys.saved_path, str(show))
        self.assertTrue(Path(unpack(show, w.library)["layers"][0][0][0]).is_file())
        w.show_library.refresh()
        self.assertGreater(w.show_library.list.count(), 0)

    def test_move_guides(self):
        w = self.w
        files = []
        for color in ("red", "blue"):
            path = self.folder / (color + ".png")
            Image.new("RGB", (160, 80), color).save(path)
            files.append(str(path))
        w.insert(files)
        w.items.item(1).setData(
            Qt.UserRole + 1, [15, 0, 0, 0, 0, 0.6, 100, 70, 0, 0, 0]
        )
        w.sync()
        wait(100)
        view = w.view
        origin = next(pt for pt, kind in view.controls if kind == "Move").toPoint()

        def move(x, y):
            point = origin + QPointF(x * view.factor, y * view.factor).toPoint()
            QTest.mouseMove(view, point)
            return point

        with patch("handles.monotonic", return_value=1.0) as clock:
            QTest.mousePress(view, Qt.LeftButton, pos=origin)
            move(65, 155)
            move(28, 150)
            self.assertEqual(view.values[1], 0)
            self.assertGreater(view.values[2], 145)
            clock.return_value = 1.3
            move(-55, 14)
            self.assertEqual(view.values[1:3], (0, 0))
            clock.return_value = 1.5
            move(-60, 42)
            self.assertLess(view.values[1], -55)
            self.assertEqual(view.values[2], 0)
            clock.return_value = 1.8
            move(-70, 52)
            self.assertGreater(view.values[2], 50)
            point = move(103, 119)
            self.assertEqual(view.values[1:3], (100, 115))
            self.assertEqual(view.axes[0].active.label, "Center")
            self.assertEqual(view.axes[1].active.label, "Top")
            QTest.mouseRelease(view, Qt.LeftButton, pos=point)
            self.assertFalse(view.axes)
            self.assertEqual(w.sequence()[0][7:9], (100, 115))
            self.assertEqual(w.sequence()[1][7:9], (100, 70))

    def test_gif_guides(self):
        w = self.w
        file = self.folder / "wide.gif"
        Image.new("RGB", (80, 40), "green").save(file)
        w.insert([str(file)])
        previews = w.strip.previews
        for _ in range(30):
            wait()
            if previews.frames:
                break
        self.assertEqual(previews.source_size(previews.keys[0]), (80, 40))

    def test_rotation_zones(self):
        from PySide6.QtCore import QLineF, QRectF

        w = self.w
        image = self.folder / "rotation.png"
        Image.new("RGB", (160, 80), "blue").save(image)
        w.insert([str(image)])
        wait()
        view = w.view
        radius = view.display_radius
        rim = 10 * view.screen().physicalDotsPerInch() / 25.4
        with patch.object(view, "screen") as monitor:
            for dpi in (76.2, 152.4):
                monitor.return_value.physicalDotsPerInch.return_value = dpi
                for r in (150, 300):
                    view.display_radius = r
                    self.assertEqual(
                        view.rotation_step(r - 45), 45 if dpi < 100 else 15
                    )
        view.display_radius = radius
        for distance, expected in [
            (radius + 0.01, 5),
            (radius, 15),
            (radius - rim, 15),
            (radius - rim - 0.01, 45),
        ]:
            self.assertEqual(view.rotation_step(distance), expected)
        start = next(p.toPoint() for p, kind in view.controls if kind == "Rotate")
        center = QRectF(view.rect()).center()
        direction = QLineF(center, QPointF(start)).angle()
        QTest.mousePress(view, Qt.LeftButton, pos=start)
        for distance, step, angle in [
            (radius + 4, 5, 35),
            (radius - rim / 2, 15, 30),
            (radius * 0.75, 45, 45),
            (radius + 4, 5, 35),
        ]:
            end = (center + QLineF.fromPolar(distance, direction - 34).p2()).toPoint()
            QTest.mouseMove(view, end)
            self.assertEqual(view.tick_step, step)
            self.assertEqual(view.values[-1], angle)
            self.assertIn(f"Snap {step}°", w.status.text())
        ticks = view.pixmap().toImage()
        QTest.mouseRelease(view, Qt.LeftButton, pos=end)
        self.assertNotEqual(view.pixmap().toImage(), ticks)
        self.assertEqual(w.sequence()[0][11], 35)

    def test_rotation_marker_after_release(self):
        from PySide6.QtCore import QRectF, QLineF

        w = self.w
        image = self.folder / "marker.png"
        Image.new("RGB", (160, 80), "blue").save(image)
        w.insert([str(image)])
        wait(80)
        view = w.view
        for angle in (0, 35, -90, 180):
            view.values = (*view.values[:5], angle)
            view.draw()
            self.assertIsNone(view.drag)
            pic = view.pixmap().toImage()
            center = QRectF(pic.rect()).center()
            pos = (
                center + QLineF.fromPolar(view.display_radius + 2, 90 - angle).p2()
            ).toPoint()
            self.assertEqual(pic.pixelColor(pos).name(), "#ffc477")
            self.assertEqual(w.last.pixelColor(336, 336).name(), "#0000ff")
        view.clear_handles()
        w.paint_preview()
        self.assertNotEqual(view.pixmap().toImage().pixelColor(pos).name(), "#ffc477")

    def test_exact_rotation(self):
        from handles import angle_text

        w = self.w
        image = self.folder / "precise.png"
        Image.new("RGB", (160, 80), "blue").save(image)
        w.insert([str(image)])
        wait(80)
        view = w.view
        entry = view.angle_entry

        def enter(text, key=Qt.Key_Return):
            QTest.mouseClick(
                view, Qt.LeftButton, pos=view.angle_rect.center().toPoint()
            )
            self.assertTrue(entry.isVisible())
            self.assertTrue(entry.hasSelectedText())
            QTest.keyClicks(entry, text)
            QTest.keyClick(entry, key)
            wait(40)
            self.assertFalse(entry.isVisible())

        enter("-17.2345")
        self.assertEqual(w.sequence()[0][11], -17.2345)
        self.assertEqual(angle_text(view.values[5]), "-17.2345°")
        enter("30", Qt.Key_Escape)
        self.assertEqual(w.sequence()[0][11], -17.2345)
        enter("+23.75")
        self.assertEqual(w.sequence()[0][11], 23.75)
        enter("270.25")
        self.assertEqual(w.sequence()[0][11], -89.75)
        enter("0")
        self.assertEqual(view.values[5], 0)
        self.assertEqual(angle_text(view.values[5]), "0°")

    def test_handle_zoom(self):
        from PySide6.QtCore import QRectF
        import math

        w = self.w
        image = self.folder / "square.png"
        Image.new("RGB", (120, 120), "green").save(image)
        w.insert([str(image)])
        wait(80)
        view = w.view
        normal = min(view.width(), view.height()) - 12
        self.assertEqual(view.preview_side(), normal)
        center = QRectF(view.rect()).center()
        start = view.points[2].toPoint()
        QTest.mousePress(view, Qt.LeftButton, pos=start)

        def pull(scale):
            end = (center + (QPointF(start) - center) * scale).toPoint()
            QTest.mouseMove(view, end)
            for point, kind in view.controls:
                self.assertTrue(
                    QRectF(view.rect()).adjusted(9, 9, -9, -9).contains(point), kind
                )
            self.assertAlmostEqual(view.values[0], scale, delta=0.01)
            return end

        pull(1.75)
        self.assertLess(view.preview_side(), normal)
        self.assertGreater(view.preview_side(), normal * 0.6)
        self.assertAlmostEqual(
            view.points[2].x(),
            center.x() + view.box.width() / 2 * view.factor,
            delta=0.1,
        )
        pull(2.48)
        self.assertEqual(view.preview_side(), math.ceil(normal * 0.6))
        pull(1.0)
        self.assertEqual(view.preview_side(), normal)
        end = pull(1.86)
        zoom = view.preview_side()
        QTest.mouseRelease(view, Qt.LeftButton, pos=end)
        wait(100)
        self.assertAlmostEqual(w.sequence()[0][6], 1.86, delta=0.01)
        self.assertEqual(view.preview_side(), zoom)
        self.assertEqual(w.last.width(), 672)
        view.clear_handles()
        self.assertEqual(view.preview_side(), normal)

    def test_scale_snap(self):
        w = self.w
        image = self.folder / "wide.png"
        Image.new("RGB", (160, 80), "blue").save(image)
        w.insert([str(image)])
        wait()
        view = w.view

        def start():
            point = view.points[2].toPoint()
            center = view.rect().center()
            QTest.mousePress(view, Qt.LeftButton, pos=point)
            return lambda ratio: QTest.mouseMove(
                view, center + (point - center) * ratio
            )

        with patch("handles.monotonic", return_value=1.0) as clock:
            move = start()
            move(1.3)
            self.assertAlmostEqual(view.box.width(), 585, delta=4)
            move(1.36)
            self.assertAlmostEqual(view.box.width(), 638, delta=0.1)
            clock.return_value = 1.499
            move(1.55)
            self.assertAlmostEqual(view.box.width(), 638, delta=0.1)
            clock.return_value = 1.5
            move(1.58)
            self.assertGreater(view.box.width(), 690)
            move(1.45)
            self.assertGreater(view.box.width(), 645)
            QTest.mouseRelease(view, Qt.LeftButton, pos=view.points[2].toPoint())
            move = start()
            move(0.97)
            clock.return_value = 3
            QTest.mouseRelease(view, Qt.LeftButton, pos=view.points[2].toPoint())
            self.assertAlmostEqual(w.sequence()[0][6], 638 / 450, places=4)
            w.mode.setCurrentIndex(1)
            wait()
            move = start()
            move(0.72)
            self.assertAlmostEqual(view.box.width(), 638, delta=0.1)
            QTest.mouseRelease(view, Qt.LeftButton, pos=view.points[2].toPoint())
            self.assertEqual(view.values[0], 1)

    def test_publish_progress(self):
        import struct

        w = self.w
        image = self.folder / "progress.png"
        Image.new("RGB", (120, 120), "green").save(image)
        w.insert([str(image)])
        w.title.setText("Progress")
        w.timing[1].setValue(0.25)
        w.timing[0].setValue(1)
        wait(100)
        w.guard = Mock()
        w.guard.poll.return_value = None
        w.connected = True
        params = bytearray(76)
        struct.pack_into("<I", params, 4, 100)
        struct.pack_into("<HHH", params, 70, 638, 672, 672)
        seen = []
        w.publish_bar.valueChanged.connect(seen.append)

        def approve():
            dialog = self.app.activeModalWidget()
            if not dialog:
                QTimer.singleShot(20, approve)
                return
            for b in dialog.buttons():
                if dialog.buttonRole(b) == QMessageBox.AcceptRole:
                    b.click()
                    return

        with (
            patch("studio.playlist", return_value=([], None)),
            patch("transfer.Display") as device,
            patch("transfer.socket.create_connection") as sock,
            patch("transfer.secrets.token_hex", return_value="12345678"),
            patch("publication.select_item", return_value=(1, 1)),
            patch.object(w, "start_monitor"),
        ):
            fan = device.return_value.__enter__.return_value
            fan.params = params
            fan.playlist.side_effect = [[], [("Progress", b"12345678", 1)]]
            fan.receive.side_effect = [b"\x00", b"\xff"]
            QTimer.singleShot(20, approve)
            w.publish()
            wait(120)
            self.assertTrue(w.publish_bar.isVisible())
            for _ in range(150):
                wait(40)
                if not w.online_job:
                    break
            self.assertFalse(w.online_job)
            self.assertTrue(sock.return_value.__enter__.return_value.sendall.called)
            self.assertEqual(seen, sorted(set(seen)))
            for mark in [0, 30, 55, 58, 94, 95, 96, 97, 99, 100]:
                self.assertIn(mark, seen)
            self.assertTrue(any(0 < x < 30 for x in seen))
            self.assertTrue(any(30 < x < 55 for x in seen))
            self.assertTrue(any(58 < x < 94 for x in seen))
            self.assertTrue(w.publish_timeout.isActive())
            with patch("studio.publish_show", side_effect=ValueError("Test failure")):
                QTimer.singleShot(20, approve)
                w.publish()
                wait(100)
                self.assertTrue(w.publish_bar.isHidden())
                self.assertEqual(w.device.text(), "Test failure")
                self.assertTrue(w.copy_up.isEnabled())

    def test_preview_trash(self):
        w = self.w
        image = self.folder / "red.png"
        Image.new("RGB", (50, 50), "red").save(image)
        w.insert([str(image)])
        wait(100)
        button = w.clear_preview

        def confirm():
            box = self.app.activeModalWidget()
            box.checkBox().setChecked(True)
            next(
                b
                for b in box.buttons()
                if box.buttonRole(b) == QMessageBox.DestructiveRole
            ).click()

        QTimer.singleShot(30, confirm)
        button.click()
        self.assertTrue(settings(w.config_path)["arm_preview"])
        self.assertFalse(w.config.get("arm_live"))
        self.assertEqual(w.items.count(), 0)
        w.keys.history(False)
        wait(80)
        self.assertEqual(w.items.count(), 1)

        def click():
            QTest.mouseClick(
                w.windowHandle(),
                Qt.LeftButton,
                pos=button.mapTo(w, button.rect().center()),
            )
            wait()

        click()
        self.assertIs(w.trash.armed, button)
        QTest.mouseClick(w.title, Qt.LeftButton)
        self.assertIsNone(w.trash.armed)
        click()
        QTest.keyClick(w.title, Qt.Key_Escape)
        self.assertIsNone(w.trash.armed)
        click()
        self.assertEqual(w.items.count(), 1)
        click()
        self.assertEqual(w.items.count(), 0)
        self.assertTrue(image.exists())

    def test_live_trash(self):
        w = self.w
        entries = [("A", b"12345678", 10), ("B", b"abcdefgh", 15)]
        result = entries, (1, 2)
        w.guard = Mock()
        w.guard.poll.return_value = None
        w.found(result)
        w.config["arm_live"] = True
        with (
            patch("studio.playlist", return_value=result) as inspect,
            patch("studio.clear_show", return_value=([], None)) as clear,
            patch.object(w, "start_monitor"),
            patch.object(w, "ask_live_backup", return_value="save") as ask,
        ):
            w.clear_live.click()
            inspect.assert_not_called()
            self.assertIs(w.trash.armed, w.clear_live)
            w.clear_live.click()
            wait(200)
            ask.assert_called_once()
            clear.assert_called_once()
            self.assertEqual(w.entries, [])
            self.assertFalse(w.clear_live.isEnabled())
            self.assertEqual(len(w.library.matches(entries)), 1)
            w.found(result)
            w.clear_live.click()
            inspect.return_value = entries[:1], (1, 1)
            w.clear_live.click()
            wait(150)
            clear.assert_called_once()
            self.assertEqual(w.entries, entries[:1])

    def test_publish_backup_cancel(self):
        w = self.w
        image = self.folder / "red.png"
        Image.new("RGB", (50, 50), "red").save(image)
        w.insert([str(image)])
        wait(100)
        original = w.project_data()
        entries = [("A", b"12345678", 10), ("B", b"abcdefgh", 15)]
        with (
            patch.object(w, "online") as publish,
            patch.object(w, "ask_live_backup", side_effect=["cancel", "save"]) as ask,
            patch.object(w, "confirm_removal", return_value=False) as confirm,
        ):
            w.review_publish((entries, (1, 1)))
            confirm.assert_called_once()
            w.review_publish((entries, (0, 2)))
            w.review_publish((entries, (0, 1)))
            ask.assert_not_called()
            self.assertEqual(confirm.call_count, 3)
            self.assertEqual(w.project_data(), original)
            publish.assert_not_called()
            self.assertEqual(len(w.library.matches(entries)), 0)

    def test_keys(self):
        w = self.w
        image = self.folder / "red.png"
        Image.new("RGB", (64, 64), "red").save(image)
        w.insert([str(image)])
        w.items.setFocus()
        wait()

        def key(k, m=Qt.NoModifier):
            QTest.keyClick(self.app.focusWidget(), k, m)
            wait()

        key(Qt.Key_D, Qt.ControlModifier)
        self.assertEqual(w.items.count(), 2)
        key(Qt.Key_Z, Qt.ControlModifier)
        self.assertEqual(w.items.count(), 1)
        key(Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
        self.assertEqual(w.items.count(), 2)
        key(Qt.Key_Home)
        key(Qt.Key_Right)
        self.assertEqual(w.strip.position, 1)
        key(Qt.Key_Space)
        wait(480)
        self.assertIsNotNone(w.stream)
        key(Qt.Key_Space)
        self.assertTrue(w.paused)
        key(Qt.Key_Escape)
        self.assertEqual(w.strip.position, 0)
        with (
            patch.object(w, "remove") as delete,
            patch.object(w, "edit_current") as edit,
        ):
            key(Qt.Key_Return)
            key(Qt.Key_Delete)
            edit.assert_called_once()
            delete.assert_called_once()
            w.title.setFocus()
            QTest.keyClicks(w.title, "A B")
            key(Qt.Key_Delete)
            delete.assert_called_once()
            self.assertEqual(w.title.text(), "A B")
            self.assertIsNone(w.stream)
            key(Qt.Key_Return)
            self.assertEqual(self.app.focusWidget(), w.strip)
        out = self.folder / "test.spinshow"
        with patch.object(
            QFileDialog, "getSaveFileName", return_value=(str(out), "")
        ) as dialog:
            key(Qt.Key_S, Qt.ControlModifier)
            key(Qt.Key_S, Qt.ControlModifier)
            dialog.assert_called_once()
        self.assertTrue(out.exists())

    def test_default_startup(self):
        w = self.w
        w.save_config(dict(w.config, displays=[ORIGINAL, OTHER], default=OTHER["wifi"]))
        with (
            patch.object(sys, "argv", ["studio"]),
            patch("studio.CACHE", self.folder),
            patch.object(Studio, "connect_fan", autospec=True) as connect,
        ):
            other = Studio(self.folder / "Shows")
            connect.assert_called_once_with(other)
            self.assertEqual(other.profile, OTHER)
            self.assertEqual(other.selector.currentText(), "Lobby")
            other.close()
            other.tmp.cleanup()
            other.deleteLater()
            wait()

    def test_palette(self):
        from graphics import Lettering
        from PySide6.QtWidgets import QLabel

        w = self.w
        palette = w.swatches
        self.assertIs(palette.swap.parentWidget(), palette)
        self.assertFalse(palette.swap.geometry().intersects(palette.fg.geometry()))
        self.assertFalse(palette.swap.geometry().intersects(palette.bg.geometry()))
        sample = QLabel(w)
        sample.setGeometry(60, 60, 48, 48)
        sample.setStyleSheet("background:#d8164a")
        sample.show()
        wait()
        palette.eye.click()
        QTest.mouseClick(sample, Qt.LeftButton)
        self.assertEqual(palette.fg.color, "#d8164a")
        dialog = Lettering(w)
        self.assertEqual(dialog.color.name(), "#d8164a")
        dialog.timer.stop()
        dialog.reject()
        palette.eye.click()
        QTest.keyClick(w, Qt.Key_Escape)
        self.assertFalse(palette.dropper.active)
        self.assertEqual(palette.bg.color, "clear")
        palette.swap.click()
        self.assertEqual((palette.fg.color, w.padding), ("clear", "#d8164a"))
        palette.swap.click()
        path = self.folder / "image.png"
        Image.new("RGB", (80, 80), "red").save(path)
        w.insert([str(path)])
        wait(150)
        palette.eye.click()
        QTest.mouseClick(sample, Qt.RightButton)
        self.assertEqual(w.color(), "#d8164a")
        self.assertEqual(w.padding, "clear")
        wait(100)

    def test_startup_notice(self):
        import updates
        from test_updates import metadata

        w = self.w
        notice = w.update_notice
        with patch("updates.fetch") as fetch:
            notice.start(False)
            with patch.object(sys, "argv", ["studio", "--offline"]):
                notice.start(True)
            self.assertFalse(notice.timer.isActive())
            fetch.assert_not_called()
            fetch.return_value = io.BytesIO(json.dumps(metadata()).encode())
            notice.start(True)
            wait(400)
            fetch.assert_called_once_with(updates.LATEST)
        self.assertTrue(notice.isVisible())
        self.assertIn("v0.10.0", notice.text())
        with patch("studio.Preferences") as dialog:
            d = dialog.return_value
            d.exec.return_value = False
            notice.linkActivated.emit("updates")
            d.tabs.setCurrentWidget.assert_called_once_with(d.updates)
            d.updates.show_release.assert_called_once_with(notice.release)
        notice.clear_notice()
        with patch("updates.fetch", side_effect=OSError("offline")):
            notice.start(True)
            wait(400)
        self.assertTrue(notice.isHidden())
        self.assertFalse(notice.timer.isActive())

    def test_top_settings(self):
        with patch("studio.Preferences") as dialog:
            dialog.return_value.exec.return_value = False
            self.w.top_settings.click()
            dialog.assert_called_once()
            self.w.settings_button.click()
            self.assertEqual(dialog.call_count, 2)

    def test_preferences(self):
        w = self.w
        d = Preferences(w, w.config, False)
        with (
            patch("preferences.networks", return_value=[(OTHER["wifi"], "Test")]),
            patch("preferences.nm", return_value=OTHER["ssid"]),
        ):
            e = EditDisplay(d, None)
            e.wifi.setCurrentIndex(1)
            e.name.setText("Lobby")
            e.accept()
            self.assertEqual(e.result_data, dict(OTHER, serial=""))
        d.data["displays"].append(OTHER)
        d.reload()
        d.default.setCurrentIndex(1)
        self.assertFalse(d.updates.automatic.isChecked())
        d.updates.automatic.setChecked(True)
        d.timing[0].setValue(7)
        d.snap.setValue(0.25)
        d.mode.setCurrentIndex(1)
        d.accept()
        w.save_config(d.data)
        w.populate_selector()
        self.assertTrue(settings(w.config_path)["startup_updates"])
        self.assertEqual(selected(settings(w.config_path)), OTHER)
        self.assertEqual(w.profile, ORIGINAL)
        w.new_show()
        self.assertEqual(w.snap.value(), 0.25)
        self.assertEqual(w.mode.currentIndex(), 1)
        w.insert([reference(DEVICE, b"12345678", "A")])
        self.assertEqual(w.sequence()[0][1], 7)
        w.guard = Mock()
        w.guard.poll.return_value = None
        w.connected = True
        with patch.object(w, "wait_network") as switch:
            w.selector.activated.emit(1)
            switch.assert_called_once()
        self.assertEqual(w.profile, OTHER)
        self.assertFalse(w.connected)
        self.assertEqual(w.library.root, self.folder / "Displays" / "MS52-0123456789AB")
        w.guard.stdin.write.assert_called_once_with(
            json.dumps([OTHER["wifi"], OTHER["ssid"]]) + "\n"
        )
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            d.list.setCurrentRow(1)
            d.remove()
        self.assertEqual(d.data["default"], ORIGINAL["wifi"])
        self.assertTrue(w.library.root.exists())


class Sessions(unittest.TestCase):
    def test_cache_isolation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "Shows"
            a = Library(root)
            b = Library(root, "MS52-" + OTHER["serial"])
            key = b"12345678"
            for lib, name in [(a, "A"), (b, "B")]:
                lib.capture([(name, key, 3)])
            for lib in (a, b):
                source = lib.clips / "clip.mp4"
                source.touch()
                from library import write_json

                write_json(
                    lib.root / "sources" / (key.hex() + ".json"), {"file": source.name}
                )
            self.assertEqual(
                b.local_source(reference(a.device, key, "A")), str(a.clips / "clip.mp4")
            )
            self.assertNotEqual(a.clips, b.clips)
            self.assertEqual(a.cached()[0][0], "A")
            self.assertEqual(b.cached()[0][0], "B")
            with self.assertRaises(ValueError):
                stored_cues(
                    [(reference(a.device, key, "A"), 2, 0, 0, 0)], b.cached(), b.device
                )
            self.assertEqual(on_display(OTHER, Display).profile, OTHER)
            self.assertIsNone(Display().profile)

    def test_wrong_fan_rejected(self):
        import struct

        params = bytearray(76)
        params[8:14] = bytes.fromhex(OTHER["serial"])
        struct.pack_into("<HHH", params, 70, 638, 672, 672)
        with (
            patch("display.socket.create_connection") as sock,
            patch.object(Display, "receive", return_value=params),
        ):
            with self.assertRaisesRegex(ValueError, "ID mismatch"):
                on_display(ORIGINAL, Display)._open("10.10.10.2")
            sock.return_value.close.assert_called_once()
            self.assertEqual(
                on_display(OTHER, Display)._open("10.10.10.2").serial, OTHER["serial"]
            )

    def test_manual_wifi_choice_preserved(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(network, "STATE", Path(folder) / "state"),
            patch.object(network, "current", return_value="manual"),
            patch.object(network, "nm") as nm,
        ):
            network.STATE.write_text(json.dumps(dict(uuid="home", fan="second")))
            network.restore()
            nm.assert_not_called()

    def test_windows_manual(self):
        with patch("socket.socket") as sock:
            route = sock.return_value.__enter__.return_value
            route.getsockname.return_value = ("192.168.1.9", 50110)
            with self.assertRaisesRegex(RuntimeError, "Join"):
                network.windows_address()
            route.getsockname.return_value = ("10.10.10.2", 50110)
            self.assertEqual(network.windows_address(), "10.10.10.2")
        guard = network.ManualSession()
        self.assertIsNone(guard.poll())
        guard.stdin.close()
        self.assertEqual(guard.poll(), 0)

    def test_clean_install(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(selected(settings(Path(folder) / "settings.json")))
            with (
                patch.object(network, "STATE", Path(folder) / "state"),
                patch.dict(os.environ, {"SPINSHOW_WIFI_INTERFACE": ""}),
                patch.object(network, "nm", return_value="eth0:ethernet\nwlan7:wifi"),
            ):
                self.assertEqual(network.interface(), "wlan7")

    def test_network_session(self):
        for failed in [False, True]:
            active = "home"
            changes = []

            def nm(*args):
                nonlocal active
                if args[0] == "-t":
                    return (
                        "02:00:00:00:00:01:"
                        + ORIGINAL["ssid"]
                        + ("\nAA:BB:CC:DD:EE:FF:Test fan" if not failed else "")
                    )
                self.assertEqual(args[:3], ("connection", "up", "uuid"))
                active = args[3]
                changes.append(active)

            stream = io.StringIO(json.dumps([OTHER["wifi"], OTHER["ssid"]]) + "\n")
            steps = iter([False, False, True, False, False, True])
            with (
                tempfile.TemporaryDirectory() as folder,
                patch.object(network, "CACHE", Path(folder)),
                patch.object(network, "STATE", Path(folder) / "state"),
                patch.object(network, "current", lambda: active),
                patch.object(network, "interface", return_value="wlan0"),
                patch.dict(os.environ, {}),
                patch.object(
                    sys,
                    "argv",
                    ["network.py", "--profile", ORIGINAL["wifi"], ORIGINAL["ssid"]],
                ),
                patch.object(network, "nm", nm),
                patch.object(sys, "stdin", stream),
                patch.object(network.signal, "signal"),
                patch.object(
                    network.select,
                    "select",
                    lambda *_: ([1] if next(steps) else [], [], []),
                ),
            ):
                network.main()
                self.assertEqual(
                    changes,
                    [ORIGINAL["wifi"]] + ([] if failed else [OTHER["wifi"]]) + ["home"],
                )
                self.assertFalse(network.STATE.exists())
