import re
from dataclasses import dataclass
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

    def validate(self):
        validate_url(self.url, self.playlist)
        formats = VIDEO_FORMATS if self.kind == "video" else AUDIO_FORMATS
        qualities = VIDEO_QUALITIES if self.kind == "video" else AUDIO_QUALITIES
        if self.kind not in ("video", "audio") or self.format not in formats or self.quality not in qualities:
            raise ValueError("invalid_options")
        if not self.folder.strip():
            raise ValueError("folder_required")


def build_options(request: DownloadRequest, ffmpeg: str, runtime: tuple[str, str] | None = None) -> dict:
    request.validate()
    root = Path(request.folder).expanduser().resolve()
    template = "%(title).140B [%(id)s].%(ext)s"
    if request.playlist:
        template = "%(playlist_title,playlist_id)s/%(playlist_index)03d - " + template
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
        "ignoreerrors": True if request.playlist else False,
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
