"""Per-display snapshots, show catalog and local copies of new renders."""

from zipfile import BadZipFile
from datetime import datetime, timezone
import re
import shutil
import hashlib
import json
import os
import subprocess
from pathlib import Path
from clipcache import native_copy
import tempfile

DEVICE = "MS52-000000000000"


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf8", dir=path.parent, delete=False
    ) as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf8"))
        if isinstance(value, dict):
            return value
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def reference(device, key, name):
    prefix = "" if device == DEVICE else device + ":"
    return f"ms52://{prefix}{key.hex()}/{name}"


def ref_key(ref, device):
    owner, _, value = ref.split("/", 3)[2].rpartition(":")
    if (owner or DEVICE) != device:
        return None
    return bytes.fromhex(value)


def show_order(project, device=DEVICE):
    """Only plain references describe the fan's stored sequential playlist."""
    if project.get("layers") or project.get("backgrounds"):
        return None
    order = []
    refs = project.get("display_references", [])
    for i, (path, times, design) in enumerate(project["items"]):
        if i < len(refs) and refs[i]:
            path = refs[i]
        if not path.startswith("ms52://") or any(times[1:]):
            return None
        key = ref_key(path, device)
        if not key or len(key) != 8 or len(times) not in (4, 5):
            return None
        order.append((key.hex(), float(times[0])))
    return order


class Library:
    def __init__(self, shows, device=DEVICE):
        self.device = device
        self.shows = Path(shows)
        self.root = self.shows.parent / "Displays" / device
        self.clips = self.root / "Cached Clips"
        if device == DEVICE and not self.root.exists():
            # Copy legacy data once. Existing show paths remain valid.
            self.root.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.root.parent) as tmp:
                staging = Path(tmp) / device
                staging.mkdir()
                for old, new in [
                    (self.shows.parent / "Display cache" / DEVICE, staging),
                    (self.shows.parent / "Cached Clips", staging / "Cached Clips"),
                ]:
                    if old.is_dir():
                        shutil.copytree(old, new, dirs_exist_ok=True)
                staging.rename(self.root)
        self.clips.mkdir(parents=True, exist_ok=True)
        self.current = self.root / "current.json"
        self.catalog = self.root / "shows.json"

    def remember(self, path):
        paths = read_json(self.catalog).get("paths", [])
        write_json(
            self.catalog, {"paths": sorted(set(paths + [str(Path(path).resolve())]))}
        )

    def saved_paths(self):
        paths = set(self.shows.rglob("*.fanstudio")) | set(
            self.shows.rglob("*.spinshow")
        )
        paths.update(
            Path(s)
            for s in read_json(self.catalog).get("paths", [])
            if isinstance(s, str)
        )
        return sorted(
            path
            for path in {p.resolve() for p in paths}
            if path.suffix in (".fanstudio", ".spinshow") and path.is_file()
        )

    def matches(self, items):
        order = [(key.hex(), seconds) for _, key, seconds in items]
        if not order:
            return []
        found = []
        for path in self.saved_paths():
            try:
                from packages import metadata

                data = metadata(path) if path.suffix == ".spinshow" else read_json(path)
                if show_order(data, self.device) == order:
                    found.append((str(data.get("name") or path.stem), path))
            except (
                BadZipFile,
                OSError,
                KeyError,
                TypeError,
                ValueError,
                IndexError,
                AttributeError,
            ):
                continue
        return found

    def capture(self, items, display_name=None):
        rows = []
        for name, key, seconds in items:
            if len(key) != 8 or not 0 <= seconds <= 65535:
                raise ValueError("Invalid playlist entry")
            rows.append({"name": name, "id": key.decode("ascii"), "seconds": seconds})
        signature = hashlib.sha256(
            json.dumps(rows, sort_keys=True).encode()
        ).hexdigest()
        matches = self.matches(items)
        doc = {
            "version": 1,
            "display": self.device,
            "display_name": display_name or self.device,
            "captured_utc": datetime.now(timezone.utc).isoformat(),
            "signature": signature,
            "playlist": rows,
            "duration_seconds": sum(row["seconds"] for row in rows),
            "matched_shows": [str(path) for _, path in matches],
            "name": matches[0][0] if matches else "MS52 playlist",
            "fit": 0,
            "snap": 0,
            "items": [
                [reference(self.device, key, name), [seconds, 0, 0, 0], None]
                for name, key, seconds in items
            ],
        }
        history = self.root / "history" / (signature + ".json")
        if not history.exists():
            write_json(history, doc)
        write_json(self.current, doc)
        return matches

    def cached(self):
        doc = read_json(self.current)
        if doc.get("display") != self.device:
            return None
        try:
            rows = doc["playlist"]
            if (
                hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
                != doc["signature"]
            ):
                return None
            return [(r["name"], r["id"].encode("ascii"), r["seconds"]) for r in rows]
        except (TypeError, KeyError, AttributeError, ValueError):
            return None

    def clip_path(self, key):
        return self.cached_source(self.root, key)

    @staticmethod
    def cached_source(root, key):
        record = read_json(root / "sources" / (key.hex() + ".json"))
        file = record.get("file")
        if file and Path(file).name == file:
            candidate = root / "Cached Clips" / file
            if candidate.is_file():
                return candidate

    def retain(
        self,
        source,
        key,
        project=None,
        label=None,
        origin="Uploaded render",
        padding="clear",
    ):
        source = Path(source)
        label = label or (project or {}).get("name") or source.stem
        label = (
            "".join(c if c.isalnum() or c in " -_." else "_" for c in label).strip(
                " ."
            )[:56]
            or "Clip"
        )
        suffix = (
            ".webp"
            if source.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
            else ".mp4"
        )
        dest = self.clips / (label + " - " + key.hex() + suffix)
        if source.resolve() != dest.resolve():
            if dest.exists() and not self.clip_path(key) == dest:
                dest = self.clips / (label + " - " + key.hex() + " copy" + suffix)
            with tempfile.NamedTemporaryFile(dir=self.clips, delete=False) as f:
                tmp = Path(f.name)
            try:
                native_copy(
                    source,
                    tmp,
                    origin == "Uploaded render" and suffix == ".mp4",
                    padding,
                )
                tmp.replace(dest)
            finally:
                tmp.unlink(missing_ok=True)
        write_json(
            self.root / "sources" / (key.hex() + ".json"),
            {"file": dest.name, "origin": origin, "project": project},
        )

    def local_source(self, ref):
        if ref.startswith("ms52://"):
            # A shared show always resolves from the originating display.
            device = ref.split("/", 3)[2].rpartition(":")[0] or DEVICE
            if not re.fullmatch(r"MS52-[0-9A-F]{12}", device):
                return ref
            try:
                key = ref_key(ref, device)
            except ValueError:
                return ref
            if len(key) != 8:
                return ref
            path = self.cached_source(self.root.parent / device, key)
            if path:
                return str(path)
        return ref

    def import_missing(self, entries, padding="clear", folders=None):
        """Match local originals on request."""
        missing = {key: name for name, key, _ in entries if not self.clip_path(key)}
        if not missing:
            return {}
        home = Path.home()
        if folders is None:
            folders = [
                (self.shows.parent / "Originals", 4),
                (home / "Downloads", 1),
                (home / "Pictures", 1),
                (home / "Videos", 1),
            ]
        extensions = {
            ".png",
            ".jpg",
            ".jpeg",
            ".webp",
            ".bmp",
            ".gif",
            ".mp4",
            ".avi",
            ".mov",
            ".mkv",
            ".webm",
            ".m4v",
        }
        for root, depth in folders:
            for directory, dirs, files in os.walk(root):
                dirs[:] = sorted(
                    d for d in dirs if not d.startswith(".") and d != "Cached Clips"
                )
                if len(Path(directory).relative_to(root).parts) >= depth:
                    dirs.clear()
                for filename in sorted(files):
                    source = Path(directory) / filename
                    if source.suffix.lower() not in extensions:
                        continue
                    for key, name in list(missing.items()):
                        if (
                            source.stem.casefold() != name.casefold()
                            or source.is_symlink()
                        ):
                            continue
                        try:
                            if not self.clip_path(key) and source.is_file():
                                self.retain(
                                    source,
                                    key,
                                    label=name,
                                    origin="Automatic filename match",
                                    padding=padding,
                                )
                            if self.clip_path(key):
                                del missing[key]
                        except (OSError, ValueError, subprocess.SubprocessError):
                            continue
                    if not missing:
                        return {}
        return missing
