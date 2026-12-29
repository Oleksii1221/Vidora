"""Isolated metadata/download worker. stdout is a JSON-lines protocol for the GUI."""

import json
import sys
import time
from pathlib import Path

from .downloads import DownloadRequest, build_options, playlist_entry, validate_url
from .paths import tool


def emit(event, **payload):
    print(json.dumps({"event": event, **payload}, ensure_ascii=True), flush=True)


class Logger:
    def __init__(self, send=None):
        self.errors = 0
        self.send = send or emit

    def debug(self, message):
        pass

    def warning(self, message):
        self.send("warning", message=str(message))

    def error(self, message):
        self.errors += 1
        self.warning(message)


def preview_playlist(url, downloader_class=None, send=None):
    import yt_dlp

    send = send or emit
    validate_url(url, playlist=True)
    options = {
        "quiet": True,
        "no_color": True,
        "logger": Logger(send),
        "skip_download": True,
        "extract_flat": "in_playlist",
        "lazy_playlist": True,
        "noplaylist": False,
        "ignoreerrors": False,
        "socket_timeout": 20,
        "retries": 2,
    }
    with (downloader_class or yt_dlp.YoutubeDL)(options) as downloader:
        info = downloader.extract_info(url, download=False)
        if not info or "entries" not in info:
            send("error", message="playlist_preview_failed", translated=True)
            return 1
        send("preview_info", title=info.get("title") or info.get("id") or "Playlist")
        count = 0
        for position, entry in enumerate(info["entries"], 1):
            item = playlist_entry(entry, position)
            count = max(count, item["index"])
            send("preview_entry", **item)
    send("preview_complete", count=count)
    return 0


class ProgressReporter:
    def __init__(self, request, send):
        self.request, self.send = request, send
        self.last_time = 0
        self.last_stream = None

    def __call__(self, data):
        status = data.get("status")
        if status not in ("downloading", "finished"):
            return
        info = data.get("info_dict", {})
        stream = (info.get("id"), data.get("filename"), status)
        now = time.monotonic()
        if status != "finished" and stream == self.last_stream and now - self.last_time < 0.1:
            return
        self.last_time, self.last_stream = now, stream
        self.send(
            "progress",
            title=info.get("title") or self.request.title,
            downloaded=data.get("downloaded_bytes", 0),
            total=data.get("total_bytes") or data.get("total_bytes_estimate") or 0,
            speed=data.get("speed"),
            eta=data.get("eta"),
            index=info.get("playlist_index") or self.request.playlist_index,
            count=info.get("playlist_count") or self.request.playlist_count,
            processing=status == "finished",
        )


def download_media(request, ffmpeg, runtime, downloader_class=None, send=None):
    import yt_dlp
    from yt_dlp.postprocessor import PostProcessor
    from yt_dlp.utils import PostProcessingError

    send = send or emit
    Path(request.folder).mkdir(parents=True, exist_ok=True)
    logger = Logger(send)
    saved = set()

    class SavedFile(PostProcessor):
        def run(self, info):
            path = Path(info.get("filepath") or "")
            if (
                not path.is_file()
                or path.suffix.lower() != "." + request.format.lower()
                or path.stat().st_size == 0
            ):
                raise PostProcessingError(
                    "The requested output format was not produced; the file is not marked complete."
                )
            if str(path) not in saved:
                saved.add(str(path))
                send("saved", title=info.get("title", path.stem), path=str(path))
            return [], info

    def processing(data):
        if data.get("status") == "started" and data.get("postprocessor") not in ("SavedFile", "MoveFiles"):
            send("processing")

    options = build_options(request, ffmpeg, runtime)
    options.update(
        logger=logger, progress_hooks=[ProgressReporter(request, send)], postprocessor_hooks=[processing]
    )
    with (downloader_class or yt_dlp.YoutubeDL)(options) as downloader:
        downloader.add_post_processor(SavedFile(), when="after_move")
        downloader.extract_info(request.url, download=True)
    if logger.errors or not saved:
        send("error", message="partial_download" if saved else "download_failed", translated=True)
        return 1
    send("complete", count=len(saved))
    return 0


def run():
    payload = json.loads(sys.stdin.readline())
    action = payload.pop("action", "download")
    if action == "preview":
        return preview_playlist(payload["url"])
    if action == "convert":
        from .conversions import ConversionError, ConversionRequest, convert_media

        work_dir = payload.pop("_work_dir", None)
        try:
            return convert_media(ConversionRequest(**payload), emit, work_dir)
        except ConversionError as error:
            emit("error", message=error.key, translated=True)
            if error.details:
                emit("warning", message=error.details)
            return 1
    if action != "download":
        raise ValueError("Unknown worker action")
    request = DownloadRequest(**payload)
    request.validate()
    ffmpeg = tool("ffmpeg")
    if not ffmpeg or not tool("ffprobe"):
        emit("error", message="missing_ffmpeg", translated=True)
        return 1
    runtime = next(((name, path) for name in ("deno", "node") if (path := tool(name))), None)
    if not runtime:
        emit("error", message="missing_runtime", translated=True)
        return 1
    return download_media(request, ffmpeg, runtime)


def main():
    try:
        return run()
    except Exception as error:
        emit("error", message=str(error), translated=False)
        return 1


if __name__ == "__main__":
    sys.exit(main())
