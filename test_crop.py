import unittest
from pathlib import Path
from PIL import Image
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu

from image_crop import CropDialog
from layers import rows
from packages import load_saved
import test_controls


class Cropping(unittest.TestCase):
    setUpClass = classmethod(test_controls.Controls.setUpClass.__func__)
    tearDown = test_controls.Controls.tearDown

    def setUp(self):
        test_controls.Controls.setUp(self)
        self.path = self.folder / "Art.png"
        pic = Image.new("RGBA", (120, 80), (5, 20, 40, 175))
        pic.putpixel((15, 12), (255, 5, 25, 0))
        pic.save(self.path)

    def test_drag_and_pixels(self):
        dlg = CropDialog(self.w.view, self.path)
        dlg.mount()
        test_controls.wait()
        canvas = dlg.canvas

        def drag(start, end):
            QTest.mousePress(canvas, Qt.LeftButton, pos=start)
            QTest.mouseMove(canvas, end)
            QTest.mouseRelease(canvas, Qt.LeftButton, pos=end)

        frame, scale = canvas.frame()

        def pixel(x, y):
            return (
                frame.topLeft() + QPoint(round(x * scale), round(y * scale))
            ).toPoint()

        self.assertFalse(dlg.apply.isEnabled())
        drag(pixel(110, 70), pixel(10, 10))
        self.assertEqual(canvas.box, (10, 10, 110, 70))
        drag(pixel(60, 40), pixel(85, 80))
        self.assertEqual(canvas.box, (20, 20, 120, 80))
        drag(pixel(20, 20), pixel(30, 25))
        self.assertEqual(canvas.box, (30, 25, 120, 80))
        QTest.keyClick(canvas, Qt.Key_Left, Qt.ShiftModifier)
        self.assertEqual(canvas.box, (20, 25, 110, 80))
        for side, point in canvas.handles():
            self.assertEqual(canvas.hit(point), side)
        for field, value in zip(dlg.fields, (15, 12, 48, 36)):
            field.setValue(value)
        self.assertEqual(canvas.box, (15, 12, 63, 48))
        self.assertEqual(dlg.result_image().size, (48, 36))
        self.assertEqual(dlg.result_image().getpixel((0, 0)), (255, 5, 25, 0))
        dlg.reject()

    def test_crop_commit_cancel_and_history(self):
        w = self.w
        w.insert([str(self.path)])
        self.assertTrue(w.crop_button.isEnabled())
        w.layers.append([str(self.path)])
        w.layers.select(1)
        menu = QMenu(w)
        w.layers.crop_action(menu)
        self.assertTrue(menu.actions())
        original = rows(w.items.currentItem())
        before = self.path.read_bytes()
        w.crop_button.click()
        test_controls.wait()
        dlg = w.layers.crop_editor
        self.assertTrue(w.view.isAncestorOf(dlg))
        self.assertFalse(dlg.isWindow())
        self.assertEqual(dlg.geometry(), w.view.contentsRect())
        QTest.keyClick(dlg.canvas, Qt.Key_Escape)
        self.assertIsNone(w.layers.crop_editor)
        self.assertEqual(rows(w.items.currentItem()), original)
        menu.actions()[0].trigger()
        dlg = w.layers.crop_editor
        dlg.canvas.set_box((15, 12, 63, 48))
        dlg.apply.click()
        current = rows(w.items.currentItem())
        self.assertEqual(current[0], original[0])
        self.assertEqual(current[1][1:], original[1][1:])
        self.assertNotEqual(current[1][0], str(self.path))
        self.assertEqual(before, self.path.read_bytes())
        with Image.open(current[1][0]) as result:
            self.assertEqual(result.size, (48, 36))
            self.assertEqual(result.getpixel((0, 0))[3], 0)
        w.keys.history(False)
        self.assertEqual(rows(w.items.currentItem()), original)
        w.keys.history(True)
        self.assertEqual(rows(w.items.currentItem()), current)
        target = self.folder / "Sample.spinshow"
        w.save_project(target)
        saved = load_saved(target, w.library)
        with Image.open(Path(saved["layers"][0][0][0])) as result:
            self.assertEqual(result.size, (48, 36))
        w.layers.select_all()
        self.assertFalse(w.crop_button.isEnabled())

    def test_base_image_render(self):
        from scrub import render_frame
        from timeline import plan
        from publication import project_sequence

        w = self.w
        pic = Image.new("RGB", (120, 80), "blue")
        pic.paste("red", (0, 0, 33, 33))
        pic.save(self.path)
        w.insert([str(self.path)])
        w.timing[0].setValue(7)

        w.crop_button.click()
        dlg = w.layers.crop_editor
        dlg.canvas.set_box((0, 0, 33, 33))
        QTest.keyClick(dlg.canvas, Qt.Key_Return)
        seq = w.sequence()
        self.assertEqual(seq[0][1], 7)
        self.assertEqual(project_sequence(w.library, w.project_data())[0][0], seq[0][0])
        frame = render_frame(seq, plan(seq)[0], 2, True, "black")
        center = frame.pixelColor(frame.width() // 2, frame.height() // 2)
        self.assertGreater(center.red(), 230)
        self.assertLess(center.blue(), 20)
        w.keys.history(False)
        self.assertEqual(w.sequence()[0][0], str(self.path))

    def test_shift_crop(self):
        w = self.w
        w.insert([str(self.path), str(self.path)])
        w.crop_button.click()
        test_controls.wait(140)
        c = w.layers.crop_editor.canvas
        frame, scale = c.frame()

        def pt(x, y):
            return (
                frame.topLeft() + QPoint(round(x * scale), round(y * scale))
            ).toPoint()

        def drag(start, end):
            QTest.mousePress(c, Qt.LeftButton, Qt.ShiftModifier, pos=start)
            QTest.mouseRelease(c, Qt.LeftButton, Qt.ShiftModifier, pos=end)

        drag(pt(10, 10), pt(70, 30))
        self.assertEqual(c.box, (10, 10, 70, 50))
        c.set_box((10, 10, 60, 60))
        drag(pt(60, 35), pt(80, 35))
        self.assertEqual(c.box, (10, 0, 80, 70))
        drag(pt(80, 70), pt(50, 50))
        l, t, r, b = c.box
        self.assertEqual(r - l, b - t)
        w.items.setCurrentRow(1)
        self.assertIsNone(w.layers.crop_editor)
