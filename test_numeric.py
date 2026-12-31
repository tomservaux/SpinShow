import unittest
from PySide6.QtCore import Qt, QPoint
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from numeric import Seconds, WholeNumber


class NumericTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def enter(self, box, text, expected):
        old = box.value()
        box.selectAll()
        QTest.keyClicks(box, text)
        self.assertEqual(old, box.value())
        QTest.keyClick(box, Qt.Key_Return)
        self.assertEqual(box.value(), expected)

    def test_seconds(self):
        box = Seconds()
        box.setRange(0.15, 3600)
        box.setSuffix(" s")
        box.setSingleStep(0.25)
        self.enter(box, "25.555", 25.56)
        self.enter(box, "0", 0.15)
        self.enter(box, "9999", 3600)
        self.enter(box, ".5a.2", 0.52)
        self.enter(box, ".", 0.52)
        box.resize(130, 32)
        QTest.mouseClick(box, Qt.LeftButton, pos=QPoint(122, 8))
        self.assertEqual(box.value(), 0.77)
        QTest.mouseClick(box, Qt.LeftButton, pos=QPoint(122, 24))
        self.assertEqual(box.value(), 0.52)

    def test_integer(self):
        box = WholeNumber()
        box.setRange(16, 800)
        self.enter(box, "26.5", 27)
        self.enter(box, "9", 16)
        self.enter(box, "999", 800)
