import os
import shutil
import sys
from pathlib import Path


def resource_root() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def data_dir() -> Path:
    override = os.environ.get("VIDORA_DATA_DIR")
    path = (
        Path(override)
        if override
        else Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "Vidora"
    )
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_download_dir() -> Path:
    return Path.home() / "Downloads" / "Vidora"


def tool(name: str) -> str | None:
    filename = name + (".exe" if os.name == "nt" else "")
    bundled = resource_root() / "tools" / filename
    return str(bundled) if bundled.is_file() else shutil.which(name)
