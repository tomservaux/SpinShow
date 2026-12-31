import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import sys, io, json, unittest, tempfile
from unittest.mock import patch, Mock
from PIL import Image
from PySide6.QtCore import Qt, QTimer, QEventLoop, QPointF
from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog
from PySide6.QtTest import QTest
from studio import Job, Studio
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
        # A slow runner can still be rendering when closeEvent defers closing.
        # Drain worker callbacks before destroying the window and its Qt children.
        for _ in range(500):
            wait(20)
            if not any(job.isRunning() for job in self.w.findChildren(Job)):
                break
        else:
            self.fail("Studio worker still running after closing the test window")
        wait()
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
        w.tabs.setCurrentWidget(w.layers.page)
        self.assertTrue(w.copy_up.isVisible())
        self.assertFalse(w.load_playlist.isVisible())
        w.tabs.setCurrentWidget(w.docks.pages["Live"])
        self.assertFalse(w.copy_up.isVisible())
        self.assertTrue(w.load_playlist.isVisible())
        w.tabs.setCurrentWidget(w.history_panel)
        self.assertFalse(w.copy_up.isVisible())
        self.assertFalse(w.load_playlist.isVisible())
        self.assertGreater(w.copy_up.width(), w.load_playlist.width())
        self.assertGreater(
            w.copy_up.iconSize().width(), w.load_playlist.iconSize().width()
        )
        self.assertIn("Copy to Preview", w.load_playlist.toolTip())
        self.assertIn("replace", w.copy_up.toolTip())

    def test_color_dissolve_controls(self):
        from motion_dialog import MotionDialog
        from layer_filters import COLOR_DISSOLVE
        from clip_transform import valid_timing
        from PySide6.QtGui import QColor
        from PySide6.QtCore import QPoint

        path = self.folder / "key.png"
        Image.new("RGB", (320, 320), "red").save(path)
        dlg = MotionDialog(self.w, str(path), [4, 0, 0, 0])
        dlg.clip_inputs = ()
        dlg.add_effect(COLOR_DISSOLVE)
        dlg.show()
        try:
            dlg.key_start.setValue(1.25)
            dlg.key_duration.setValue(0.75)
            self.assertEqual(
                (
                    dlg.tolerance.minimum(),
                    dlg.tolerance.maximum(),
                    dlg.tolerance.value(),
                ),
                (0, 255, 12),
            )
            dlg.key_preview.setCurrentIndex(1)

            def wait_color(red):
                for _ in range(40):
                    wait(70)
                    pix = dlg.screen.pixmap()
                    if (
                        not pix.isNull()
                        and (pix.toImage().pixelColor(160, 160).red() > 180) == red
                    ):
                        return
                self.fail(dlg.screen.text() or "Incorrect key preview")

            wait_color(True)
            QTest.mouseClick(dlg.screen, Qt.LeftButton, pos=QPoint(164, 164))
            self.assertEqual(dlg.key_swatch.color, "#ff0000")
            wait_color(False)
            dlg.pick_color(QColor("#dc0000"))
            dlg.tolerance.setValue(0)
            wait_color(True)
            dlg.tolerance.setValue(40)
            wait_color(False)
            timing = dlg.result_timing()
            self.assertTrue(valid_timing(timing))
            self.assertEqual(timing[-5:], [COLOR_DISSOLVE, 0xDC0000, 40, 1.25, 0.75])
            dlg.key_preview.setCurrentIndex(0)
            wait_color(True)
            restored = MotionDialog(self.w, str(path), timing)
            self.assertEqual(restored.result_timing(), timing)
            restored.shutdown()
            restored.deleteLater()
        finally:
            dlg.reject()
            dlg.deleteLater()

    def test_start_times_and_tools(self):
        from motion import NAMES, motions, defaults, pack, ROTATE
        from motion_dialog import MotionDialog
        from layer_filters import INVERT, COLOR_DISSOLVE
        from effect_tree import entries_for
        from packages import validate
        from clip_transform import valid_timing
        w = self.w
        path = self.folder / "image.png"
        Image.new("RGB", (90, 45), "red").save(path)
        w.insert([str(path)])
        wait(240)
        for b in (w.frame_button, w.media_button, w.text_button, w.gif_button,
                  w.export_button, w.link_button, w.bg_menu):
            self.assertEqual(b.x(), w.settings_button.x())
            self.assertTrue(b.isVisible())
        old = w.mode.currentIndex()
        w.frame_button.click()
        self.assertEqual(w.mode.currentIndex(), 1-old)
        self.assertIn(w.mode.currentText(), w.frame_button.toolTip())
        dlg = MotionDialog(w, str(path), [5, 0, 0, 0])
        for kind in range(1, len(NAMES)):
            dlg.add_effect(kind)
            self.assertFalse(dlg.key_start.isHidden())
            self.assertEqual(dlg.key_start.value(), 0)
            dlg.key_start.setValue(1.25)
            self.assertTrue(valid_timing(dlg.result_timing()))
            self.assertEqual(dlg.stack[0][3 if kind == COLOR_DISSOLVE else 5], 1.25)
            dlg.remove_effect()
        dlg.add_effect(ROTATE)
        dlg.key_start.setValue(1.25)
        dlg.add_effect(INVERT)
        dlg.key_start.setValue(2)
        dlg.move_effect(-1)
        dlg.stack_list.setCurrentRow(1)
        self.assertEqual(dlg.key_start.value(), 1.25)
        self.assertEqual(motions(dlg.combined()), dlg.stack)
        dlg.shutdown()
        dlg.deleteLater()
        stack = [["Turn", [*defaults(ROTATE), 1.25]], ["Invert", [*defaults(INVERT), 2]]]
        w.tree.fx.write(0, 0, stack, 0)
        wait(250)
        self.assertEqual(entries_for(w.items.item(0), 0), stack)
        self.assertEqual(w.tree.leaves[0].child(0).childCount(), 2)
        w.tree.fx.write(0, -1, stack, 0)
        wait(240)
        validate(w.project_data())
        self.assertEqual(motions(pack(x[1] for x in stack))[1][-1], 2)
        self.assertFalse(valid_timing([5,0,0,0,0,1,0,0,0,0,0,0,2,1]))

    def test_fade_controls(self):
        from motion_dialog import MotionDialog
        from motion import motions, pack, start_time, effect_label
        from layer_filters import FILTERS, FADE_MODES, DISSOLVE, PIXELATE, OPACITY
        from clip_transform import valid_timing
        from packages import validate, write_package, load_saved
        from layers import rows

        w = self.w
        path = self.folder / "fade.png"
        Image.new("RGB",(60,60),"blue").save(path)
        w.insert([str(path)])
        wait(180)
        d = MotionDialog(w,str(path),[8,0,0,0])
        entries = []
        for kind in FILTERS:
            d.add_effect(kind)
            combo = {PIXELATE:d.pixel_mode,DISSOLVE:d.phase}.get(kind,d.fade)
            for i, label in enumerate(FADE_MODES,1):
                combo.setCurrentText(label)
                self.assertEqual(d.fade_mode(),i)
                d.key_start.setValue(.5)
                self.assertEqual(d.fade_in.isHidden(), i == 2)
                self.assertEqual(d.fade_out.isHidden(), i == 1)
                if i != 2:
                    d.fade_in.setValue(.25)
                if i != 1:
                    d.fade_out.setValue(1.25)
                if i>=3:
                    d.hold.setValue(.75)
                if kind == OPACITY:
                    self.assertEqual(d.amount.value(),100)
                row=d.stack[0]
                self.assertIn(label,effect_label(row))
                self.assertEqual(start_time(row),.5)
                self.assertEqual(row[7],.75 if i>=3 else 0)
                self.assertTrue(valid_timing(d.result_timing()),row)
                self.assertEqual(motions(pack([row])),[row])
                d.display_stack(0)
                self.assertEqual(d.stack[0],row)
                self.assertEqual(combo.currentText(),label)
                if i >= 3:
                    self.assertEqual(d.fade_in.value(),.25)
                    self.assertEqual(d.fade_out.value(),1.25)
                    self.assertIn("2.25 s" if i == 5 else "2.75 s", d.note.text())
                    legacy = row[:8]
                    d.stack[0] = legacy
                    d.display_stack(0)
                    self.assertEqual(d.fade_in.value(), d.fade_out.value())
                    self.assertEqual(d.stack[0],legacy)
                    d.fade_out.setValue(1.25)
            entries.append(["",list(d.stack[0])])
            d.remove_effect()
        d.shutdown()
        w.tree.fx.write(0,0,entries,0)
        doc=w.project_data()
        validate(doc)
        out=self.folder/"fades.spinshow"
        write_package(out,doc,w.library)
        saved=load_saved(out,w.library)
        self.assertEqual(saved["items"][0][1][4:],rows(w.items.currentItem())[0][1])
        self.assertIn("Pulse",w.tree.leaves[0].layer_nodes[0].child(0).text(0))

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
        dlg.zoom_last.setValue(440)
        dlg.add_effect(ROTATE)
        dlg.rpm.setValue(30)
        dlg.add_effect(5)
        dlg.move_effect(-1)
        dlg.remove_effect()
        timing = json.loads(json.dumps(dlg.result_timing()))
        self.assertTrue(valid_timing(timing))
        self.assertEqual(timing[14], 440)
        self.assertEqual(timing[-1], 30)
        dlg.shutdown()
        w.layers.write([[str(path), timing[4:], None]], 0)
        w.tabs.setCurrentWidget(w.layers.page)
        wait(180)
        tree = w.layers.list
        root = tree.leaves[0].child(0)
        self.assertEqual(root.childCount(), 2)
        self.assertEqual(root.text(0), "Image 1")
        self.assertTrue(root.toolTip(0).endswith("image.png"))
        pos = tree.visualItemRect(root).topLeft() + QPointF(22, 8).toPoint()
        QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=pos)
        QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=pos)
        wait(QApplication.doubleClickInterval() + 80)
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
        self.assertEqual(tree.leaves[0].child(0).childCount(), 1)
        self.assertEqual(rows(w.items.currentItem())[0][1][7], 1)
        w.layers.append([str(path)])
        w.layers.reorder(-1)
        self.assertEqual(w.layers.name(1), "Badge")
        wait(180)

    def test_motion_path_editor(self):
        from motion import MOTION_PATH, motions
        from motion_dialog import MotionDialog
        from packages import validate, write_package, load_saved
        from PySide6.QtCore import QPoint
        from effect_tree import entries_for
        w = self.w
        file = self.folder / "sample.png"
        Image.new("RGB",(60,80),"red").save(file)
        w.insert([str(file)])
        w.layers.append([str(file)])
        wait(240)
        self.assertTrue(w.timing_panel.isHidden())
        w.timing_toggle.click()
        self.assertTrue(w.timing_panel.isVisible())
        w.timing[1].setValue(.25)
        w.timing_toggle.click()
        self.assertEqual(w.sequence()[0][2], .25)
        d = MotionDialog(w, str(file), [6,0,0,0])
        d.show()
        d.effects.setCurrentIndex(d.effects.findData(MOTION_PATH))
        e = d.path_editor
        self.assertTrue(e.canvas.isVisible())
        d.key_start.setValue(.4)
        e.duration.setValue(2)
        e.curve.setCurrentIndex(1)
        wait(80)
        QTest.mouseClick(e.canvas, Qt.LeftButton, pos=QPoint(100,230))
        self.assertEqual(len(e.points),4)
        e.up.click()
        self.assertEqual(e.index,2)
        e.minus.click()
        self.assertEqual(len(e.points),3)
        e.select(1)
        def drag(point):
            end = point + QPoint(10, 15)
            QTest.mousePress(e.canvas, Qt.LeftButton, pos=point)
            QTest.mouseMove(e.canvas,end)
            QTest.mouseRelease(e.canvas, Qt.LeftButton, pos=end)
        drag(list(e.canvas.knots())[1][0].toPoint())
        self.assertGreater(e.points[1][0],150)
        old = e.points[1][2:]
        drag(list(e.canvas.knots())[1][1].toPoint())
        self.assertNotEqual(e.points[1][2:],old)
        timing = d.result_timing()
        self.assertEqual(motions(timing[11:])[0],d.values())
        d.reject()
        d.deleteLater()
        w.layers.write([[str(file),timing[4:],None],[str(file),[],None]],0)
        w.tree.setCurrentItem(w.tree.leaves[0])
        def add(dialog):
            self.assertIsNotNone(dialog.clip_inputs)
            dialog.add_effect(MOTION_PATH)
            dialog.shutdown()
            return 1
        with patch.object(MotionDialog,"exec",add):
            w.animate_button.click()
        wait(200)
        self.assertEqual(entries_for(w.items.item(0),-1)[0][1][0], MOTION_PATH)
        doc = w.project_data()
        validate(doc)
        archive = self.folder / "Path.spinshow"
        write_package(archive,doc,w.library)
        saved = load_saved(archive,w.library)
        self.assertEqual(saved["items"][0][1][11:],timing[11:])
        self.assertEqual(saved["clip_data"],doc["clip_data"])

    def test_layer_groups(self):
        from layers import groups, rows
        from effect_tree import entries_for
        from motion_dialog import MotionDialog
        from motion import ROTATE
        from layer_filters import OPACITY
        from packages import validate, write_package, load_saved
        from PySide6.QtWidgets import QMenu

        w = self.w
        stack = []
        for i, color in enumerate(("red", "green", "blue", "gold")):
            path = self.folder / (color+".png")
            Image.new("RGB", (50,50),color).save(path)
            stack.append([str(path), [0,.2,i*110-165,0,0,0,0],None])
        w.insert([stack[0][0]])
        w.layers.write(stack, 0)
        wait(300)
        item = w.items.currentItem()
        w.layers.select_many({0,2}, 2)
        QTest.keyClick(w.tree, Qt.Key_G, Qt.ControlModifier)
        wait(280)
        self.assertEqual(groups(item),[dict(name="Group 1",members=[1,2],stack=[])])
        self.assertEqual(rows(item),[stack[1],stack[0],stack[2],stack[3]])
        self.assertEqual(w.layers.index, -2)
        self.assertEqual(len(w.view.controls),11)
        leaf = w.tree.leaves[0]
        node = leaf.group_nodes[-2]
        self.assertIs(node, w.tree.currentItem())
        self.assertIs(leaf.layer_nodes[1].parent(),node)
        w.tree.commit_name(node,"Pair")
        self.assertEqual(groups(item)[0]["name"],"Pair")
        menu = QMenu(w)
        w.layers.group_actions(menu)
        def add(dialog):
            self.assertEqual(dialog.group_index,0)
            dialog.add_effect(ROTATE)
            dialog.key_start.setValue(.35)
            dialog.add_effect(OPACITY)
            dialog.amount.setValue(45)
            dialog.shutdown()
            return 1
        with patch.object(MotionDialog,"exec",add):
            next(a for a in menu.actions() if a.text()=="Add Animation/Effect").trigger()
        wait(300)
        effects = entries_for(item,-2)
        self.assertEqual([e[1][0] for e in effects],[ROTATE,OPACITY])
        self.assertFalse(entries_for(item,-1))
        self.assertFalse(entries_for(item,1))
        branch = w.tree.leaves[0].group_nodes[-2]
        self.assertEqual(branch.childCount(),4)
        w.tree.commit_name(branch.child(2),"Turning")
        self.assertEqual(entries_for(item,-2)[0][0],"Turning")
        w.tree.setCurrentItem(branch.child(0))
        self.assertEqual(w.layers.index,2)
        w.tree.setCurrentItem(branch)
        self.assertEqual(w.layers.multiple,{1,2})
        w.layers.reorder(1)
        wait(250)
        self.assertEqual(groups(item)[0]["members"],[2,3])
        doc = w.project_data()
        validate(doc)
        output = self.folder/"group.spinshow"
        write_package(output,doc,w.library)
        reopened = load_saved(output,w.library)
        self.assertEqual(reopened["clip_data"],doc["clip_data"])
        with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):
            QTest.keyClick(w.tree, Qt.Key_G, Qt.ControlModifier | Qt.ShiftModifier)
        wait(180)
        self.assertEqual(groups(item),[])
        self.assertEqual(len(rows(item)),4)
        w.keys.history(False)
        wait(350)
        self.assertEqual(groups(w.items.currentItem())[0]["name"],"Pair")
        self.assertEqual(len(entries_for(w.items.currentItem(),-2)),2)
        w.layers.select(-2)
        QTest.keyClick(w.tree, Qt.Key_D, Qt.ControlModifier)
        wait(240)
        self.assertEqual(len(groups(w.items.currentItem())),2)
        self.assertEqual(entries_for(w.items.currentItem(),-3),entries_for(w.items.currentItem(),-2))
        self.assertEqual(groups(w.items.currentItem())[1]["members"],[4,5])
        validate(w.project_data())

    def test_nested_group_shortcuts(self):
        from layers import groups
        from packages import validate, write_package, load_saved
        from motion import defaults, ZOOM_IN
        from layer_filters import OPACITY
        w = self.w
        path = self.folder / "nested.png"
        Image.new("RGB", (60,60), "blue").save(path)
        w.insert([str(path)])
        w.layers.write([[str(path), [0,.2,i*80-160,0,0,0,0],None] for i in range(5)], 0)
        wait(240)
        item = w.items.currentItem()
        for i in (0,2):
            w.layers.select_many({i,i+1},i)
            QTest.keyClick(w.tree, Qt.Key_G, Qt.ControlModifier)
        w.tree.fx.write(0,-2,[["Child fade",[OPACITY,50,0,0,0]]],0)
        w.layers.select(-2)
        leaf = w.tree.leaves[0]
        second = leaf.group_nodes[-3]
        w.tree.scrollToItem(second)
        QTest.mouseClick(w.tree.viewport(),Qt.LeftButton,Qt.ControlModifier,
                         w.tree.visualItemRect(second).center())
        self.assertEqual(w.layers.multiple,{0,1,2,3})
        QTest.keyClick(w.tree, Qt.Key_G, Qt.ControlModifier)
        self.assertEqual(w.layers.index,-4)
        w.tree.fx.write(0,-4,[["Parent zoom",list(defaults(ZOOM_IN))]],0)
        leaf = w.tree.leaves[0]
        for key in (-2,-3):
            self.assertIs(leaf.group_nodes[key].parent(), leaf.group_nodes[-4])
        w.layers.select(-4)
        w.layers.pick(4,Qt.ControlModifier)
        QTest.keyClick(w.view,Qt.Key_G,Qt.ControlModifier)
        self.assertEqual(w.layers.index,-5)
        with patch.object(QMessageBox,"question") as confirm:
            QTest.keyClick(w.view,Qt.Key_U,Qt.ControlModifier)
            confirm.assert_not_called()
        doc = w.project_data()
        validate(doc)
        file = self.folder / "nested.spinshow"
        write_package(file,doc,w.library)
        self.assertEqual(load_saved(file,w.library)["clip_data"],doc["clip_data"])
        w.layers.select(-4)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.Cancel) as confirm:
            QTest.keyClick(w.tree,Qt.Key_U,Qt.ControlModifier)
            self.assertIn("Parent zoom",confirm.call_args.args[2])
            self.assertNotIn("Child fade",confirm.call_args.args[2])
            self.assertEqual(confirm.call_args.args[-1], QMessageBox.Cancel)
        self.assertEqual(len(groups(item)),3)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):
            QTest.keyClick(w.tree,Qt.Key_U,Qt.ControlModifier)
        self.assertEqual(len(groups(item)),2)
        self.assertEqual(groups(item)[0]["stack"][0][0],"Child fade")
        validate(w.project_data())

    def test_text_modes(self):
        from graphics import Lettering
        from effects import EFFECTS
        dialog = Lettering(self.w)
        settings = dialog.settings()
        for index, preset in enumerate(EFFECTS):
            settings[8] = index
            dialog.load(settings)
            self.assertEqual(dialog.settings()[8],index)
            self.assertEqual(dialog.preset(),preset)
        dialog.timer.stop()
        dialog.deleteLater()

    def test_animation_families(self):
        from motion_dialog import MotionDialog
        from motion import FAMILIES, pack, motions, valid_motion
        path = self.folder / "family.png"
        Image.new("RGB",(60,60),"red").save(path)
        d = MotionDialog(self.w,str(path),[6,0,0,0])
        for title, modes in FAMILIES.items():
            d.effects.setCurrentIndex(d.effects.findData(next(iter(modes))))
            d.key_start.setValue(.7)
            count = len(d.stack)
            for key in modes:
                if key == 2:
                    d.out_first.setChecked(True)
                else:
                    d.mode.setCurrentIndex(d.mode.findData(key))
                self.assertEqual(len(d.stack),count)
                self.assertEqual(d.stack[-1][0],key)
                self.assertEqual(d.stack[-1][5],.7)
                self.assertTrue(valid_motion(d.stack[-1]))
        for key in (1,2):
            legacy = (key,.4,30,60,180,.25)
            d.stack = [legacy]
            d.aliases = [""]
            d.display_stack(0)
            self.assertEqual(d.mode.currentText(),"Pulse")
            self.assertEqual(motions(pack(d.stack)),[legacy])
        d.shutdown()

    def test_layer_add_menu(self):
        from motion_dialog import MotionDialog
        from motion import ROTATE
        from layer_filters import BLUR
        from effect_tree import entries_for
        from PySide6.QtWidgets import QMenu
        from packages import validate, write_package, load_saved
        from layers import rows

        w = self.w
        path = self.folder / "sample.png"
        Image.new("RGB", (100, 90), "blue").save(path)
        w.insert([str(path)])
        w.layers.append([str(path)])
        wait(250)
        item = w.items.currentItem()
        menu = QMenu(w)
        w.layers.add_motion_action(menu)
        action = menu.actions()[0]
        self.assertEqual(action.text(), "Add Animation/Effect")
        def add_pair(dialog):
            self.assertEqual(dialog.stack_list.currentRow(), -1)
            dialog.effects.setCurrentIndex(dialog.effects.findData(ROTATE))
            dialog.key_start.setValue(.75)
            dialog.effects.setCurrentIndex(dialog.effects.findData(BLUR))
            dialog.key_start.setValue(2.5)
            self.assertEqual(dialog.stack_list.count(), 2)
            self.assertIn("0.75 s", dialog.stack_list.item(0).text())
            dialog.shutdown()
            return 1
        with patch.object(MotionDialog, "exec", add_pair):
            action.trigger()
        wait(230)
        saved = entries_for(item, 1)
        self.assertEqual([v[0] for _, v in saved], [ROTATE, BLUR])
        self.assertEqual([v[5] for _, v in saved], [.75, 2.5])
        self.assertEqual(entries_for(item, 0), [])
        self.assertEqual(w.tree.leaves[0].child(0).childCount(), 2)
        def append(dialog):
            self.assertEqual(dialog.stack_list.currentRow(), -1)
            dialog.effects.setCurrentIndex(dialog.effects.findData(ROTATE))
            dialog.key_start.setValue(3)
            dialog.shutdown()
            return 1
        with patch.object(MotionDialog, "exec", append):
            action.trigger()
        wait(200)
        self.assertEqual(entries_for(item, 1)[:2], saved)
        self.assertEqual(entries_for(item, 1)[2][1][-1], 3)
        self.assertTrue(w.tree.leaves[0].child(0).isExpanded())
        project = w.project_data()
        validate(project)
        file = self.folder / "motion.spinshow"
        write_package(file, project, w.library)
        self.assertEqual(load_saved(file, w.library)["layers"][0][0][1], rows(item)[1][1])

    def test_zoom_extents(self):
        from motion_dialog import MotionDialog
        from motion import ZOOM_IN, ZOOM_OUT, ZOOM_BOTH, valid_motion
        from clip_transform import valid_timing
        path = self.folder / "zoom.png"
        Image.new("RGB",(80,80),"red").save(path)
        d = MotionDialog(self.w,str(path),[5,0,0,0])
        d.add_effect(ZOOM_IN)
        labels = lambda: [d.form.labelForField(box).text() for box in (d.zoom_first,d.zoom_last)]
        self.assertEqual(labels(),["Start size","Max size"])
        self.assertTrue(all(box.isHidden() for box in d.fields))
        d.zoom_last.setValue(1100)
        d.zoom_rate.setValue(500)
        d.zoom_hide.setChecked(True)
        d.key_start.setValue(.5)
        self.assertIn("Disappears at 2.50 s",d.note.text())
        self.assertTrue(valid_timing(d.result_timing()))
        saved = json.loads(json.dumps(d.result_timing()))
        restored = MotionDialog(self.w,str(path),saved)
        self.assertEqual(restored.result_timing(), saved)
        self.assertTrue(restored.zoom_hide.isChecked())
        d.mode.setCurrentIndex(d.mode.findData(ZOOM_OUT))
        self.assertEqual(labels(),["Start size","Min size"])
        self.assertEqual(d.zoom_first.value(),1100)
        d.zoom_last.setValue(0)
        for k in (ZOOM_BOTH,1):
            d.mode.setCurrentIndex(d.mode.findData(k))
            self.assertEqual(labels(),["Min size","Max size"])
            self.assertEqual(d.zoom_values()[:3],(0,1100,500))
            self.assertTrue(valid_motion(d.stack[-1]))
        self.assertTrue(d.zoom_hide.isHidden())
        d.zoom_rate.setValue(1)
        self.assertIn("too soon", d.note.text())
        d.zoom_first.setValue(1200)
        self.assertTrue(valid_motion(d.stack[-1]))
        self.assertFalse(valid_motion((ZOOM_IN,-100,400,200,0)))
        self.assertFalse(valid_motion((ZOOM_IN,-100,100,10001,1)))
        d.shutdown()
        restored.shutdown()

    def test_spiral_settings(self):
        from motion_dialog import MotionDialog
        from motion import SPIRAL_IN, SPIRAL_BOTH, ROTATE
        from clip_transform import valid_timing

        path = self.folder / "image.png"
        Image.new("RGB", (80, 80), "red").save(path)
        dialog = MotionDialog(self.w, str(path), [5, 0, 0, 0])
        dialog.effects.setCurrentIndex(dialog.effects.findData(SPIRAL_IN))
        dialog.mode.setCurrentIndex(dialog.mode.findData(SPIRAL_BOTH))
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
        restored.effects.setCurrentIndex(restored.effects.findData(ROTATE))
        self.assertTrue(valid_timing(restored.result_timing()))
        dialog.shutdown()
        restored.shutdown()

    def test_box_select(self):
        from PySide6.QtCore import QPoint

        w = self.w
        path = self.folder / "square.png"
        Image.new("RGB", (80, 80), "red").save(path)
        w.insert([str(path)])
        w.layers.write([[str(path), [0, .18, x, 0, 0, 0, 0], None]
                        for x in (-165, 0, 165)], -1)
        wait(300)
        view = w.view
        first, second, third = [p.boundingRect() for p in view.polygons]
        a = first.topLeft().toPoint() - QPoint(8, 8)
        b = QPoint(round(second.center().x()), round(second.bottom()) + 8)
        with patch.object(w, "clip_menu") as menu:
            for button, expected in [(Qt.LeftButton, {0}), (Qt.RightButton, {0, 1})]:
                QTest.mousePress(view, button, pos=a)
                QTest.mouseMove(view, b)
                self.assertTrue(view.band.isVisible())
                QTest.mouseRelease(view, button, pos=b)
                self.assertFalse(view.band.isVisible())
                self.assertEqual(w.layers.multiple or {w.layers.index}, expected)
            menu.assert_not_called()
            QTest.mouseClick(view, Qt.RightButton, pos=b)
            menu.assert_called_once()
            end = third.bottomRight().toPoint() + QPoint(8, 8)
            QTest.mousePress(view, Qt.LeftButton, pos=end)
            QTest.mouseMove(view, a)
            QTest.mouseRelease(view, Qt.LeftButton, pos=a)
            self.assertTrue(view.whole)

    def test_empty_preview_deselects(self):
        from layers import rows
        w = self.w
        path = self.folder / "gap.png"
        Image.new("RGBA", (80,80), "red").save(path)
        w.insert([str(path)])
        w.layers.write([[str(path), [0,.18,x,0,0,0,0],None] for x in (-160,160)],0)
        wait(300)
        view = w.view
        item = w.items.currentItem()
        before = rows(item)
        gap = view.rect().center() + QPointF(0,20).toPoint()
        self.assertEqual(view.layer_at(QPointF(gap)),-1)
        for select in (lambda: w.layers.select(0), w.layers.select_all,
                       lambda: w.layers.select(-1,clip=True), w.layers.select_all):
            select()
            self.assertTrue(view.controls)
            QTest.mouseClick(view,Qt.LeftButton,pos=gap)
            self.assertFalse(view.controls)
            self.assertFalse(view.whole)
            self.assertFalse(w.layers.multiple)
            self.assertEqual(w.layers.index,-1)
            self.assertFalse(w.tree.selectedItems())
            self.assertIsNone(w.tree.currentItem())
            self.assertIs(w.items.currentItem(),item)
            self.assertEqual(rows(item),before)
        w.layers.select_all()
        w.layers.group_selected()
        wait(250)
        QTest.mouseClick(view,Qt.LeftButton,Qt.ControlModifier,gap)
        self.assertFalse(view.controls)
        self.assertFalse(w.tree.selectedItems())
        QTest.mouseClick(view,Qt.LeftButton,pos=view.polygons[0].boundingRect().center().toPoint())
        self.assertEqual(w.layers.index,-2)

    def test_selected_play(self):
        from packages import write_package
        import studio
        w = self.w
        files = []
        for color in ("red", "green", "blue", "white"):
            file = self.folder / (color + ".png")
            Image.new("RGB", (40, 40), color).save(file)
            files.append(str(file))
        w.show_timing = [.65, 0, 0, .15]
        w.insert([files[0], files[3]])
        path = self.folder / "Pair.spinshow"
        write_package(path, dict(name="Pair", fit=0, padding="clear",
                      items=[[p, [.65, 0, 0, .15], None] for p in files[1:3]]), w.library)
        w.drop_show(1, [str(path)])
        wait(300)
        tree = w.tree
        for node, lo, hi in [(tree.leaves[1], 1, 2), (tree.groups[1], 1, 3),
                             (tree.groups[0], 0, 4)]:
            tree.setCurrentItem(node)
            wait(120)
            with patch("studio.build", wraps=studio.build) as build:
                w.primary.click()
                self.assertEqual(len(build.call_args.args[0]), hi - lo)
                self.assertAlmostEqual(build.call_args.kwargs["preview_start"], 0)
                self.assertAlmostEqual(w.strip.position, w.strip.items[lo][1])
                if hi == 3:
                    wait(450)
                    w.primary.click()
                    self.assertTrue(w.paused)
                    pos = w.strip.position
                    w.primary.click()
                    self.assertAlmostEqual(w.strip.position, pos)
                for _ in range(100):
                    if not w.stream:
                        break
                    wait(50)
                self.assertEqual(w.status.text(), "Preview finished")
                self.assertAlmostEqual(w.strip.position, sum(w.strip.items[hi-1][1:3]))
                w.stop()
                self.assertAlmostEqual(w.strip.position, w.strip.items[lo][1])

    def test_layer_selection_on_canvas_and_tree(self):
        from layers import rows

        w = self.w
        stack = []
        for i, color in enumerate(("red", "blue", "green", "yellow")):
            path = self.folder / (color + ".png")
            Image.new("RGBA", (90, 90), color).save(path)
            stack.append([str(path), [0, 0.22, i * 130 - 195, 0, 0, 0, 0], None])
        w.insert([stack[0][0]])
        w.layers.write(stack, 0)
        wait(350)
        tree = w.tree
        leaf = tree.leaves[0]

        def click_layer(i, mod=Qt.NoModifier):
            point = tree.visualItemRect(leaf.child(3 - i)).center()
            QTest.mouseClick(tree.viewport(), Qt.LeftButton, mod, point)

        click_layer(0)
        click_layer(2, Qt.ControlModifier)
        self.assertEqual(w.layers.multiple, {0, 2})
        self.assertEqual({n.layer for n in tree.selectedItems()}, {0, 2})
        click_layer(3, Qt.ShiftModifier)
        self.assertEqual(w.layers.multiple, {2, 3})
        QTest.keyClick(tree, Qt.Key_A, Qt.ControlModifier)
        self.assertEqual(w.layers.multiple, {0, 1, 2, 3})
        self.assertFalse(w.layers.minus.isEnabled())
        self.assertTrue(w.view.whole)
        self.assertEqual(len(w.view.controls), 11)

        def canvas(i, mod=Qt.NoModifier):
            p = w.view.polygons[i].boundingRect().center().toPoint()
            QTest.mouseClick(w.view, Qt.LeftButton, mod, p)

        canvas(0)
        self.assertEqual(w.layers.index, 0)
        canvas(1, Qt.ControlModifier)
        self.assertEqual(w.layers.multiple, {0, 1})
        canvas(3, Qt.ShiftModifier)
        self.assertEqual(w.layers.multiple, {1, 2, 3})
        self.assertEqual({n.layer for n in tree.selectedItems()}, {1, 2, 3})
        QTest.keyClick(w.view, Qt.Key_A, Qt.ControlModifier)
        self.assertEqual(w.layers.multiple, {0, 1, 2, 3})
        self.assertTrue(w.view.whole)
        self.assertEqual(len(w.view.controls), 11)
        canvas(3, Qt.ControlModifier)
        self.assertFalse(w.view.whole)
        self.assertEqual(w.layers.multiple, {0, 1, 2})
        w.layers.up.click()
        wait(180)
        self.assertEqual(w.layers.multiple, {1, 2, 3})
        self.assertEqual(rows(w.items.currentItem()), [stack[3], *stack[:3]])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            w.layers.minus.click()
        wait()
        self.assertEqual(rows(w.items.currentItem()), [stack[3]])
        w.keys.history(False)
        wait()
        self.assertEqual(len(rows(w.items.currentItem())), 4)
        w.layers.select_all_button.click()
        self.assertEqual(len(tree.selectedItems()), 4)
        w.title.setText("Keep typing")
        w.title.setFocus()
        QTest.keyClick(w.title, Qt.Key_A, Qt.ControlModifier)
        self.assertEqual(w.title.selectedText(), "Keep typing")

    def test_settings_alignment(self):
        w = self.w
        for width in (1050, 1450):
            w.resize(width, 860)
            for visible in (True, False):
                w.update_notice.setText("Update v0.1.2 available")
                w.update_notice.setVisible(visible)
                wait()
                for tool in (w.edit_button, w.swatches.eye, w.swatches, w.settings_button):
                    self.assertEqual(
                        w.top_settings.mapTo(w, w.top_settings.rect().center()).x(),
                        tool.mapTo(w, tool.rect().center()).x(),
                    )

    def test_display_rename(self):
        from library import read_json

        w = self.w
        lib = w.library
        lib.capture([("Title", b"12345678", 3)], w.display_name())
        with patch("preferences.QInputDialog.getText", return_value=("  Café  ", True)):
            w.selector.actions()[-1].trigger()
        self.assertIs(w.library, lib)
        self.assertEqual(w.selector.currentText(), "Café")
        self.assertIn("Café", w.live_title.text())
        self.assertIn("Café", w.fan_header.text())
        self.assertEqual(read_json(lib.current)["display_name"], "Café")
        self.assertEqual(selected(settings(w.config_path)), dict(ORIGINAL, name="Café"))
        dlg = Preferences(w, dict(w.config, displays=[w.profile, OTHER]), True)
        with patch("preferences.QInputDialog.getText", return_value=("lobby", True)), patch.object(QMessageBox, "warning") as warn:
            dlg.rename()
            warn.assert_called_once()
        self.assertEqual(dlg.default.currentText(), "Café")
        with patch("preferences.QInputDialog.getText", return_value=("Studio", True)):
            dlg.rename()
        self.assertEqual(dlg.default.currentText(), "Studio")
        self.assertEqual(dlg.default.currentData(), ORIGINAL["wifi"])
        self.assertEqual(w.display_name(), "Café")
        dlg.deleteLater()

    def test_saved_clips_and_title_cards(self):
        from packages import load_saved, metadata
        from libraries import save_clip
        from PySide6.QtWidgets import QMenu
        from motion import defaults, ROTATE
        from clip_transform import DEFAULT

        w = self.w
        tree = w.tree
        saved = tree.saved
        files = []
        for color in ("red","blue"):
            path = self.folder / (color+".png")
            Image.new("RGB",(80,80),color).save(path)
            files.append(str(path))
        w.title.setText("Opening")
        w.insert([files[0]])
        wait(180)
        standalone = save_clip(w.library, w.project_data(),0,"Red")
        original = standalone.read_bytes()
        w.defaults()
        w.title.setText("Opening")
        w.insert([str(standalone),files[1]])
        wait(200)
        w.items.item(0).setData(Qt.UserRole+1,[7,0,0,0])
        w.items.setCurrentRow(1)
        w.layers.write([[files[1],[0,*DEFAULT,*defaults(ROTATE)],None]],0)
        wait(180)
        root = tree.groups[0]
        tree.setCurrentItem(root)
        wait(350)
        self.assertIsNotNone(w.last)
        self.assertGreater(w.last.pixelColor(336,336).red(),220)
        saved.set_card(root, 1)
        wait(460)
        self.assertIsNotNone(w.last)
        self.assertGreater(w.last.pixelColor(336,336).blue(),220)
        self.assertEqual(len(w.sequence()),2)
        menu = QMenu(tree)
        saved.menu(menu, tree.leaves[0])
        self.assertEqual([a.text() for a in menu.actions()[:2]], ["Save","Reload"])
        package = self.folder / "Opening.spinshow"
        w.save_project(package)
        versions = metadata(package)["clip_versions"]
        saved.save(root)
        self.assertNotEqual(versions,metadata(package)["clip_versions"])
        self.assertEqual(standalone.read_bytes(),original)
        tree.setCurrentItem(tree.leaves[0])
        wait(180)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            saved.reload(tree.leaves[0])
            self.assertEqual(w.sequence()[0][1],15)
            saved.reload(tree.leaves[0],True)
            self.assertEqual(w.sequence()[0][1],7)
            wait(300)
            saved.save(tree.leaves[0])
            for _ in range(30):
                wait(60)
                if not w.busy:
                    break
            self.assertEqual(metadata(standalone)["items"][0][1][0],7)
            w.items.item(0).setData(Qt.UserRole+1,[9,0,0,0])
            saved.reload(tree.groups[0])
            self.assertEqual(w.sequence()[0][1],7)
        self.assertEqual(w.sequence()[1][1],15)
        Path(files[1]).unlink()
        reopened = load_saved(package, w.library)
        self.assertTrue(Path(reopened["cards"][""]["items"][0][0]).exists())
        self.assertEqual(reopened["cards"][""]["items"][0][1][-5],ROTATE)
        w.tree.chain_show(package)
        nested = tree.groups[1]
        self.assertIn(tree.group_key(nested), saved.cards)
        tree.setCurrentItem(nested)
        wait(300)
        self.assertGreater(w.last.pixelColor(336,336).blue(),220)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            w.items.item(2).setData(Qt.UserRole+1,[10,0,0,0])
            saved.reload(nested)
            self.assertEqual(w.sequence()[2][1],7)
        self.assertEqual(len(w.sequence()),4)

    def test_clip_effects(self):
        from effect_tree import stack, entries_for
        from motion import defaults, ROTATE
        from layer_filters import INVERT, BLUR
        from preview_tree import CHAIN
        from packages import validate, write_package, load_saved
        from timeline import build, plan
        from scrub import render_frame
        from motion_dialog import MotionDialog
        from PySide6.QtWidgets import QMenu

        w = self.w
        tree = w.tree
        files = []
        for color in ("red", "blue", "green"):
            path = self.folder / (color + ".png")
            Image.new("RGB", (60, 60), color).save(path)
            files.append(str(path))
        w.show_timing = [0.6, 0, 0, 0]
        w.insert(files)
        for i in (0, 1):
            w.items.item(i).setData(CHAIN, [["x", "Segment"]])
        w.layers.write([[files[0], [], None], [files[1], [0, 0.4], None]], 0)
        wait(140)
        menu = QMenu(tree)
        tree.fx.clip_menu(menu, 0)
        self.assertEqual([a.text() for a in menu.actions()[:2]], ["Add effect","Add animation"])
        with patch.object(MotionDialog, "exec", return_value=1):
            next(a for a in menu.actions()[0].menu().actions() if a.text() == "Invert").trigger()
        wait()
        self.assertEqual(stack(w.items.item(0)), [["", list(defaults(INVERT))]])
        self.assertEqual(tree.currentItem().text(0), "Invert")
        seq = w.sequence()
        image = render_frame(seq, plan(seq)[0], 0.1, False, "black")
        self.assertGreater(image.pixelColor(336, 336).red(), 220)
        self.assertGreater(image.pixelColor(336, 336).green(), 220)
        self.assertGreater(image.pixelColor(120, 336).blue(), 220)
        tree.setFocus()
        def key(k, mod=Qt.ControlModifier):
            QTest.keyClick(tree, k, mod)
            wait()
        key(Qt.Key_C)
        tree.setCurrentItem(tree.groups[1])
        key(Qt.Key_V)
        self.assertEqual([len(stack(w.items.item(i))) for i in range(3)], [2,1,0])
        key(Qt.Key_Z)
        self.assertEqual([len(stack(w.items.item(i))) for i in range(3)], [1,0,0])
        tree.setCurrentItem(tree.groups[0])
        key(Qt.Key_V)
        self.assertEqual([len(stack(w.items.item(i))) for i in range(3)], [2,1,1])
        tree.setCurrentItem(tree.leaves[1])
        with patch.object(MotionDialog, "exec", return_value=1):
            tree.fx.edit(1, add=ROTATE)
            tree.fx.edit(1, add=BLUR)
        def order():
            return [v[0] for _, v in stack(w.items.item(1))]
        self.assertEqual(order(), [INVERT, ROTATE, BLUR])
        key(Qt.Key_Up)
        self.assertEqual(order(), [INVERT, BLUR, ROTATE])
        leaf = tree.leaves[1]
        self.assertTrue(tree.fx.drop(leaf.child(3), leaf.child(1), False))
        self.assertEqual(order(), [ROTATE, INVERT, BLUR])
        key(Qt.Key_X)
        self.assertEqual(order(), [INVERT, BLUR])
        tree.setCurrentItem(tree.leaves[1].child(0))
        key(Qt.Key_V)
        self.assertEqual(entries_for(w.items.item(1), 0)[0][1][0], ROTATE)
        key(Qt.Key_D)
        self.assertEqual(len(entries_for(w.items.item(1), 0)), 2)
        key(Qt.Key_Delete, Qt.NoModifier)
        self.assertEqual(len(entries_for(w.items.item(1), 0)), 1)
        key(Qt.Key_C)
        tree.setCurrentItem(tree.leaves[2])
        key(Qt.Key_V)
        self.assertEqual(stack(w.items.item(2))[-1][1][0], ROTATE)
        data = w.project_data()
        validate(data)
        archive = self.folder / "FX.spinshow"
        write_package(archive, data, w.library)
        self.assertEqual(load_saved(archive, w.library)["clip_data"],data["clip_data"])
        video = build(w.sequence(), False, self.folder / "test.mp4")
        self.assertTrue(Path(video).is_file())
        QApplication.clipboard().clear()

    def test_double_click_edit(self):
        from motion import defaults, ROTATE
        from layer_filters import BLUR
        from motion_dialog import MotionDialog
        from layers import TIMING, save_groups, rows
        from effect_tree import save_stack
        from preview_tree import CHAIN

        w = self.w
        tree = w.tree
        path = self.folder / "graphic.png"
        Image.new("RGB",(80,80),"green").save(path)
        w.insert([str(path)])
        item = w.items.currentItem()
        item.setData(CHAIN,[["s","Nested"]])
        stack = [["",list(defaults(k))] for k in (ROTATE,BLUR)]
        save_groups(item,[dict(name="Team",members=[0,1],stack=stack)])
        save_stack(item,stack)
        w.layers.write([[str(path),[0,.32,x,0,0,0,0,*defaults(ROTATE),*defaults(BLUR)],None]
                        for x in (-110,110)],0)
        wait(300)
        leaf = tree.leaves[0]
        group = leaf.group_nodes[-2]
        layer = leaf.layer_nodes[0]
        def click(node):
            tree.scrollToItem(node)
            wait()
            pt = tree.visualItemRect(node).center()
            self.assertIs(tree.itemAt(pt),node)
            QTest.mouseClick(tree.viewport(),Qt.LeftButton,pos=pt)
            QTest.mouseDClick(tree.viewport(),Qt.LeftButton,pos=pt)
            QTest.mouseRelease(tree.viewport(),Qt.LeftButton,pos=pt)
        visits = []
        def edit(d):
            visits.append((d.windowTitle(),d.stack_list.currentRow(),len(d.timing_fields)))
            d.shutdown()
            return 0
        with patch.object(MotionDialog,"exec",edit):
            for node in [layer.child(1),group.child(group.fx_offset+1),
                         leaf.child(leaf.layer_count+1),group,layer,leaf]:
                click(node)
            self.assertEqual([v[1] for v in visits],[1,1,1,-1,0,0])
            self.assertEqual([v[2] for v in visits],[0,0,0,0,4,4])
            self.assertIn("Team",visits[1][0])
            self.assertIn("Team",visits[3][0])
            wait(250)
            pt = w.view.polygons[0].boundingRect().center().toPoint()
            QTest.mouseDClick(w.view,Qt.LeftButton,pos=pt)
            self.assertIn("Team",visits[-1][0])
        original = rows(item)
        def change(d):
            d.timing_fields[0].setValue(7)
            d.shutdown()
            return 1
        with patch.object(MotionDialog,"exec",change):
            QTest.mouseDClick(w.strip,Qt.LeftButton,pos=w.strip.rect().center())
        self.assertEqual(item.data(TIMING)[0],7)
        self.assertEqual(rows(item),original)
        with patch.object(w,"show_settings") as show:
            click(tree.groups[0])
            show.assert_called_once()
        click(tree.groups[1])
        self.assertEqual(tree.state(),tree.State.EditingState)
        QTest.keyClick(QApplication.focusWidget(),Qt.Key_Escape)

    def test_inline_names(self):
        from motion import defaults, ROTATE
        from layer_filters import BLUR
        from preview_tree import CHAIN
        from layers import effect_names
        from packages import load_saved, write_package, validate
        from PySide6.QtWidgets import QLineEdit

        w = self.w
        tree = w.tree
        file = self.folder / "image.png"
        Image.new("RGB", (80, 80), "blue").save(file)
        w.insert([str(file), str(file)])
        for i in range(2):
            w.items.item(i).setData(CHAIN, [["a", "Part"], ["b", "Child"]])
        w.items.setCurrentRow(0)
        tail = [0, 1, 0, 0, 0, 0, 0, *defaults(BLUR), *defaults(ROTATE)]
        w.layers.write([[str(file), tail, None]], 0)
        wait(180)

        def rename(node, name, menu=False):
            tree.scrollToItem(node)
            wait()
            pos = tree.visualItemRect(node).topLeft() + QPointF(30, 8).toPoint()
            if menu:
                def run():
                    m = QApplication.activePopupWidget()
                    actions = {a.text(): a for a in m.actions()}
                    m.close()
                    if "Rename" in actions:
                        actions["Rename"].trigger()

                QTimer.singleShot(10, run)
                tree.menu(pos)
            else:
                QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=pos)
                self.assertNotEqual(tree.state(), tree.State.EditingState)
                QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=pos)
            wait(30 if menu else QApplication.doubleClickInterval() + 80)
            field = next((f for f in tree.findChildren(QLineEdit) if f.isVisible()), None)
            self.assertIsNotNone(field, name)
            field.setText(name)
            QTest.keyClick(field, Qt.Key_Return)
            wait()

        rename(tree.groups[0], "Main show")
        rename(tree.groups[1], "Part two", True)
        rename(tree.groups[2], "Segment")
        rename(tree.leaves[0], "Opening")
        rename(tree.leaves[1], "Ending", True)
        rename(tree.leaves[0].child(0).child(0), "Soft edges", True)
        rename(tree.leaves[0].child(0).child(1), "Turn")
        w.layers.change_animation(-1)
        data = w.project_data()
        self.assertEqual(data["name"], "Main show")
        self.assertEqual(data["chains"], [[["a", "Part two"], ["b", "Segment"]]] * 2)
        self.assertEqual(data["clip_data"], [{"clip":"Opening", "effects":[["Turn","Soft edges"]]}, {"clip":"Ending"}])
        validate(data)
        archive = self.folder / "Main.spinshow"
        write_package(archive, data, w.library)
        w.restore_timeline(load_saved(archive, w.library), 0)
        self.assertEqual(effect_names(w.items.item(0)), [["Turn", "Soft edges"]])
        self.assertEqual(tree.leaves[0].text(0), "1  Opening")
        self.assertEqual(tree.leaves[0].child(0).child(1).text(0), "Soft edges")

    def test_layer_stacking_menu(self):
        from layers import layer_names, set_names, rows

        w = self.w
        stack = []
        for i, color in enumerate(("red", "blue", "green", "yellow")):
            path = self.folder / (color + ".png")
            Image.new("RGB", (60, 60), color).save(path)
            stack.append([str(path), [0, 0.2 + i / 10], None])
        w.insert([stack[0][0]])
        w.layers.write(stack, 2)
        item = w.items.currentItem()
        set_names(item, list("ABCD"))
        wait(180)

        def choose(label, expected, canvas=False):
            actions = {}

            def run():
                menu = QApplication.activePopupWidget()
                actions.update({a.text(): a for a in menu.actions()})
                menu.close()
                if label in actions:
                    actions[label].trigger()

            QTimer.singleShot(10, run)
            if canvas:
                w.clip_menu(w.view, w.view.rect().center())
            else:
                tree = w.tree
                tree.menu(tree.visualItemRect(tree.currentItem()).center())
            self.assertIn(label, actions)
            self.assertTrue(actions[label].isEnabled())
            wait(100)
            self.assertEqual(layer_names(item), list(expected))
            self.assertEqual(rows(item), [stack["ABCD".index(c)] for c in expected])

        choose("Move back", "ACBD")
        choose("Move forward", "ABCD", True)
        choose("Move to back", "CABD")
        self.assertFalse(w.layers.stack_order(-1, False))
        choose("Move to front", "ABDC")
        self.assertFalse(w.layers.stack_order(1, True))
        w.layers.select_many({0, 2}, 2)
        choose("Move to back", "ADBC")
        self.assertEqual(w.layers.multiple, {0, 1})
        choose("Move to front", "BCAD", True)
        self.assertEqual(w.layers.multiple, {2, 3})
        w.keys.history(False)
        wait()
        self.assertEqual(layer_names(w.items.currentItem()), list("ADBC"))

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

    def test_live_timeline_tab(self):
        w = self.w
        self.assertFalse(w.live_timeline.isVisible())
        self.assertTrue(w.strip.isVisible())
        live = w.docks.pages["Live"]
        w.tabs.setCurrentWidget(live)
        self.assertTrue(w.live_timeline.isVisible())
        w.tabs.setCurrentWidget(w.layers.page)
        self.assertFalse(w.live_timeline.isVisible())
        w.docks.dock("Live", 1)
        self.assertTrue(w.live_timeline.isVisible())
        w.docks.dock("History", 1)
        self.assertFalse(w.live_timeline.isVisible())
        w.docks.groups[1].setCurrentWidget(live)
        self.assertTrue(w.live_timeline.isVisible())

    def test_multiclip_merge(self):
        from layers import rows
        from merge_clips import MergeDialog
        from PySide6.QtCore import QPoint

        w = self.w
        files = []
        for c in ("red", "green", "blue", "black"):
            path = self.folder / (c + ".png")
            Image.new("RGB", (64, 64), c).save(path)
            files.append(str(path))
        w.insert(files)
        wait(200)
        before = w.project_data()

        def click(i, mod):
            b = w.strip.bounds()
            QTest.mouseClick(
                w.strip, Qt.LeftButton, mod, QPoint(int((b[i] + b[i + 1]) / 2), 34)
            )

        click(2, Qt.ControlModifier)
        self.assertEqual(w.strip.numbers, {0: 1, 2: 2})
        click(1, Qt.ControlModifier)
        self.assertEqual(w.strip.numbers, {0: 1, 1: 2, 2: 3})
        self.assertTrue(w.merge_button.isEnabled())
        with patch.object(MergeDialog, "exec", return_value=0):
            w.merge_button.click()
        self.assertEqual(w.project_data(), before)

        def reorder_and_accept(dialog):
            self.assertEqual(dialog.front_to_back(), [0, 1, 2])
            self.assertTrue(
                dialog.order.model().moveRow(
                    dialog.order.rootIndex(), 0, dialog.order.rootIndex(), 3
                )
            )
            self.assertTrue(dialog.order.item(2).text().startswith("1 "))
            self.assertEqual(dialog.front_to_back(), [1, 2, 0])
            return 1

        with patch.object(MergeDialog, "exec", reorder_and_accept):
            w.merge_button.click()
        wait()
        self.assertEqual(w.items.count(), 2)
        self.assertEqual(
            [r[0] for r in rows(w.items.currentItem())], [files[0], files[2], files[1]]
        )
        self.assertFalse(w.strip.numbers)
        self.assertEqual(w.keys.current.label, "Merge clips")
        w.keys.history(False)
        wait()
        self.assertEqual(w.project_data(), before)
        w.tree.setCurrentItem(w.tree.leaves[0])
        for i, mod in ((0, Qt.NoModifier), (3, Qt.ShiftModifier)):
            pos = w.tree.visualItemRect(w.tree.leaves[i]).center()
            QTest.mouseClick(w.tree.viewport(), Qt.LeftButton, mod, pos)
        self.assertEqual(w.strip.numbers, {0: 1, 1: 2, 2: 3, 3: 4})

    def test_merge_gesture(self):
        from PySide6.QtCore import QPoint
        from layers import rows, layer_names

        w = self.w
        files = []
        for c in ("red", "green", "blue"):
            path = self.folder / (c + ".png")
            Image.new("RGB", (64, 64), c).save(path)
            files.append(str(path))
        w.insert(files[:2])
        w.layers.append(files[2:])
        w.layers.rename(1, "Top")
        w.items.item(1).setData(Qt.UserRole + 1, [9, 1, 2, 0])
        w.sync()
        wait(200)
        original = w.project_data()
        s = w.strip

        def point(i):
            b = s.bounds()
            return QPoint(int((b[i] + b[i + 1]) / 2), 35)

        def lift():
            QTest.mousePress(s, Qt.LeftButton, pos=point(0))
            QTest.mouseMove(s, QPoint(point(0).x(), -12))
            self.assertEqual(s.action, "merge")

        lift()
        QTest.mouseRelease(s, Qt.LeftButton, pos=QPoint(10, -40))
        self.assertEqual(w.project_data(), original)
        lift()
        QTest.mouseMove(s, point(1))
        self.assertEqual(s.merge_target, 1)
        QTest.mouseRelease(s, Qt.LeftButton, pos=point(1))
        wait(180)
        self.assertEqual(w.items.count(), 1)
        base = w.items.currentItem()
        self.assertEqual([r[0] for r in rows(base)], [files[1], files[0], files[2]])
        self.assertEqual(layer_names(base), ["", "", "Top"])
        self.assertEqual(w.layers.index, 2)
        self.assertEqual(w.tree.currentItem().text(0), "Top")
        self.assertEqual(s.total, 9)
        self.assertEqual(w.timing[0].value(), 9)
        self.assertEqual(base.data(Qt.UserRole + 1), [9, 1, 2, 0])
        w.keys.history(False)
        wait()
        self.assertEqual(w.project_data(), original)
        self.assertTrue(w.tree.merge(1, 0))
        self.assertEqual([r[0] for r in rows(w.items.currentItem())],[files[0],files[2],files[1]])

    def test_show_header_and_counts(self):
        from motion import defaults, ROTATE
        from layer_filters import BLUR

        w = self.w
        self.assertEqual(w.tabs.tabText(0), "Show")
        self.assertEqual(w.tree.topLevelItemCount(), 1)
        self.assertEqual(w.show_heading.text(), "Untitled show")
        self.assertEqual(w.tree.topLevelItem(0).text(2), "0 clips")
        w.title.setText("Main")
        self.assertEqual(w.show_heading.text(), "Main")
        self.assertEqual(w.tree.topLevelItem(0).text(0), "Main")
        file = self.folder / "example.png"
        Image.new("RGB", (64, 64), "red").save(file)
        w.insert([str(file)])
        self.assertEqual(w.tree.groups[0].text(2), "1 clip")
        tail = [0, 1, 0, 0, 0, 0, 0, *defaults(BLUR), *defaults(ROTATE)]
        w.layers.write([[str(file), tail, None], [str(file), [], None]], 0)
        leaf = w.tree.leaves[0]
        self.assertEqual(leaf.text(2), "2 layers · 2 FX")
        self.assertEqual(leaf.child(1).text(2), "2 FX")
        self.assertEqual(leaf.child(1).toolTip(2), "1 effect • 1 animation")
        self.assertEqual(leaf.child(0).text(2), "0 FX")
        w.layers.select(0, 1)
        w.layers.minus.click()
        self.assertEqual(w.tree.leaves[0].text(2), "2 layers · 1 FX")
        self.assertEqual(w.show_heading.text(), "Main")
        old = [[name for name in w.docks.pages if name != "Show"], ["Preview", "Layers"]]
        w.docks.restore({"sides": old})
        self.assertIs(w.docks.groups[1].currentWidget(), w.layers.page)

    def test_tabs(self):
        w = self.w
        tabs, other = w.docks.groups
        self.assertEqual(tabs.count(), 5)

        def drag(group, name, target):
            bar = group.tabBar()
            start = bar.tabRect(group.indexOf(w.docks.pages[name])).center()
            end = bar.mapFrom(w, w.docks.targets()[target].center())
            QTest.mousePress(bar, Qt.LeftButton, pos=start)
            QTest.mouseMove(bar, end)
            self.assertTrue(w.docks.dragging)
            QTest.mouseRelease(bar, Qt.LeftButton, pos=end)
            wait()

        drag(tabs, "Show", 1)
        self.assertIs(other.currentWidget(), w.layers.page)
        saved = json.loads(w.docks.path.read_text())
        drag(other, "Show", 0)
        self.assertFalse(w.docks.panels[1].isVisible())
        w.docks.restore(saved)
        self.assertIs(other.currentWidget(), w.layers.page)
        w.docks.dock("Live", 1)
        self.assertTrue(w.docks.pages["Live"].isAncestorOf(w.load_playlist))
        self.assertTrue(w.layers.page.isAncestorOf(w.copy_up))
        self.assertTrue(w.load_playlist.isVisible())
        self.assertFalse(w.copy_up.isVisible())
        while tabs.count():
            w.docks.dock(tabs.tabText(0), 1)
        other.setCurrentWidget(w.layers.page)
        self.assertTrue(w.copy_up.isVisible())
        self.assertFalse(w.load_playlist.isVisible())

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

    def test_preview_tree_chains(self):
        from packages import write_package, load_saved
        from PySide6.QtCore import QPoint
        from preview_tree import branch

        w = self.w
        files = []
        for color in ("red", "green", "blue"):
            file = self.folder / (color + ".png")
            Image.new("RGB", (40, 40), color).save(file)
            files.append(str(file))
        doc = dict(
            name="Intro",
            fit=0,
            padding="#ff5500",
            items=[[files[1], [4, 0, 0, 1], None], [files[2], [7, 1, 0, 0], None]],
        )
        path = self.folder / "Intro.spinshow"
        write_package(path, doc, w.library)
        w.title.setText("Evening")
        w.insert(files[:1])
        w.drop_show(1, [str(path)])
        wait(250)
        t, s = w.tree, w.strip
        self.assertEqual(len(s.items), 3)
        self.assertEqual(s.total, 25)
        self.assertEqual(t.groups[1].text(1), "10 s")
        self.assertEqual(t.groups[1].text(2), "2 clips")
        self.assertEqual(t.groups[0].text(2), "3 clips")
        self.assertEqual(t.leaves[1].parent().text(0), "Intro")
        self.assertNotEqual(s.bands[0].tint, s.bands[1].tint)
        self.assertEqual(w.color(), "#ff5500")
        before = w.project_data()
        at = QPoint(int(s.bounds()[1]) + 14, 6)
        QTest.mouseClick(s, Qt.LeftButton, pos=at)
        wait()
        self.assertFalse(t.groups[1].isExpanded())
        self.assertEqual(s.visible_slots, [0, 1])
        self.assertEqual(w.project_data(), before)
        self.assertEqual(s.total, 25)
        w.items.setCurrentRow(2)
        wait()
        self.assertEqual(s.visible_slots, [0, 1])
        s.track(20, False)
        self.assertAlmostEqual(
            s.playhead_x(), (s.bounds()[1] + s.bounds()[3]) / 2, delta=1
        )
        at = QPoint(int(s.bounds()[1]) + 14, 6)
        QTest.mouseClick(s, Qt.LeftButton, pos=at)
        self.assertEqual(s.visible_slots, [0, 1, 2])
        t.move_branch(t.groups[1], 0, [])
        wait()
        self.assertEqual(
            [Path(row[0]).name for row in w.sequence()],
            ["green.png", "blue.png", "red.png"],
        )
        self.assertEqual(t.groups[1].start, 0)
        t.setCurrentItem(t.groups[1])
        with patch.object(
            QFileDialog, "getOpenFileNames", return_value=(files[:1], "")
        ):
            t.add_clip()
        self.assertEqual(t.groups[1].end, 3)
        self.assertTrue(branch(w.items.item(2)))
        t.chain_show(str(path))
        wait()
        self.assertNotEqual(t.groups[1].path, t.groups[2].path)
        combined = self.folder / "Evening.spinshow"
        write_package(combined, w.project_data(), w.library)
        loaded = load_saved(combined, w.library)
        w.restore_timeline(loaded, 1)
        self.assertEqual(len(t.groups), 3)
        self.assertEqual(w.project_data()["chains"], loaded["chains"])
        wait()
        t.setCurrentItem(t.groups[1])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            t.remove_selected()
        self.assertEqual(w.items.count(), 6)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            t.remove_selected()
        wait()
        self.assertEqual(w.items.count(), 3)
        w.keys.history(False)
        wait()
        self.assertEqual(w.items.count(), 6)
        self.assertEqual(len(t.groups), 3)
        t.chain_show(str(combined))
        self.assertEqual(len(t.groups), 6)
        self.assertEqual(len(t.groups[-1].path), 2)
        self.assertEqual(t.topLevelItemCount(), 1)
        self.assertEqual(t.groups[0].text(2), "12 clips")
        self.assertEqual(t.groups[3].text(2), "6 clips")
        self.assertEqual(len(load_saved(path, w.library)["items"]), 2)

    def test_drag_image_body(self):
        from layers import rows
        from PySide6.QtCore import QPoint
        w = self.w
        files = []
        for color in ("red","green","blue"):
            path = self.folder / (color+".png")
            Image.new("RGB",(100,100),color).save(path)
            files.append(str(path))
        w.insert(files[:2])
        w.layers.write([[files[0],[],None],[files[2],[0,0.5],None]],-1)
        w.items.setCurrentRow(1)
        wait(250)
        view = w.view
        def drag(start, delta):
            QTest.mousePress(view, Qt.LeftButton, pos=start)
            self.assertIsNotNone(view.drag)
            QTest.mouseMove(view, start+delta)
            QTest.mouseRelease(view, Qt.LeftButton, pos=start+delta)
            wait(100)
        drag(view.rect().center()+QPoint(30,30), QPoint(83,82))
        self.assertGreater(rows(w.items.currentItem())[0][1][2], 50)
        w.items.setCurrentRow(0)
        wait(250)
        drag(view.rect().center()+QPoint(27,24), QPoint(-92,55))
        stack = rows(w.items.currentItem())
        self.assertEqual(stack[0][1],[])
        self.assertLess(stack[1][1][2],-50)
        center = next(pt for pt,kind in view.controls if kind=="Move").toPoint()
        drag(center, QPoint(65,45))
        self.assertGreater(rows(w.items.currentItem())[1][1][2],stack[1][1][2])
        w.layers.select_all()
        from layers import CLIP_DATA
        before = rows(w.items.currentItem())
        drag(view.rect().center(),QPoint(65,50))
        self.assertEqual(w.layers.multiple,{0,1})
        self.assertGreater(w.items.currentItem().data(CLIP_DATA)["pose"][1], 25)
        self.assertEqual(rows(w.items.currentItem()), before)
        w.keys.history(False)
        self.assertEqual(rows(w.items.currentItem())[0][1],[])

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

    def test_subset_handles(self):
        from layers import rows
        from motion import defaults, ROTATE
        from packages import validate
        from PySide6.QtCore import QPoint
        w = self.w
        path = self.folder / "tile.png"
        Image.new("RGB", (64,64), "red").save(path)
        w.insert([str(path)])
        stack = [[str(path),[0,.24,x,0,0,0,0,*defaults(ROTATE)],None] for x in (-100,100,240)]
        w.layers.write(stack,0)
        wait(250)
        v = w.view
        w.tree.setCurrentItem(w.tree.leaves[0])
        self.assertTrue(v.whole)
        self.assertEqual(len(v.controls),11)
        w.layers.select_many({0,1},1)
        self.assertFalse(v.whole)
        self.assertEqual(len(v.controls),11)
        self.assertEqual(v.box.width(),308)
        self.assertEqual(v.box.height(),108)
        def drag(kind, delta):
            start = next(pt.toPoint() for pt, label in v.controls if label == kind)
            QTest.mousePress(v, Qt.LeftButton, pos=start)
            self.assertEqual(v.drag[0], kind)
            QTest.mouseMove(v, start+delta)
            QTest.mouseRelease(v, Qt.LeftButton, pos=start+delta)
            wait(75)
            self.assertEqual(w.layers.multiple,{0,1})
            self.assertEqual(len(v.controls), 11)
            changed = rows(w.items.currentItem())
            self.assertEqual(changed[2],stack[2])
            for i in (0,1):
                self.assertEqual(changed[i][1][7:], stack[i][1][7:])
            return [row[1] for row in changed]
        moved = drag("Move",QPoint(0,65))
        self.assertGreater(moved[0][3],50)
        self.assertEqual(moved[0][3],moved[1][3])
        scaled = drag("Scale",QPoint(-32,-18))
        self.assertGreater(scaled[0][1],.24)
        self.assertEqual(scaled[0][1], scaled[1][1])
        self.assertGreater(scaled[1][2]-scaled[0][2],200)
        v.apply_angle(90)
        rotated = rows(w.items.currentItem())
        self.assertAlmostEqual(rotated[0][1][2],rotated[1][1][2])
        self.assertAlmostEqual(rotated[0][1][6],90)
        self.assertEqual(rotated[2],stack[2])
        skewed = drag("Horizontal skew",QPoint(0,15))
        self.assertNotEqual(skewed[1][4],0)
        self.assertEqual(skewed[0][4], skewed[1][4])
        validate(w.project_data())
        w.keys.history(False)
        wait(210)
        self.assertEqual(rows(w.items.currentItem()),rotated)

    def test_group_and_flatten(self):
        from motion import defaults, ROTATE
        from layer_filters import BLUR
        from layers import rows, CLIP_DATA
        from PySide6.QtCore import QPoint
        from packages import validate, load_saved
        from scrub import render_frame
        from timeline import plan

        w = self.w
        paths = []
        for color in ("red", "blue"):
            f = self.folder / (color+".png")
            Image.new("RGB",(66,66),color).save(f)
            paths.append(str(f))
        w.show_timing = [1.1,0.1,0.2,0.15]
        w.insert([paths[0]])
        wait(180)
        stack = [[paths[0],[0,.2,-90,0,0,0,0,*defaults(ROTATE)],None],
                 [paths[1],[0,.2,90,0,0,0,0],None]]
        w.layers.write(stack,1)
        wait(220)
        view = w.view
        QTest.keyClick(view,Qt.Key_A,Qt.ShiftModifier)
        self.assertTrue(view.whole)
        self.assertEqual(len(view.controls),11)
        start = next(pt.toPoint() for pt,k in view.controls if k=="Move")
        end = start+QPoint(0,90)
        QTest.mousePress(view,Qt.LeftButton,pos=start)
        QTest.mouseMove(view,end)
        QTest.mouseRelease(view,Qt.LeftButton,pos=end)
        wait(120)
        self.assertTrue(view.whole)
        self.assertEqual(rows(w.items.currentItem()),stack)
        data = w.items.currentItem().data(CLIP_DATA)
        self.assertGreater(data["pose"][2],60)
        QTest.keyClick(view,Qt.Key_Escape)
        self.assertFalse(view.whole)
        w.keys.history(False)
        self.assertNotIn("clip_data",w.project_data())
        w.keys.history(True)
        wait(280)
        self.assertEqual(w.project_data()["clip_data"][0],data)
        w.tree.fx.write(0,-1,[["Soft",list(defaults(BLUR))]],0)
        wait(420)
        before = w.project_data()
        validate(before)
        seq = w.sequence()
        frame = render_frame(seq, plan(seq)[0], 0.25, True, "black")
        self.assertGreater(frame.pixelColor(426,336+round(data["pose"][2])).blue(),180)
        def done():
            for _ in range(100):
                wait(60)
                if not w.busy and not w.tree.saved.rendering:
                    break
        with patch("timeline.build",side_effect=ValueError("No space")):
            w.tree.saved.flatten(w.tree.leaves[0])
            done()
            self.assertEqual(w.project_data(),before)
        w.tree.saved.flatten(w.tree.leaves[0])
        done()
        after = w.project_data()
        self.assertEqual(len(rows(w.items.currentItem())),1,w.status.text())
        video=Path(after["items"][0][0])
        self.assertTrue(video.exists())
        self.assertEqual(video.suffix,".mp4")
        self.assertEqual(after["items"][0][1][:4],before["items"][0][1][:4])
        for local in (False,True):
            w.keys.history(False,clip=local)
            wait(300)
            self.assertEqual(w.project_data(),before)
            w.keys.history(True,clip=local)
            wait(300)
            self.assertEqual(w.project_data(),after)
        out=self.folder / "flattened.spinshow"
        w.save_project(out)
        self.assertTrue(Path(load_saved(out,w.library)["items"][0][0]).is_file())

    def test_rotation_pivots(self):
        from PySide6.QtCore import QRectF
        from layers import rows

        w = self.w
        file = self.folder / "pivot.png"
        Image.new("RGB", (80,80), "green").save(file)
        w.insert([str(file)])
        view = w.view
        wait(220)
        for shift in (True,False):
            w.layers.write([[str(file),[0,.4,110,35,0,0,0],None]],0)
            wait(180)
            start = next(pt for pt,k in view.controls if k=="Rotate")
            pivot = QRectF(view.rect()).center()
            if shift:
                pivot += QPointF(110,35)*view.factor
            delta = start-pivot
            end = pivot + QPointF(-delta.y(),delta.x())
            QTest.mousePress(view,Qt.LeftButton,Qt.ShiftModifier if shift else Qt.NoModifier,start.toPoint())
            QTest.mouseMove(view,end.toPoint())
            self.assertEqual(view.values[5],90)
            center, radius = view.rotation_ring()
            self.assertAlmostEqual(center.y(),pivot.y(),delta=1)
            marker = (center + QPointF(radius-8,0)).toPoint()
            self.assertEqual(view.pixmap().toImage().pixelColor(marker).name(), "#ffc477")
            self.assertEqual(view.pointer_step(center+QPointF(radius+3,0)),5)
            self.assertEqual(view.pointer_step(center+QPointF(radius-2,0)),15)
            self.assertEqual(view.pointer_step(center),45)
            if shift:
                self.assertLess(view.angle_rect.center().x()-pivot.x(),view.display_radius-40)
            self.assertEqual(view.values[1:3],(110,35) if shift else (-35,110))
            if not shift:
                QTest.keyPress(view, Qt.Key_Shift)
                self.assertTrue(view.image_pivot)
                QTest.keyRelease(view, Qt.Key_Shift)
                self.assertFalse(view.image_pivot)
            QTest.mouseRelease(view,Qt.LeftButton,pos=end.toPoint())
            self.assertEqual(rows(w.items.currentItem())[0][1][2:4],list(view.values[1:3]))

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

    def test_zoom_fits_all_layers_independent_of_selection(self):
        w = self.w
        image = self.folder / "zoom.png"
        Image.new("RGB", (100, 100), "green").save(image)
        w.insert([str(image)])
        w.layers.write(
            [
                [str(image), [0, 0.35], None],
                [str(image), [0, 1.6, 0, 32, 0, 0, 12], None],
                [str(image), [0, 0.6], None],
            ],
            1,
        )
        wait(300)
        fit = w.view.preview_side()
        self.assertLess(fit, min(w.view.width(), w.view.height()) - 12)
        for i in (0, 2, -1, 1):
            w.layers.select(i)
            self.assertEqual(w.view.preview_side(), fit)
        w.layers.select_many({0, 2}, 0)
        self.assertEqual(w.view.preview_side(), fit)
        w.layers.select_all()
        self.assertEqual(w.view.preview_side(), fit)
        w.layers.select(1)
        w.layers.reset_pose(False)
        wait(220)
        self.assertGreater(w.view.preview_side(), fit)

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

    def test_publish_connects_before_confirmation(self):
        w = self.w
        path = self.folder / "art.png"
        Image.new("RGB", (40,40), "red").save(path)
        w.insert([str(path)])
        w.title.setText("Original")
        entries = [("Live", b"12345678", 10)]
        session = network.ManualSession()
        session.stdout = io.StringIO("ready\n")
        with (patch("studio.WINDOWS", False),
              patch("studio.subprocess.Popen", return_value=session) as launch,
              patch("studio.select.select", return_value=([session.stdout], [], [])),
              patch("studio.playlist", return_value=(entries, (1, 1))) as playlist,
              patch("studio.live_backup", return_value=(None, None, 0)),
              patch.object(w, "start_monitor"),
              patch.object(w, "confirm_removal", return_value=False) as confirm,
              patch("studio.publish_show") as send):
            w.copy_up.click()
            self.assertTrue(w.connecting)
            self.assertFalse(w.copy_up.isEnabled())
            self.assertFalse(w.selector.isEnabled())
            w.publish()
            w.title.setText("Changed while connecting")
            for _ in range(80):
                if confirm.called:
                    break
                wait(25)
            launch.assert_called_once()
            self.assertIn(w.profile["wifi"], launch.call_args.args[0])
            playlist.assert_called_once()
            self.assertEqual(confirm.call_args.args[2], "Original")
            send.assert_not_called()
            self.assertIsNone(w.pending_publish)
            self.assertTrue(w.copy_up.isEnabled())
            self.assertTrue(w.connected)

    def test_failed_publish_connection_does_not_resume(self):
        w = self.w
        session = network.ManualSession()
        session.stdout = io.StringIO("Display not visible\n")
        session.poll = Mock(return_value=1)
        with (patch("studio.WINDOWS", False),
              patch("studio.subprocess.Popen", return_value=session) as launch,
              patch("studio.select.select", return_value=([session.stdout], [], [])),
              patch("studio.playlist") as playlist, patch("studio.publish_show") as send):
            w.publish()
            launch.assert_not_called()
            w.publish("Saved.spinshow")
            wait(250)
            self.assertIsNone(w.pending_publish)
            self.assertIsNone(w.publish_stage)
            self.assertTrue(w.copy_up.isEnabled())
            self.assertIn("Display not visible", w.status.text())
            playlist.assert_not_called()
            send.assert_not_called()

    def test_publish_reuses_connection_and_retries_lost_wifi_once(self):
        from display import WifiDisconnected
        w = self.w
        w.guard = network.ManualSession()
        w.connecting = True
        project = dict(w.project_data(), name="Library")
        with (patch.object(w, "connect_fan") as connect,
              patch("studio.load_saved", return_value=project),
              patch("studio.playlist", return_value=([], None)) as playlist,
              patch.object(w, "review_publish") as review):
            w.publish("Saved.spinshow")
            self.assertIsNotNone(w.pending_publish)
            w.connecting = False
            w.refresh()
            wait(150)
            connect.assert_not_called()
            self.assertEqual(review.call_args.args[1]["name"], "Library")
            review.reset_mock()
            playlist.side_effect = WifiDisconnected("Wi-Fi disconnected")
            def manual_connect():
                w.guard = network.ManualSession()
                w.refresh()
            connect.side_effect = manual_connect
            w.publish("Saved.spinshow")
            wait(250)
            connect.assert_called_once()
            self.assertEqual(playlist.call_count, 3)
            self.assertIsNone(w.pending_publish)
            self.assertIsNone(w.publish_stage)
            review.assert_not_called()

    def test_show_publish_ignores_selection(self):
        from preview_tree import CHAIN
        w = self.w
        paths = []
        for color in ("red", "green", "blue"):
            path = self.folder / (color + ".png")
            Image.new("RGB", (80, 60), color).save(path)
            paths.append(str(path))
        w.title.setText("Full program")
        w.show_timing = [2, 0, 0, 0]
        w.insert(paths)
        for i in (1, 2):
            w.items.item(i).setData(CHAIN, [["nested", "Nested"]])
        w.sync()
        wait(180)
        w.guard = Mock()
        w.guard.poll.return_value = None
        w.connected = True
        entries = [("A", b"12345678", 10)]
        self.assertIn("entire show", w.copy_up.toolTip())
        for node, expected in [(w.tree.leaves[1], (1, 2)), (w.tree.groups[1], (1, 3))]:
            w.tree.setCurrentItem(node)
            self.assertEqual(w.preview_range(), expected)
            with (patch.object(w, "online") as online,
                  patch.object(w, "confirm_removal", return_value=True) as confirm,
                  patch("studio.publish_show") as send):
                w.copy_up.click()
                with patch("studio.playlist", return_value=(entries, (1,1))):
                    online.call_args.args[1](online.call_args.args[0]())
                self.assertEqual(confirm.call_args.args[2:], ("Full program", 6, 3))
                online.call_args.args[0]()
                project, items = send.call_args.args[1:3]
                self.assertEqual(project["name"], "Full program")
                self.assertEqual([item[0] for item in items], paths)
                w.sending = False
                w.lock_editing(False)

    def test_publish_from_library(self):
        from packages import write_package
        w = self.w
        image = self.folder / "red.png"
        Image.new("RGB", (80, 60), "red").save(image)
        w.title.setText("Editable draft")
        w.insert([str(image)])
        wait(180)
        original = w.project_data()
        path = w.shows / "Saved.spinshow"
        doc = dict(name="Saved", fit=1, padding="#123456",
                   items=[[str(image), [n, 0, 0, 0], None] for n in (2, 3)])
        write_package(path, doc, w.library)
        lib = w.show_library
        w.tabs.setCurrentWidget(lib)
        wait()
        self.assertFalse(lib.publish_button.isEnabled())
        lib.search.setText("Saved")
        lib.refresh(path)
        self.assertTrue(lib.publish_button.isEnabled())
        lib.list.clearSelection()
        w.lock_editing(True)
        w.lock_editing(False)
        self.assertFalse(lib.publish_button.isEnabled())
        lib.refresh(path)
        lib.search.setText("unmatched name")
        self.assertFalse(lib.publish_button.isEnabled())
        lib.search.clear()
        lib.refresh(path)
        self.assertTrue(lib.publish_button.isEnabled())
        w.guard = Mock()
        w.guard.poll.return_value = None
        w.connected = True
        entries = [("A", b"12345678", 10)]
        with (patch.object(w, "online") as online,
              patch.object(w, "confirm_removal", return_value=False) as confirm,
              patch("studio.publish_show") as send):
            lib.publish_button.click()
            check = online.call_args.args[1]
            with patch("studio.playlist", return_value=(entries, (1,1))):
                prepared = online.call_args.args[0]()
            check(prepared)
            self.assertEqual(confirm.call_args.args[2:], ("Saved", 5, 2))
            self.assertEqual(online.call_count, 1)
            self.assertEqual(w.project_data(), original)
            confirm.return_value = True
            check(prepared)
            self.assertEqual(online.call_count, 2)
            online.call_args.args[0]()
            project, items = send.call_args.args[1:3]
            self.assertEqual(project["name"], "Saved")
            self.assertEqual(project["padding"], "#123456")
            self.assertEqual([row[1] for row in items], [2, 3])
            self.assertEqual(w.project_data(), original)
            w.sending = False
            w.lock_editing(False)

    def test_background_publish_snapshot(self):
        from threading import Event, get_ident
        from layers import TIMING
        from packages import load_saved
        w = self.w
        image = self.folder / "preview.png"
        Image.new("RGB",(60,60),"blue").save(image)
        w.title.setText("Approved")
        w.show_timing = [2,0,0,0]
        w.insert([str(image)])
        wait(240)
        w.connected = True
        w.guard = Mock()
        w.guard.poll.return_value = None
        checked, checking, uploading, finish = (Event() for _ in range(4))
        entries = [("Old",b"12345678",4)]
        sent = {}
        threads = []

        def inspect():
            threads.append(get_ident())
            checking.set()
            checked.wait(6)
            return entries, (1,1)

        def send(library, project, items, *args, progress, **kwargs):
            threads.append(get_ident())
            progress(36,"Encoding display files")
            uploading.set()
            finish.wait(6)
            sent.update(project)
            return [("Approved",b"abcdefgh",2)], (1,1)

        def until(predicate):
            for _ in range(200):
                wait(15)
                if predicate():
                    return
            self.fail("Worker did not reach expected stage")

        with (patch("studio.playlist",side_effect=inspect),
              patch.object(w,"confirm_removal",return_value=True) as approve,
              patch("studio.publish_show",side_effect=send) as worker,
              patch.object(w,"start_monitor")):
            try:
                w.publish()
                until(checking.is_set)
                self.assertTrue(w.title.isEnabled())
                w.title.setText("New draft")
                checked.set()
                until(lambda: uploading.is_set() and w.publish_bar.value()==36)
                self.assertEqual(approve.call_args.args[2],"Approved")
                self.assertTrue(all(t != get_ident() for t in threads))
                for control in (w.tree,w.strip,w.layers,w.primary,w.stop_button,w.show_library,w.title):
                    self.assertTrue(control.isEnabled(),control)
                for control in (w.toggle,w.refresh_button,w.copy_up,w.clear_live,w.load_playlist,w.test_button):
                    self.assertFalse(control.isEnabled(),control)
                w.publish()
                self.assertEqual(worker.call_count,1)
                w.timing[0].setValue(6)
                self.assertEqual(w.items.currentItem().data(TIMING)[0],6)
                w.insert([str(image)])
                path=w.shows/"Saved while publishing.spinshow"
                w.save_project(path)
                self.assertEqual(len(load_saved(path,w.library)["items"]),2)
                draft=w.project_data()
                w.primary.click()
                until(lambda: w.stream is not None)
                w.stop_button.click()
                self.assertTrue(w.online_job)
            finally:
                checked.set()
                finish.set()
                until(lambda: not w.online_job)
            self.assertTrue(w.copy_up.isEnabled())
            self.assertEqual(sent["name"],"Approved")
            self.assertEqual(len(sent["items"]),1)
            self.assertEqual(sent["items"][0][1][0],2)
            self.assertEqual(w.project_data(),draft)
            self.assertEqual(w.entries[0][0],"Approved")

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
