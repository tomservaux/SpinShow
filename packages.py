"""Portable archives. Only copy named media files, never extract archive paths."""

import hashlib, json, os, shutil, tempfile, zipfile
from pathlib import Path
from copy import deepcopy
from composition import all_rows, extra_rows
from clip_transform import valid_timing
from motion import motions, valid_motion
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


def package_rows(doc):
    yield from all_rows(doc)
    for card in doc.get("cards", {}).values():
        yield from all_rows(card)


def validate(doc, clip=False):
    if (
        not isinstance(doc, dict)
        or not isinstance(doc.get("items"), list)
        or doc.get("fit") not in (0, 1)
    ):
        raise ValueError("Invalid show settings")
    if clip and len(doc["items"]) != 1:
        raise ValueError("Expected one clip")
    if "cards" in doc:
        if clip or not isinstance(doc["cards"], dict):
            raise ValueError("Invalid title cards")
        for card in doc["cards"].values():
            validate(card, True)
    if "clip_ids" in doc:
        ids = doc["clip_ids"]
        if (
            not isinstance(ids, list)
            or len(ids) != len(doc["items"])
            or not all(isinstance(uid, str) and uid for uid in ids)
            or len(set(ids)) != len(ids)
        ):
            raise ValueError("Invalid clip identities")
    if "chains" in doc:
        chains = doc["chains"]
        if not isinstance(chains, list) or len(chains) != len(doc["items"]):
            raise ValueError("Invalid show branches")
        for path in chains:
            if not isinstance(path, list) or len(path) > 32:
                raise ValueError("Invalid show nesting")
            for pair in path:
                if (
                    not isinstance(pair, list)
                    or len(pair) != 2
                    or not all(isinstance(value, str) and value for value in pair)
                ):
                    raise ValueError("Invalid show branch")
    for key in ("layers", "backgrounds", "layer_names", "clip_data"):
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
        if "clip_data" in doc:
            labels = doc["clip_data"][i]
            if not isinstance(labels, dict) or not isinstance(
                labels.get("clip", ""), str
            ):
                raise ValueError("Invalid clip name")
            if "pose" in labels:
                pose = labels["pose"]
                if (
                    not isinstance(pose, list)
                    or len(pose) != 6
                    or not valid_timing([*times[:4], 0, *pose])
                ):
                    raise ValueError("Invalid clip transform")
            groups = labels.get("groups", [])
            if not isinstance(groups, list):
                raise ValueError("Invalid layer groups")
            ranges = []
            layer_count = 1 + len(extra_rows(doc, i))
            for group in groups:
                if not isinstance(group, dict) or not isinstance(group.get("name"), str):
                    raise ValueError("Invalid group name")
                ids = group.get("members")
                if (not isinstance(ids, list) or len(ids) < 2
                        or not all(type(i) is int and 0 <= i < layer_count for i in ids)
                        or ids != list(range(ids[0], ids[-1]+1))):
                    raise ValueError("Invalid grouped layers")
                members = set(ids)
                for other in ranges:
                    if members & other and not (members < other or other < members):
                        raise ValueError("Layer groups must be separate or strictly nested")
                ranges.append(members)
            for stack in [labels.get("stack", []), *(group.get("stack") for group in groups)]:
                if not isinstance(stack, list) or any(
                    not isinstance(pair, list)
                    or len(pair) != 2
                    or not isinstance(pair[0], str)
                    or not isinstance(pair[1], list)
                    or not valid_motion(pair[1])
                    for pair in stack
                ):
                    raise ValueError("Invalid clip effects")
            if "effects" in labels:
                aliases = labels["effects"]
                tails = [times[4:]] + [row[1] for row in extra_rows(doc, i)]
                if (
                    not isinstance(aliases, list)
                    or len(aliases) != len(tails)
                    or any(
                        not isinstance(names, list)
                        or len(names) != len(motions(tail[7:]))
                        or not all(isinstance(name, str) for name in names)
                        for names, tail in zip(aliases, tails)
                    )
                ):
                    raise ValueError("Invalid effect names")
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
    if path.suffix.lower() == ".spinshow":
        from uuid import uuid4

        doc["clip_versions"] = [uuid4().hex for _ in doc["items"]]
        doc.setdefault("clip_ids", [uuid4().hex for _ in doc["items"]])
    doc["format_version"] = 1
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        temp = Path(tmp) / "package"
        members = {}
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
            for row in package_rows(doc):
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
            if path.suffix.lower() == ".spinshow" and "clip_ids" not in doc:
                doc["clip_ids"] = [
                    f"{key}-{i}" for i in range(len(doc.get("items", [])))
                ]
            validate(doc, path.suffix.lower() == ".spinclip")
            media = {}
            root = cache / key
            for row in package_rows(doc):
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
