"""Numeric editors that allow partial input until the user commits."""

import re
from decimal import Decimal, ROUND_HALF_UP
from PySide6.QtCore import Qt, QLocale
from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QSpinBox, QDoubleSpinBox


class NumericEntry:
    def __init__(self):
        super().__init__()
        self.setLocale(QLocale.c())
        self.setKeyboardTracking(False)

    def validate(self, text, pos):
        raw = text.removesuffix(self.suffix())
        if raw in ("", "."):
            state = QValidator.Intermediate
        elif re.fullmatch(r"[0-9]*\.?[0-9]*", raw):
            state = QValidator.Acceptable
        else:
            state = QValidator.Invalid
        return state, text, pos

    def valueFromText(self, text):
        raw = text.removesuffix(self.suffix())
        if raw in ("", "."):
            return self.value()
        value = Decimal(raw)
        if value >= self.maximum():
            return self.maximum()
        if value <= Decimal(str(self.minimum())):
            return self.minimum()
        if isinstance(self, QSpinBox):
            return int(value.to_integral_value(rounding=ROUND_HALF_UP))
        return float(
            value.quantize(Decimal(1).scaleb(-self.decimals()), rounding=ROUND_HALF_UP)
        )

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            # Keep Enter inside the editor, even in a dialog with a default action.
            self.interpretText()
            self.selectAll()
            self.editingFinished.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class Seconds(NumericEntry, QDoubleSpinBox):
    pass


class WholeNumber(NumericEntry, QSpinBox):
    pass
