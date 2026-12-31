from unittest.mock import patch
from PySide6.QtWidgets import QLabel, QTextBrowser
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
import unittest
import test_controls
from app_menus import About, PROJECT


class Menus(unittest.TestCase):
    setUpClass = classmethod(test_controls.Controls.setUpClass.__func__)
    setUp = test_controls.Controls.setUp
    tearDown = test_controls.Controls.tearDown

    def test_menus(self):
        w = self.w
        menus = {a.text().replace("&", ""): a.menu() for a in w.menus.actions()}
        self.assertEqual(list(menus), ["File", "Edit", "View", "Playback", "Help"])

        def trigger(menu, text):
            m = menus[menu]
            m.aboutToShow.emit()
            next(
                a for a in m.actions() if a.text().replace("&", "").startswith(text)
            ).trigger()
            test_controls.wait()

        with patch.object(w, "save_project") as save:
            w.keys.saved_path = "Example.spinshow"
            trigger("File", "Save Show As")
            save.assert_called_once_with()
            trigger("File", "Save Show\t")
            save.assert_called_with("Example.spinshow")
        trigger("View", "History")
        self.assertIs(w.tabs.currentWidget(), w.history_panel)
        w.title.setFocus()
        w.title.setText("Sample")
        w.title.deselect()
        test_controls.wait()
        QTest.mouseClick(
            w.menus,
            Qt.LeftButton,
            pos=w.menus.actionGeometry(w.menus.actions()[1]).center(),
        )
        edit = menus["Edit"]
        QTest.mouseClick(
            edit,
            Qt.LeftButton,
            pos=edit.actionGeometry(
                next(a for a in edit.actions() if "Select" in a.text())
            ).center(),
        )
        test_controls.wait()
        self.assertEqual(w.title.selectedText(), "Sample")
        with patch("studio.Preferences") as preferences:
            dlg = preferences.return_value
            dlg.exec.return_value = False
            trigger("Help", "Check for Updates")
            dlg.updates.start_check.assert_called_once_with()
            dlg.tabs.setCurrentWidget.assert_called_once_with(dlg.updates)
            about = About(w)
            self.assertIn(
                "© 2026 Creatorpult Games",
                "".join(x.text() for x in about.findChildren(QLabel)),
            )
            self.assertIn(
                "END OF TERMS AND CONDITIONS",
                about.findChild(QTextBrowser).toPlainText(),
            )
            with patch("app_menus.QDesktopServices.openUrl") as launch:
                about.follow(PROJECT)
                self.assertEqual(launch.call_args.args[0].toString(), PROJECT)
            about.follow("updates")
            self.assertEqual(dlg.updates.start_check.call_count, 2)

    def test_resize_panels(self):
        import json
        from PySide6.QtCore import QPoint

        w = self.w
        w.resize(1400, 1000)
        d = w.docks
        d.dock("History", 1)
        test_controls.wait(100)
        left, center, right = d.horizontal.sizes()
        compact = w.strip.height()

        def drag(split, i, dx, dy):
            handle = split.handle(i)
            start = handle.rect().center()
            QTest.mousePress(handle, Qt.LeftButton, pos=start)
            QTest.mouseMove(handle, start + QPoint(dx, dy))
            QTest.mouseRelease(handle, Qt.LeftButton, pos=start)
            test_controls.wait()

        drag(d.horizontal, 1, 90, 0)
        drag(d.horizontal, 2, -45, 0)
        drag(d.vertical, 1, 0, -75)
        self.assertGreater(d.horizontal.sizes()[0], left)
        self.assertGreater(d.horizontal.sizes()[2], right)
        self.assertLess(w.view.width(), center)
        self.assertGreater(w.strip.height(), compact)
        self.assertEqual(w.view.pixmap().size(), w.view.size())
        widths = d.horizontal.sizes()
        height = w.strip.height()
        saved = json.loads(d.path.read_text())
        d.reset_sizes()
        test_controls.wait()
        self.assertEqual(w.strip.height(), compact)
        d.restore(saved)
        test_controls.wait(80)
        self.assertEqual(d.horizontal.sizes(), widths)
        self.assertEqual(w.strip.height(), height)
        d.dock("Live", 1)
        test_controls.wait()
        self.assertTrue(w.live_timeline.isVisible())
        self.assertGreaterEqual(w.fanstrip.height(), 56)
        d.groups[1].setCurrentWidget(d.pages["History"])
        test_controls.wait()
        self.assertEqual(w.strip.height(), height)
        handle = d.vertical.handle(1)
        QTest.mouseDClick(handle, Qt.LeftButton, pos=handle.rect().center())
        test_controls.wait()
        self.assertEqual(w.strip.height(), compact)
        self.assertEqual(d.horizontal.sizes(), widths)
        d.restore({"panel_sizes": [None, -10, "bad"]})
        test_controls.wait()
        self.assertEqual(d.widths, [340, 340])
        self.assertFalse(d.panels[1].isVisible())

    def test_autosave_interval(self):
        from profiles import settings
        from preferences import Preferences
        w = self.w
        self.assertEqual(w.save_timer.interval(), 300000)
        dlg = Preferences(w, w.config, False)
        self.assertEqual(dlg.autosave_minutes.value(), 5)
        dlg.autosave_minutes.setValue(2)
        dlg.accept()
        self.assertTrue(w.save_config(dlg.data))
        self.assertEqual(settings(w.config_path)["autosave_minutes"], 2)
        self.assertEqual(w.save_timer.interval(), 120000)
        w.save_timer.stop()
        w.save_timer.setInterval(150)
        with patch.object(w.store, "save", wraps=w.store.save) as save:
            w.title.setText("First")
            self.assertTrue(w.save_timer.isActive())
            timer = w.save_timer.timerId()
            w.title.setText("Latest")
            self.assertEqual(w.save_timer.timerId(), timer)
            test_controls.wait(250)
            self.assertEqual(save.call_args.args[0]["name"], "Latest")
            self.assertFalse(w.save_timer.isActive())
            w.title.setText("Next")
            self.assertTrue(w.save_timer.isActive())
            w.save_working()
            self.assertFalse(w.save_timer.isActive())

    def test_restore_autosave_from_history(self):
        from PIL import Image
        from PySide6.QtWidgets import QMessageBox
        from showstore import ShowStore
        w = self.w
        path = self.folder / "art.png"
        Image.new("RGB", (40, 40), "red").save(path)
        w.insert([str(path)])
        w.title.setText("Autosave example")
        w.snap.setValue(1)
        w.save_working()
        panel = w.history_panel
        self.assertEqual(panel.autosaves.count(), 1)
        w.snap.setValue(4)
        w.save_working()
        w.save_working()
        self.assertEqual(panel.autosaves.count(), 2)
        saved = w.store.last()
        w.store = ShowStore(w.shows)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.assertTrue(w.open_project(saved, restoring=True))
        self.assertEqual(panel.autosaves.count(), 2)
        panel.autosaves.setCurrentRow(1)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            panel.restore_button.click()
        self.assertEqual(w.snap.value(), 4)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            panel.autosaves.itemActivated.emit(panel.autosaves.item(1))
        self.assertEqual(w.snap.value(), 1)
        self.assertEqual(w.store.last(), saved)
        w.keys.history(False)
        self.assertEqual(w.snap.value(), 4)
        w.config["history_size"] = 2
        w.save_working()
        self.assertEqual(len(w.store.autosaves()), 2)
