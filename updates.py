"""On-demand updates from the official stable GitHub release."""

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPlainTextEdit,
    QMessageBox,
    QDialog,
    QCheckBox,
)
from icons import Action

VERSION = "0.1.5"
REPO = "tomservaux/SpinShow"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES = f"https://github.com/{REPO}/releases"
LINUX = "SpinShow-Linux-x86_64.run"
WINDOWS = "SpinShow-Windows-x64-experimental.exe"


class ReleaseRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        if dest.scheme != "https" or dest.netloc not in {
            "github.com",
            "release-assets.githubusercontent.com",
        }:
            raise ValueError("Unexpected release download location.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    return build_opener(ReleaseRedirects).open(
        Request(
            url,
            headers={"User-Agent": f"SpinShow/{VERSION}", "Cache-Control": "no-cache"},
        ),
        timeout=30,
    )


@dataclass(frozen=True)
class Release:
    tag: str
    notes: str
    url: str
    size: int
    digest: str


def latest(data, current, system, machine):
    tag = data["tag_name"]
    if (
        data["draft"]
        or data["prerelease"]
        or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag)
    ):
        raise ValueError("Expected a stable GitHub release.")
    if tuple(map(int, tag[1:].split("."))) <= tuple(map(int, current.split("."))):
        return None
    name = {"linux": LINUX, "win32": WINDOWS}.get(system)
    if not name or machine.lower() not in ("x86_64", "amd64"):
        raise ValueError(
            f"{tag} is available. No compatible installer for this platform."
        )
    url = f"{RELEASES}/download/{tag}/{name}"
    for asset in data["assets"]:
        if asset["name"] == name and asset["browser_download_url"] == url:
            size = asset["size"]
            digest = asset.get("digest") or ""
            if (
                type(size) is int
                and 0 < size <= 128 * 1024**2
                and re.fullmatch("sha256:[a-f0-9]{64}", digest)
            ):
                return Release(
                    tag, (data.get("body") or "")[:12000], url, size, digest[7:]
                )
    raise ValueError(
        f"{tag} is available. A verifiable installer is not available yet. Try again later."
    )


def download(release, cancel, messages):
    buf = bytearray()
    with fetch(release.url) as response:
        while not cancel.is_set():
            chunk = response.read(256 * 1024)
            if not chunk:
                break
            buf.extend(chunk)
            if len(buf) > release.size:
                raise ValueError("Installer exceeds the advertised size.")
            messages.put(("progress", len(buf) * 100 // release.size))
    if cancel.is_set():
        return None
    if len(buf) != release.size or hashlib.sha256(buf).hexdigest() != release.digest:
        raise ValueError(
            "Installer size or SHA-256 verification failed. Installation canceled."
        )
    return bytes(buf)


def worker(release, cancel, messages):
    try:
        if release:
            messages.put(("verified", download(release, cancel, messages)))
        else:
            with fetch(LATEST) as response:
                raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError("Release information is too large.")
            messages.put(
                (
                    "checked",
                    latest(json.loads(raw), VERSION, sys.platform, platform.machine()),
                )
            )
    except (ValueError, KeyError, TypeError, OSError) as exc:
        messages.put(("error", f"Update failed • {str(exc)[:180]}"))
    except Exception:
        messages.put(
            (
                "error",
                "Could not read the release. Check your internet connection and retry.",
            )
        )


class StartupNotice(QLabel):
    """Check once without interrupting editing, connecting or playback."""

    def __init__(self, parent):
        super().__init__(parent)
        self.hide()
        self.release = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.setToolTip("Review the new release in Settings")
        self.linkActivated.connect(lambda _: parent.settings_dialog(review=True))

    def start(self, enabled):
        if not enabled or "--offline" in sys.argv:
            return
        self.messages = SimpleQueue()
        self.timer.start(200)
        Thread(target=worker, args=(None, Event(), self.messages), daemon=True).start()

    def poll(self):
        if self.messages.empty():
            return
        self.timer.stop()
        kind, release = self.messages.get()
        if kind == "checked" and release:
            self.release = release
            self.setText(
                f'<a href="updates" style="color:#81dfc8">Update {release.tag} available</a>'
            )
            self.show()

    def clear_notice(self):
        self.timer.stop()
        self.release = None
        self.hide()


class UpdatePanel(QWidget):
    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        self.ready = self.release = None
        self.cancel = Event()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        dialog.finished.connect(self.stop)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                f"SpinShow {VERSION} • {'Experimental Windows' if sys.platform == 'win32' else 'Linux'}"
            )
        )
        self.automatic = QCheckBox("Check for updates when SpinShow starts")
        self.automatic.setToolTip(
            "Check GitHub once at startup. Installation always requires confirmation."
        )
        layout.addWidget(self.automatic)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.check = Action("Check for updates")
        self.install = Action("Install update")
        for btn, slot in [(self.check, self.start_check), (self.install, self.confirm)]:
            btn.setAutoDefault(False)
            btn.clicked.connect(slot)
            row.addWidget(btn)
            row.addWidget(QLabel(btn.accessibleName()))
            row.addStretch()
        self.install.setEnabled(False)
        self.status = QLabel("Check GitHub for the latest stable release.")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.hide()
        layout.addWidget(self.progress)
        self.notes = QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setPlaceholderText("Release notes")
        layout.addWidget(self.notes)

    def stop(self, *args):
        self.cancel.set()
        self.timer.stop()

    def show_release(self, item):
        self.release = item
        self.install.setEnabled(bool(item))
        if item:
            self.status.setText(f"{item.tag} available • {item.size / 1024**2:.1f} MiB")
            self.notes.setPlainText(item.notes)
        else:
            self.status.setText("SpinShow is up to date.")

    def start_check(self):
        self.notes.clear()
        self.release = None
        self.begin()

    def confirm(self):
        message = f"Install SpinShow {self.release.tag}? SpinShow will save settings and the current show, close and clear undo history. "
        if sys.platform == "win32":
            message += (
                "Complete the experimental Windows setup wizard, then reopen SpinShow."
            )
        else:
            message += "Linux will restore Wi-Fi and relaunch SpinShow after setup."
        if not (Path(__file__).parent / "venv").exists():
            message += " This source folder will stay unchanged. Setup installs the per-user application."
        if (
            QMessageBox.question(
                self,
                "Install update",
                message,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            self.begin()

    def begin(self):
        self.messages = SimpleQueue()
        self.check.setEnabled(False)
        self.install.setEnabled(False)
        self.status.setText(
            "Downloading and verifying…" if self.release else "Checking GitHub…"
        )
        self.progress.setRange(0, 100 if self.release else 0)
        self.progress.setValue(0)
        self.progress.show()
        self.timer.start(75)
        Thread(
            target=worker, args=(self.release, self.cancel, self.messages), daemon=True
        ).start()

    def poll(self):
        while not self.messages.empty():
            kind, item = self.messages.get()
            if kind == "progress":
                self.progress.setValue(item)
                continue
            self.timer.stop()
            self.progress.hide()
            self.check.setEnabled(True)
            if kind == "error":
                self.status.setText(item)
            elif kind == "checked":
                self.show_release(item)
            elif item:
                self.ready = item
                self.dialog.accept()
            return


class Installing(QDialog):
    def reject(self):
        # Closing the progress window must not interrupt setup.
        pass


def install(payload, guard):
    """Run after normal editor shutdown. Keep the installer out of the project."""
    try:
        if guard and guard.poll() is None:
            guard.wait(timeout=60)
        if sys.platform == "win32":
            folder = Path(os.environ["LOCALAPPDATA"]) / "SpinShow" / "Updates"
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                dir=folder, suffix=".exe", delete=False
            ) as f:
                f.write(payload)
            subprocess.Popen([f.name], cwd=folder)
            return
        home = Path.home()
        with tempfile.TemporaryDirectory(prefix="spinshow-") as folder:
            path = Path(folder) / LINUX
            path.write_bytes(payload)
            env = os.environ.copy()
            env.pop("VIRTUAL_ENV", None)
            env["PATH"] = str(home / ".local/bin") + os.pathsep + env.get("PATH", "")
            window = Installing()
            window.setWindowTitle("Updating SpinShow")
            window.setWindowFlag(Qt.WindowCloseButtonHint, False)
            layout = QVBoxLayout(window)
            layout.addWidget(QLabel("Installing SpinShow and testing the editor…"))
            bar = QProgressBar()
            bar.setRange(0, 0)
            layout.addWidget(bar)
            with tempfile.TemporaryFile() as log:
                proc = subprocess.Popen(
                    ["/bin/bash", str(path)],
                    cwd=home,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
                timer = QTimer(window)
                timer.timeout.connect(
                    lambda: window.accept() if proc.poll() is not None else None
                )
                timer.start(200)
                window.exec()
                timer.stop()
                if proc.wait():
                    log.seek(max(0, log.tell() - 1500))
                    raise RuntimeError(log.read().decode(errors="replace"))
        os.chdir(home)
        launcher = str(home / ".local/bin/spinshow")
        os.execv(launcher, [launcher])
    except (RuntimeError, OSError, subprocess.TimeoutExpired, KeyError) as exc:
        QMessageBox.critical(
            None,
            "SpinShow update failed",
            f"Setup could not finish. Reopen SpinShow or retry from {RELEASES}/latest.\n{exc}",
        )
