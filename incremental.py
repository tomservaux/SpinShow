"""Identify a verified leading run of files that can stay on the MS52."""

from pathlib import Path
import hashlib
import json
import zipfile

from composition import extra_rows, background
from packages import metadata
from timeline import plan


def titles(project):
    names = []
    for i, (path, _, _) in enumerate(project["items"]):
        label = (
            path.split("/", 3)[-1] if path.startswith("ms52://") else Path(path).stem
        )
        if project.get("clip_data"):
            label = project["clip_data"][i].get("clip") or label
        title = project["name"] if len(project["items"]) == 1 else f"{i + 1:03} {label}"
        names.append(title.encode()[:90].decode(errors="ignore").strip())
    return names


def signatures(project, display_name, open_file):
    """Version 1. Hash source bytes, rendering settings and overlap dependencies."""
    digests = {}

    def layer(row):
        name, timing, _ = row
        if name not in digests:
            with open_file(name) as stream:
                digests[name] = hashlib.file_digest(stream, "sha256").hexdigest()
        return (Path(name).suffix.lower(), digests[name], timing)

    def digest(value):
        return hashlib.sha256(
            json.dumps(
                value, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode()
        ).hexdigest()

    clips, _ = plan([(path, *timing) for path, timing, _ in project["items"]])
    base = []
    for i, row in enumerate(project["items"]):
        settings = project["clip_data"][i] if project.get("clip_data") else {}
        base.append(
            digest(
                [
                    project["fit"],
                    project.get("padding", "clear"),
                    background(project, i),
                    settings,
                    layer(row),
                    [layer(x) for x in extra_rows(project, i)],
                ]
            )
        )
    return [
        digest(
            [
                value,
                display_name if not i else None,
                float(clips[i - 1][-1]) if i else 0.0,
                float(clip[-1]),
                base[i + 1] if clip[-1] else None,
            ]
        )
        for i, (clip, value) in enumerate(zip(clips, base))
    ]


def prior_signatures(record, published, listing):
    if record.get("files") != listing:
        return []
    if "inputs_v1" in record:
        values = record["inputs_v1"]
        return (
            values if isinstance(values, list) and len(values) == len(listing) else []
        )
    # v0.1.5 and earlier unpacked portable shows into a folder named for the
    # archive digest. Verify that exact archive before trusting its original media.
    try:
        archive = Path(record["archive"])
        if archive.suffix.lower() != ".spinshow":
            return []
        with archive.open("rb") as stream:
            key = hashlib.file_digest(stream, "sha256").hexdigest()
            if not published["items"] or any(
                Path(row[0]).parent.parent.name != key for row in published["items"]
            ):
                return []
            stream.seek(0)
            doc = metadata(stream)
            if len(doc["items"]) != len(listing):
                return []
            with zipfile.ZipFile(stream) as z:
                return signatures(doc, record["display_name"], z.open)
    except (OSError, ValueError, TypeError, KeyError, IndexError, zipfile.BadZipFile):
        return []
