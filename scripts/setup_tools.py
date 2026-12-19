"""Fetch portable media tools from their publishers, verifying published SHA-256."""

import hashlib
import json
import platform
import re
import shutil
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"


def fetch(url):
    return urlopen(Request(url, headers={"User-Agent": "Vidora-Setup"}), timeout=120)


def install_archive(url, checksum_url, names, expected=None):
    print(f"Downloading {', '.join(names)}…", flush=True)
    if not expected:
        text = fetch(checksum_url).read().decode()
        checksums = re.findall(r"\b[0-9a-fA-F]{64}\b", text)
        expected = checksums[0].lower() if len(checksums) == 1 else ""
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        raise RuntimeError("Invalid publisher checksum")
    with tempfile.TemporaryDirectory(prefix="vidora-tools-") as temp:
        archive = Path(temp) / "tools.zip"
        digest = hashlib.sha256()
        with fetch(url) as response, archive.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise RuntimeError("Publisher checksum mismatch; download discarded")
        with ZipFile(archive) as bundle:
            for name in names:
                member = next((x for x in bundle.namelist() if Path(x).name == name), None)
                if member is None:
                    raise RuntimeError(f"{name} not found in publisher archive")
                target = TOOLS / name
                temporary = target.with_suffix(".tmp")
                with bundle.open(member) as source, temporary.open("wb") as output:
                    shutil.copyfileobj(source, output)
                temporary.replace(target)
        # Retain upstream license/readme material alongside each dependency.
        with ZipFile(archive) as bundle:
            for member in bundle.namelist():
                if Path(member).name.lower().startswith(
                    ("license", "copying", "readme")
                ) and not member.endswith("/"):
                    target = (
                        TOOLS
                        / "licenses"
                        / ("ffmpeg" if "ffmpeg.exe" in names else "deno")
                        / Path(member).name
                    )
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(bundle.read(member))


def main():
    if platform.system() != "Windows" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise SystemExit(
            "This setup script supports Windows x64. Install FFmpeg, FFprobe and Deno via your package manager."
        )
    TOOLS.mkdir(exist_ok=True)
    if not all((TOOLS / name).is_file() for name in ("ffmpeg.exe", "ffprobe.exe")):
        release = json.load(fetch("https://api.github.com/repos/GyanD/codexffmpeg/releases/latest"))
        asset = next(x for x in release["assets"] if x["name"].endswith("-essentials_build.zip"))
        digest = asset.get("digest", "").removeprefix("sha256:")
        install_archive(
            asset["browser_download_url"],
            "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip.sha256",
            ("ffmpeg.exe", "ffprobe.exe"),
            expected=digest or None,
        )
    if not (TOOLS / "deno.exe").is_file():
        release = json.load(fetch("https://api.github.com/repos/denoland/deno/releases/latest"))
        name = "deno-x86_64-pc-windows-msvc.zip"
        assets = {asset["name"]: asset["browser_download_url"] for asset in release["assets"]}
        install_archive(assets[name], assets[name + ".sha256sum"], ("deno.exe",))
        license_path = TOOLS / "licenses" / "deno" / "LICENSE.md"
        license_path.parent.mkdir(parents=True, exist_ok=True)
        license_path.write_bytes(
            fetch(f"https://raw.githubusercontent.com/denoland/deno/{release['tag_name']}/LICENSE.md").read()
        )
    print("FFmpeg, FFprobe and Deno are ready.", flush=True)


if __name__ == "__main__":
    main()
