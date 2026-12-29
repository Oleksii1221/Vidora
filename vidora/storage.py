import json
from pathlib import Path

from .paths import data_dir, default_download_dir


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


class Store:
    def __init__(self, root: Path | None = None):
        self.root = root or data_dir()
        raw = read_json(self.root / "settings.json", {})
        raw = raw if isinstance(raw, dict) else {}
        self.settings = {
            "language": raw.get("language") if raw.get("language") in ("uk", "en") else "uk",
            "theme": raw.get("theme") if raw.get("theme") in ("light", "dark") else "light",
            "folder": raw.get("folder")
            if isinstance(raw.get("folder"), str) and raw["folder"]
            else str(default_download_dir()),
            "playlist_subfolder": raw.get("playlist_subfolder")
            if isinstance(raw.get("playlist_subfolder"), bool)
            else True,
            "converter_folder": raw.get("converter_folder")
            if isinstance(raw.get("converter_folder"), str) and raw["converter_folder"]
            else str(default_download_dir() / "Converted"),
        }
        history = read_json(self.root / "history.json", [])
        self.history = (
            [x for x in history if isinstance(x, dict) and isinstance(x.get("path"), str)]
            if isinstance(history, list)
            else []
        )

    def save_settings(self):
        write_json(self.root / "settings.json", self.settings)

    def add_file(self, title: str, path: str, kind: str):
        self.history = [x for x in self.history if x["path"] != path]
        self.history.insert(0, {"title": title, "path": path, "kind": kind})
        self.history = self.history[:2000]
        write_json(self.root / "history.json", self.history)

    def clear_history(self):
        write_json(self.root / "history.json", [])
        self.history = []
