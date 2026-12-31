"""Portable archives. Only copy named media files, never extract archive paths."""

import hashlib, json, os, shutil, tempfile, zipfile
from pathlib import Path
from copy import deepcopy
from composition import all_rows, extra_rows
from clip_transform import valid_timing
from PySide6.QtGui import QColor


def small(z, name, limit=8 * 1024 * 1024):
    if z.getinfo(name).file_size > limit:
        raise ValueError("Oversized package metadata")
    return z.read(name)


def metadata(path, thumbnail=False):
    with zipfile.ZipFile(path) as z:
        doc = json.loads(small(z, "project.json"))
        if not isinstance(doc, dict):
            raise ValueError("Invalid SpinShow package")
        if thumbnail:
            return doc, small(
                z, "preview.png", 512000
            ) if "preview.png" in z.namelist() else None
        return doc


def validate(doc, clip=False):
    if (
        not isinstance(doc, dict)
        or not isinstance(doc.get("items"), list)
        or doc.get("fit") not in (0, 1)
    ):
        raise ValueError("Invalid show settings")
    if clip and len(doc["items"]) != 1:
        raise ValueError("Expected one clip")
    for key in ("layers", "backgrounds", "layer_names"):
        if key in doc and len(doc[key]) != len(doc["items"]):
            raise ValueError(f"Invalid {key}")
    for color in [doc.get("padding", "clear"), *doc.get("backgrounds", [])]:
        if color not in (None, "clear") and (
            not isinstance(color, str)
            or not QColor(color).isValid()
            or not color.startswith("#")
        ):
            raise ValueError("Invalid background")
    if "timing" in doc and (len(doc["timing"]) != 4 or not valid_timing(doc["timing"])):
        raise ValueError("Invalid defaults")
    for i, (path, times, _) in enumerate(doc["items"]):
        if "layer_names" in doc:
            names = doc["layer_names"][i]
            if (
                not isinstance(names, list)
                or len(names) not in (0, len(extra_rows(doc, i)) + 1)
                or not all(isinstance(n, str) for n in names)
            ):
                raise ValueError("Invalid layer names")
        if not valid_timing(times):
            raise ValueError("Invalid clip timing")
        for _, tail, _ in extra_rows(doc, i):
            if not valid_timing(times[:4] + tail):
                raise ValueError("Invalid layer timing")
    for path, _, design in all_rows(doc):
        if not isinstance(path, str) or not path:
            raise ValueError("Invalid source")
        if design and (not isinstance(design, list) or len(design) != 10):
            raise ValueError("Invalid text data")


def write_package(path, project, library, *, allow_missing=False, thumb=None):
    path = Path(path)
    doc = deepcopy(project)
    doc["items"] = [list(r) for r in doc["items"]]
    validate(doc, path.suffix.lower() == ".spinclip")
    refs = [r[0] if r[0].startswith("ms52://") else None for r in doc["items"]]
    if any(refs):
        doc["display_references"] = refs
    doc["format_version"] = 1
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        temp = Path(tmp) / "package"
        members = {}
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
            for row in all_rows(doc):
                file = Path(library.local_source(row[0]))
                if not file.is_file():
                    if allow_missing and row[0].startswith("ms52://"):
                        continue
                    raise ValueError(
                        f"Link the missing original before saving • {row[0]}"
                    )
                if file not in members:
                    member = f"media/{len(members):04}/{file.name}"
                    z.write(file, member)
                    members[file] = member
                row[0] = members[file]
            if thumb:
                z.writestr("preview.png", thumb)
            z.writestr(
                "project.json", json.dumps(doc, ensure_ascii=False, allow_nan=False)
            )
        os.replace(temp, path)
    return path


def unpack(path, library):
    path = Path(path)
    cache = library.shows.parent / "Package Media"
    cache.mkdir(parents=True, exist_ok=True)
    with path.open("rb") as stream:
        key = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with zipfile.ZipFile(stream) as z:
            doc = json.loads(small(z, "project.json"))
            validate(doc, path.suffix.lower() == ".spinclip")
            media = {}
            root = cache / key
            for row in all_rows(doc):
                name = row[0]
                if name.startswith("ms52://"):
                    if path.suffix.lower() == ".spinclip":
                        raise ValueError("Clip is missing media")
                    continue
                info = z.getinfo(name)
                filename = Path(name).name
                if (
                    not name.startswith("media/")
                    or filename in ("", ".", "..")
                    or Path(filename).suffix.lower()[1:]
                    not in "png jpg jpeg webp bmp gif mp4 mkv webm mov avi m4v".split()
                ):
                    raise ValueError("Unsupported package media")
                if name not in media:
                    media[name] = (info, Path(str(len(media))) / filename)
                row[0] = str(root / media[name][1])
            missing = [
                (info, rel)
                for info, rel in media.values()
                if not (root / rel).is_file()
                or (root / rel).stat().st_size != info.file_size
            ]
            if sum(info.file_size for info, _ in missing) > min(
                64 * 1024**3, shutil.disk_usage(cache).free - 128 * 1024**2
            ):
                raise ValueError("Not enough space for packaged media")
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                for info, rel in missing:
                    target = root / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    stage = Path(tmp) / "source"
                    with z.open(info) as src, stage.open("wb") as dst:
                        shutil.copyfileobj(src, dst, 1024 * 1024)
                    os.replace(stage, target)
            return doc


def load_saved(path, library):
    if Path(path).suffix.lower() in (".spinclip", ".spinshow"):
        return unpack(path, library)
    from library import read_json

    return read_json(path)
