"""Per-show working copies. Explicit saves always have a separate filename."""

from pathlib import Path
from library import read_json, write_json


def safe_name(title):
    text = "".join(
        c if c.isprintable() and c not in '<>:"/\\|?*' else "-" for c in title
    )
    return text.strip(" .")[:56] or "My show"


class ShowStore:
    def __init__(self, root):
        self.root = Path(root)
        self.pointer = self.root / ".last-show.json"
        self.folder = None
        self.title = None
        self.previous = None

    def last(self):
        name = read_json(self.pointer).get("folder")
        if (
            not isinstance(name, str)
            or not name
            or name in (".", "..")
            or Path(name).name != name
        ):
            return None
        path = self.root / name / "Working copy.json"
        if path.is_file() and not path.parent.is_symlink():
            return path

    def opened(self, path, project):
        parent = Path(path).parent
        self.previous = None
        self.title = safe_name(project.get("name", ""))
        self.folder = None
        if parent.parent == self.root and not parent.is_symlink():
            self.folder = parent

    def directory(self, project):
        name = safe_name(project["name"])
        if self.folder and self.title == name:
            return self.folder
        candidate = self.root / name
        number = 1
        while candidate.exists() or candidate.is_symlink():
            working = read_json(candidate / "Working copy.json")
            if (
                not candidate.is_symlink()
                and working.get("items") == project["items"]
                and working.get("name") == project["name"]
                and all(working.get(k) == v for k, v in project.items())
            ):
                break
            number += 1
            candidate = self.root / f"{name} ({number})"
        candidate.mkdir(parents=True, exist_ok=True)
        self.folder = candidate
        self.title = name
        return candidate

    def save(self, project, row):
        if not self.folder and not project["items"] and not project["name"]:
            return
        data = dict(project, selected_row=row)
        if data == self.previous:
            return
        folder = self.directory(project)
        write_json(folder / "Working copy.json", data)
        write_json(self.pointer, {"folder": folder.name})
        self.previous = data
