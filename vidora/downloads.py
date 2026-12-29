import re
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import parse_qs, urlparse

VIDEO_FORMATS = ("MP4", "MKV", "WebM")
AUDIO_FORMATS = ("MP3", "M4A", "FLAC", "WAV")
VIDEO_QUALITIES = (2160, 1440, 1080, 720, 480, 360)
AUDIO_QUALITIES = (320, 256, 192, 128)


def validate_url(url: str, playlist: bool = False) -> str:
    url = url.strip()
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        parsed.port  # Reject malformed ports before passing the link to the downloader.
    except ValueError:
        raise ValueError("invalid_url") from None
    if parsed.scheme not in ("http", "https") or parsed.username or parsed.password:
        raise ValueError("invalid_url")
    if host not in (
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
        "www.youtu.be",
    ):
        raise ValueError("invalid_url")
    query = parse_qs(parsed.query)
    if playlist:
        if not query.get("list"):
            raise ValueError("playlist_required")
    elif not (
        query.get("v")
        or (host.endswith("youtu.be") and parsed.path.strip("/"))
        or re.match(r"^/(shorts|live|embed)/[^/]+", parsed.path)
    ):
        raise ValueError("video_required")
    return url


@dataclass(frozen=True)
class DownloadRequest:
    url: str
    folder: str
    kind: str = "video"
    format: str = "MP4"
    quality: int = 1080
    playlist: bool = False
    playlist_subfolder: bool = True
    playlist_title: str = ""
    playlist_index: int | None = None
    playlist_count: int | None = None
    title: str = ""

    def validate(self):
        validate_url(self.url, self.playlist)
        formats = VIDEO_FORMATS if self.kind == "video" else AUDIO_FORMATS
        qualities = VIDEO_QUALITIES if self.kind == "video" else AUDIO_QUALITIES
        if self.kind not in ("video", "audio") or self.format not in formats or self.quality not in qualities:
            raise ValueError("invalid_options")
        if not self.folder.strip():
            raise ValueError("folder_required")
        if self.playlist_index is not None and (
            not isinstance(self.playlist_index, int)
            or self.playlist_index < 1
            or not self.playlist_title
            or self.playlist_count is None
            or self.playlist_count < self.playlist_index
        ):
            raise ValueError("invalid_options")


@dataclass(frozen=True)
class PlaylistPreviewRequest:
    url: str
    action: str = "preview"


def playlist_folder(title: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip(" .")[:80].rstrip(" .") or "Playlist"
    if re.match(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", name, re.IGNORECASE):
        name = "_" + name
    return name


def selected_requests(
    request: DownloadRequest, title: str, entries: list[dict], count: int
) -> list[DownloadRequest]:
    return [
        replace(
            request,
            url=entry["url"],
            playlist=False,
            playlist_title=title,
            playlist_index=entry["index"],
            playlist_count=count,
            title=entry["title"],
        )
        for entry in entries
        if entry.get("available", True)
    ]


def playlist_entry(entry: dict | None, position: int) -> dict:
    entry = entry or {}
    index = entry.get("playlist_index")
    index = index if isinstance(index, int) and index > 0 else position
    title = str(entry.get("title") or entry.get("id") or "")[:2000]
    identifier = str(entry.get("id") or "")
    url = (
        f"https://www.youtube.com/watch?v={identifier}"
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", identifier)
        else str(entry.get("url") or "")
    )
    try:
        validate_url(url)
        available = entry.get("availability") not in (
            "private",
            "premium_only",
            "subscriber_only",
            "needs_auth",
        )
        available = available and title not in ("[Private video]", "[Deleted video]")
    except ValueError:
        available = False
    return {"index": index, "title": title, "url": url, "available": available}


def build_options(request: DownloadRequest, ffmpeg: str, runtime: tuple[str, str] | None = None) -> dict:
    request.validate()
    root = Path(request.folder).expanduser().resolve()
    template = "%(title).140B [%(id)s].%(ext)s"
    if request.playlist:
        template = "%(playlist_index)03d - " + template
        if request.playlist_subfolder:
            template = "%(playlist_title,playlist_id).100B/" + template
    elif request.playlist_index is not None:
        template = f"{request.playlist_index:03d} - " + template
        if request.playlist_subfolder:
            template = playlist_folder(request.playlist_title).replace("%", "%%") + "/" + template
    options = {
        "paths": {"home": str(root)},
        "outtmpl": {"default": template},
        "ffmpeg_location": ffmpeg,
        "noplaylist": not request.playlist,
        "windowsfilenames": True,
        "quiet": True,
        "no_color": True,
        "noprogress": True,
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 20,
        "overwrites": False,
        "ignoreerrors": "only_download" if request.playlist else False,
        "continuedl": True,
    }
    if runtime:
        options["js_runtimes"] = {runtime[0]: {"path": runtime[1]}}
    if request.kind == "audio":
        options["format"] = "bestaudio/best"
        options["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": request.format.lower(),
                "preferredquality": str(request.quality),
            }
        ]
    else:
        height = request.quality
        if request.format == "MP4":
            options["format"] = (
                f"bv[height<={height}][ext=mp4]+ba[ext=m4a]/"
                f"b[height<={height}][ext=mp4]/bv[height<={height}]+ba/b[height<={height}]"
            )
        elif request.format == "WebM":
            options["format"] = f"bv[height<={height}][ext=webm]+ba[ext=webm]/b[height<={height}][ext=webm]"
        else:
            options["format"] = f"bv[height<={height}]+ba/b[height<={height}]"
        options["merge_output_format"] = request.format.lower()
        options["postprocessors"] = [{"key": "FFmpegVideoRemuxer", "preferedformat": request.format.lower()}]
    return options
