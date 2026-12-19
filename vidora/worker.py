"""Isolated downloader. stdout is a JSON-lines protocol consumed by the GUI."""

import json
import sys
from pathlib import Path

from .downloads import DownloadRequest, build_options
from .paths import tool


def emit(event, **payload):
    print(json.dumps({"event": event, **payload}, ensure_ascii=True), flush=True)


class Logger:
    def __init__(self):
        self.errors = 0

    def debug(self, message):
        pass

    def warning(self, message):
        emit("warning", message=str(message))

    def error(self, message):
        self.errors += 1
        emit("warning", message=str(message))


def run():
    import yt_dlp
    from yt_dlp.postprocessor import PostProcessor

    request = DownloadRequest(**json.loads(sys.stdin.readline()))
    request.validate()
    ffmpeg = tool("ffmpeg")
    if not ffmpeg or not tool("ffprobe"):
        emit("error", message="missing_ffmpeg", translated=True)
        return 1
    runtime = next(((name, path) for name in ("deno", "node") if (path := tool(name))), None)
    if not runtime:
        emit("error", message="missing_runtime", translated=True)
        return 1
    Path(request.folder).mkdir(parents=True, exist_ok=True)
    logger = Logger()
    saved = set()

    def progress(data):
        info = data.get("info_dict", {})
        total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
        emit(
            "progress",
            title=info.get("title", ""),
            downloaded=data.get("downloaded_bytes", 0),
            total=total,
            speed=data.get("speed"),
            eta=data.get("eta"),
            index=info.get("playlist_index"),
            count=info.get("playlist_count"),
            processing=data.get("status") == "finished",
        )

    class SavedFile(PostProcessor):
        def run(self, info):
            path = info.get("filepath")
            if path and Path(path).is_file() and path not in saved:
                saved.add(path)
                emit("saved", title=info.get("title", Path(path).stem), path=path)
            return [], info

    options = build_options(request, ffmpeg, runtime)
    options.update(
        logger=logger, progress_hooks=[progress], postprocessor_hooks=[lambda _: emit("processing")]
    )
    with yt_dlp.YoutubeDL(options) as downloader:
        downloader.add_post_processor(SavedFile(), when="after_move")
        downloader.extract_info(request.url, download=True)
    if logger.errors or not saved:
        emit("error", message="partial_download" if saved else "download_failed", translated=True)
        return 1
    emit("complete", count=len(saved))
    return 0


def main():
    try:
        return run()
    except Exception as error:
        emit("error", message=str(error), translated=False)
        return 1


if __name__ == "__main__":
    sys.exit(main())
