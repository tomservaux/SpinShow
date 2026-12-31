"""Validate the installed editor without using real shows or connecting a fan."""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from studio import Studio
from packages import unpack
from composition import sequence_item
from scrub import render_frame
from timeline import plan
from picker import catalog


def check():
    sys.argv = [sys.argv[0], "--offline"]
    app = QApplication(sys.argv)
    with TemporaryDirectory() as temp:
        w = Studio(Path(temp) / "Shows")
        assert not w.profile and not w.guard
        assert next(catalog(True))
        project = unpack(
            Path(__file__).with_name("examples") / "Ember.spinclip", w.library
        )
        path, times, _ = project["items"][0]
        items = [sequence_item(path, times, project["layers"][0])]
        image = render_frame(items, plan(items)[0], 4, False, "black")
        assert image.width() == 672 and image.pixelColor(336, 320).red() > 150
        w.show()
        QTimer.singleShot(100, w.close)
        app.exec()
    print("SpinShow startup, bundled fonts, offline workspace and sample render OK")


if __name__ == "__main__":
    check()
