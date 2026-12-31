import hashlib
import io
import os
import unittest
from queue import SimpleQueue
from threading import Event
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
import updates


def metadata(name=updates.LINUX):
    return dict(
        tag_name="v0.10.0",
        draft=False,
        prerelease=False,
        body="Test notes",
        assets=[
            dict(
                name=name,
                size=3,
                digest="sha256:" + hashlib.sha256(b"abc").hexdigest(),
                browser_download_url=f"{updates.RELEASES}/download/v0.10.0/{name}",
            )
        ],
    )


class Updates(unittest.TestCase):
    def test_stable_version(self):
        for current in ("0.10.0", "0.11.0", "1.0.0"):
            self.assertIsNone(updates.latest(metadata(), current, "linux", "x86_64"))
        self.assertEqual(
            updates.latest(metadata(updates.WINDOWS), "0.9.9", "win32", "AMD64").tag,
            "v0.10.0",
        )
        for key in ("prerelease", "draft"):
            with self.assertRaises(ValueError):
                updates.latest(metadata() | {key: True}, "0.1.0", "linux", "x86_64")

    def test_untrusted_asset(self):
        for key, value in (
            ("browser_download_url", "https://example.com/installer"),
            ("digest", None),
            ("size", 0),
        ):
            data = metadata()
            data["assets"][0][key] = value
            with self.assertRaises(ValueError):
                updates.latest(data, "0.1.0", "linux", "x86_64")

    def test_download(self):
        release = updates.latest(metadata(), "0.1.0", "linux", "x86_64")
        for raw in (b"abc", b"ab", b"abcd", b"xyz"):
            with patch("updates.fetch", return_value=io.BytesIO(raw)):
                if raw == b"abc":
                    self.assertEqual(
                        updates.download(release, Event(), SimpleQueue()), raw
                    )
                else:
                    with self.assertRaises(ValueError):
                        updates.download(release, Event(), SimpleQueue())

    def test_panel(self):
        app = QApplication.instance() or QApplication([])
        dialog = QDialog()
        panel = updates.UpdatePanel(dialog)
        panel.messages = SimpleQueue()
        panel.messages.put(
            ("checked", updates.latest(metadata(), "0.1.0", "linux", "x86_64"))
        )
        panel.poll()
        self.assertTrue(panel.install.isEnabled())
        self.assertEqual(panel.notes.toPlainText(), "Test notes")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            panel.install.click()
        self.assertIsNone(panel.ready)
        self.assertFalse(panel.timer.isActive())
        dialog.reject()
        self.assertTrue(panel.cancel.is_set())
        app.processEvents()
