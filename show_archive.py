"""Independent, editable show copies, with one source file per distinct asset."""

from pathlib import Path
import filecmp
import shutil
from composition import all_rows, extra_rows

from packages import write_package, load_saved
from showstore import safe_name


def matching_save(library, project):
    match = matching_archive(library, project)
    return match[0] if match else None


def matching_archive(library, project):
    """Return the exact document verified, even if the editor saves over its path."""
    for path in library.saved_paths():
        try:
            saved = load_saved(path, library)
        except Exception:
            continue
        if saved.get("cards") or project.get("cards"):
            from copy import deepcopy

            a, b = (deepcopy(doc.get("cards", {})) for doc in (saved, project))
            if a.keys() != b.keys():
                continue
            try:
                for uid in a:
                    for left, right in zip(all_rows(a[uid]), all_rows(b[uid])):
                        if filecmp.cmp(
                            left[0], library.local_source(right[0]), shallow=False
                        ):
                            left[0] = right[0]
            except OSError:
                continue
            if a != b:
                continue
        if saved.get("chains") != project.get("chains"):
            continue
        if saved.get("clip_data") != project.get("clip_data"):
            continue
        if saved.get("layer_names") != project.get("layer_names"):
            continue
        if saved.get("backgrounds") != project.get("backgrounds") or saved.get(
            "timing"
        ) != project.get("timing"):
            continue
        if not isinstance(saved.get("items"), list) or len(saved["items"]) != len(
            project["items"]
        ):
            continue
        if any(
            saved.get(key, default) != project.get(key, default)
            for key, default in (("fit", 0), ("padding", "clear"), ("snap", 0))
        ):
            continue
        try:
            if any(
                len(extra_rows(project, i)) != len(extra_rows(saved, i))
                for i in range(len(project["items"]))
            ):
                continue
            for (a, *edits), (b, *prior) in zip(all_rows(project), all_rows(saved)):
                if edits != prior:
                    break
                if a == b:
                    continue
                left = Path(library.local_source(a))
                right = Path(library.local_source(b))
                if (
                    not left.is_file()
                    or not right.is_file()
                    or not filecmp.cmp(left, right, shallow=False)
                ):
                    break
            else:
                return path, saved
        except (OSError, TypeError, ValueError, IndexError):
            continue
    return None


def copy_show(library, project, *, allow_missing=False):
    name = safe_name(project["name"])
    for n in range(1, 100000):
        title = name if n == 1 else f"{name} ({n})"
        folder = library.shows / title
        try:
            folder.mkdir(parents=True)
        except FileExistsError:
            continue
        break
    else:
        raise OSError("Could not create a unique show folder.")
    try:
        return write_package(
            folder / (title + ".spinshow"),
            project,
            library,
            allow_missing=allow_missing,
        )
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
