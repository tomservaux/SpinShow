"""Transport boundary: rehearsals have no upload or playlist-edit path."""

from pathlib import Path
from packages import load_saved
from composition import background
from show_archive import matching_archive, matching_save, copy_show
import tempfile
import json
from library import reference, DEVICE, ref_key, read_json, write_json
from display import select_item
from timeline import build, plan
from composition import (
    sequence_item,
    extra_rows,
    all_rows,
    sources as layer_sources,
    STILLS,
)
from transfer import upload, prepare, trim_playlist
from incremental import titles, signatures, prior_signatures


def stored_cues(items, entries, device=DEVICE):
    available = {key for _, key, _ in entries}
    cues = []
    for index, (path, duration, fi, fo, cross, *edits) in enumerate(items, 1):
        if not path.startswith("ms52://") or fi or fo or cross or any(edits):
            raise ValueError(
                f"Clip {index} needs rendering. The MS52 has no verified temporary slot. Use Play to preview on this PC. Nothing was uploaded."
            )
        key = ref_key(path, device)
        if key not in available:
            raise ValueError(
                f"Clip {index} is missing on the display. Refresh and try again."
            )
        cues.append((key, duration))
    if not cues:
        raise ValueError("Add a stored clip first.")
    return cues


def publication_path(library, key):
    return library.root / "Published" / (key.hex() + ".json")


def project_sequence(library, saved):
    return [
        sequence_item(
            library.local_source(row[0]),
            row[1],
            extra_rows(saved, i),
            background(saved, i),
            saved["clip_data"][i] if saved.get("clip_data") else None,
        )
        for i, row in enumerate(saved["items"])
    ]


def publish_inputs(library, project, entries, display_name, *, names=None):
    stamps = signatures(project, display_name, lambda name: Path(library.local_source(name)).open("rb"))
    keep = 0
    if entries:
        path = publication_path(library, entries[0][1])
        record = read_json(path.with_suffix(".playlist.json"))
        previous = prior_signatures(record, read_json(path), listing(entries))
        # A single-clip publication uses the show name as its first file title.
        # Preserve that name when more clips are appended to the same show.
        for old, new, title, entry in zip(previous, stamps, names or titles(project), entries):
            legacy_title = keep == 0 and len(stamps) > 1 and entry[0] == project["name"]
            if old != new or (title != entry[0] and not legacy_title):
                break
            keep += 1
    return keep, stamps


def publish_show(
    library,
    project,
    items,
    destination,
    entries,
    progress=lambda percent, stage: None,
    *,
    expected_state=None,
    replace=False,
    display_name="MS52",
    reviewed_keep=None,
):
    """Stage every changed file before changing the display."""
    if not 1 <= len(items) <= 255 or len(items) != len(project["items"]):
        raise ValueError("Publish between 1 and 255 clips.")
    if len(items) > 1 and entries and not replace:
        raise ValueError("Review the current playlist before replacing it.")
    last = -1

    def update(percent, stage):
        nonlocal last
        if percent > last:
            last = percent
            progress(percent, stage)

    update(0, "Saving show files")
    if replace and entries:
        outgoing, prior, _ = live_backup(library, entries, expected_state, display_name)
        if not prior:
            save_live_backup(library, outgoing)
    match = matching_archive(library, project)
    if match:
        archive, saved = match
    else:
        archive = copy_show(library, project)
        saved = load_saved(archive, library)
    if len(saved.get("items", [])) != len(items):
        raise ValueError("Could not verify saved show.")
    sources = project_sequence(library, saved)
    if not all(
        Path(source).is_file() for clip in sources for source, _ in layer_sources(clip)
    ):
        raise ValueError("Saved show is missing media. No files were removed.")
    fit = project["fit"] == 0
    padding = project.get("padding", "clear")
    clips, total = plan(sources)
    count = len(clips)
    if total > 600:
        raise ValueError("Choose up to ten minutes.")
    names = titles(project)
    keep, stamps = publish_inputs(library, dict(saved, name=project["name"]),
                                 entries if replace else [], display_name, names=names)
    if reviewed_keep is not None and reviewed_keep != keep:
        raise ValueError("Show changed since review. No files removed. Publish again.")
    scratch = Path(destination)
    with tempfile.TemporaryDirectory(
        dir=scratch if scratch.is_dir() else scratch.parent
    ) as temp:
        work = Path(temp)
        renders = {}
        for i, (source, start, duration, fi, fo, cross) in enumerate(clips):
            if i < keep:
                continue
            incoming = clips[i - 1][-1] if i else 0
            span = round(duration - incoming, 6)
            timing = sources[i]
            from composition import clip_fx, layer_groups

            group_motion = any(fx for _, _, fx in layer_groups(timing))
            still = not (fi or fo or cross or incoming or clip_fx(timing) or group_motion) and all(
                Path(path).suffix.lower() in STILLS and len(tail) <= 7
                for path, tail in layer_sources(timing)
            )
            # Store the overlap at the end of the outgoing file. The next file
            # begins after that overlap, keeping transitions without a show movie.
            inputs = sources[i : i + 2] if cross else [timing]
            stage = f"Preparing clip {i + 1}/{count}"
            update(1 + 28 * i // count, stage)
            frames = 1 if still else max(1, round(span * 20))
            path = build(
                inputs,
                fit,
                work / f"{i}.{'png' if still else 'mp4'}",
                "black" if padding == "clear" else padding,
                segment=(incoming, span),
                single_frame=still,
                progress=lambda n: update(
                    1 + int(28 * (i + min(1, n / frames)) / count), stage
                ),
            )
            renders[i] = path, span, names[i], frames

        staged = {}
        if keep:
            update(29, f"Keeping {keep} verified clips")
        if renders:
            update(30, "Encoding display files")
        for i, (path, span, title, frames) in renders.items():
            binary = work / f"{i}.frames"
            with binary.open("w+b") as stream:
                header, kind = prepare(
                    path,
                    span,
                    False,
                    stream,
                    prepared=True,
                    # A JPEG comment carries JSON without adding a playable entry.
                    comment=json.dumps({"display_name": display_name}).encode()
                    if i == 0
                    else b"",
                    progress=lambda n: update(
                        30 + int(24 * (i + min(1, n / frames)) / count),
                        f"Encoding clip {i + 1}/{count}",
                    ),
                )
            staged[i] = binary, header, kind

        total_bytes = sum(data.stat().st_size for data, _, _ in staged.values())
        uploaded = 0
        after = entries.copy()
        start = 65 if replace and entries else 58
        update(55, "Checking the display")

        def removed(n, total):
            update(56 + 8 * n // total, f"Removing old files • {n}/{total}")

        if not renders:
            after = trim_playlist(entries, expected_state, keep, removed)
        for i, (path, span, title, _) in renders.items():
            clearing = i == keep and replace and keep < len(entries)
            prefix = after[:keep] if clearing else after.copy()
            label = f"Uploading clip {i + 1}/{count}"

            def stage(key, message):
                if key == "send":
                    update(start + int((94 - start) * uploaded / total_bytes), label)
                elif key == "verify" and i == count - 1:
                    update(95, message)

            after, _ = upload(
                path,
                span,
                False,
                title,
                prepared=True,
                expected=after,
                expected_state=expected_state if i == keep else None,
                keep=keep if clearing else 0,
                removing=removed if clearing else None,
                payload=staged[i],
                required_bytes=total_bytes - uploaded + (count - i) * 512,
                stage=stage,
                sent=lambda n, size: update(
                    start + int((94 - start) * (uploaded + n) / total_bytes), label
                ),
            )
            if (
                len(after) != len(prefix) + 1
                or after[:-1] != prefix
                or after[-1][0] != title
                or after[-1][1] in {k for _, k, _ in prefix}
            ):
                raise ValueError(
                    f"Unexpected display order at clip {i + 1}. Refresh before retrying."
                )
            uploaded += staged[i][0].stat().st_size
            if i == count - 1:
                update(96, "Verifying playlist")
            library.retain(path, after[-1][1], label=title)

        update(97, "Recording playlist")
        new = after[-count:]
        record = publication_path(library, new[0][1])
        write_json(record, dict(saved, name=project["name"]))
        write_json(
            record.with_suffix(".playlist.json"),
            {
                "files": listing(new),
                "inputs_v1": stamps,
                "archive": str(archive),
                "display_name": display_name,
            },
        )
        update(99, "Confirming playback")
        mode = 2 if count == 1 else 1
        index = len(after) - count
        state = select_item(index, after, mode)
        if state != (mode - 1, index + 1):
            raise RuntimeError(
                "Files uploaded. Playback could not be confirmed. Refresh before retrying."
            )
        update(100, "Published")
        return after, state


def listing(entries):
    return [[title, key.hex(), duration] for title, key, duration in entries]


def active_publication(library, entries, state, *, whole=False):
    if not entries:
        return None
    first = publication_path(library, entries[0][1])
    if read_json(first.with_suffix(".playlist.json")).get("files") == listing(
        entries
    ) and read_json(first).get("items"):
        return first
    if whole and len(entries) > 1:
        return None
    # Older single-video publications may be looping within a larger playlist.
    if not state or state[0] != 1 or not 1 <= state[1] <= len(entries):
        return None
    title, key, _ = entries[state[1] - 1]
    path = publication_path(library, key)
    if len(read_json(path.with_suffix(".playlist.json")).get("files", [])) > 1:
        return None
    doc = read_json(path)
    if doc.get("name") == title and doc.get("items"):
        return path


def live_backup(library, entries, state, display_name):
    """Return a reusable editable project, a matching explicit save and missing count."""
    if not entries:
        return None, None, 0
    if not state or state[0] not in (0, 1) or not 1 <= state[1] <= len(entries):
        raise ValueError(
            "Could not identify the live show. Refresh the display and try again."
        )
    live = entries
    published = active_publication(library, entries, state, whole=True)
    project = read_json(published) if published else {}
    # Prefer the original timeline over a single flattened movie when available.
    if project and not all(
        path.startswith("ms52://") or Path(path).is_file()
        for path, _, _ in all_rows(project)
    ):
        project = {}
    if not project:
        project = dict(
            name=live[0][0] if len(live) == 1 else display_name + " playlist",
            fit=0,
            padding="clear",
            snap=0,
            items=[
                [
                    reference(library.device, key, title),
                    [max(0.15, duration), 0, 0, 0],
                    None,
                ]
                for title, key, duration in live
            ],
        )
    missing = sum(
        not Path(library.local_source(path)).is_file()
        for path, _, _ in all_rows(project)
    )
    return project, matching_save(library, project), missing


def save_live_backup(library, project):
    return copy_show(library, project, allow_missing=True)
