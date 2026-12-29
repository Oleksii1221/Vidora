"""Real local HTTP downloads and FFmpeg conversions; no external services or personal files."""

import functools
import json
import shutil
import subprocess
import threading
from dataclasses import replace
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest
from yt_dlp import YoutubeDL
from yt_dlp.extractor.common import InfoExtractor

from vidora.downloads import DownloadRequest, build_options
from vidora.paths import tool
from vidora.worker import download_media

pytestmark = pytest.mark.skipif(
    not tool("ffmpeg") or not tool("ffprobe"), reason="FFmpeg tools not installed"
)


class LocalMediaIE(InfoExtractor):
    _VALID_URL = r"http://127\.0\.0\.1:\d+/(?P<id>\w+)\.(?P<ext>mp4|webm)"

    def _real_extract(self, url):
        match = self._match_valid_url(url)
        webm = match.group("ext") == "webm"
        return {
            "id": match.group("id"),
            "title": match.group("id"),
            "formats": [
                {
                    "format_id": "fixture",
                    "url": url,
                    "height": 90,
                    "ext": match.group("ext"),
                    "vcodec": "vp9" if webm else "h264",
                    "acodec": "opus" if webm else "aac",
                }
            ],
        }


@pytest.fixture(scope="module")
def media_server(tmp_path_factory):
    root = tmp_path_factory.mktemp("media-source")
    subprocess.run(
        [
            tool("ffmpeg"),
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x90:rate=10",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100",
            "-t",
            "1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(root / "first.mp4"),
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            tool("ffmpeg"),
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(root / "first.mp4"),
            "-c:v",
            "libvpx-vp9",
            "-c:a",
            "libopus",
            str(root / "first.webm"),
        ],
        check=True,
        capture_output=True,
    )
    shutil.copy(root / "first.mp4", root / "second.mp4")

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(root)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.mark.parametrize(
    "kind,fmt,quality",
    [
        ("audio", "MP3", 192),
        ("audio", "M4A", 192),
        ("audio", "FLAC", 192),
        ("audio", "WAV", 192),
        ("video", "MP4", 360),
        ("video", "MKV", 360),
        ("video", "WebM", 360),
    ],
)
def test_actual_download_and_conversion(media_server, tmp_path, kind, fmt, quality):
    request = DownloadRequest("https://youtu.be/local_fixture", str(tmp_path), kind, fmt, quality)
    options = build_options(request, tool("ffmpeg"))
    source = "first.webm" if fmt == "WebM" else "first.mp4"
    with YoutubeDL(options) as downloader:
        downloader.add_info_extractor(LocalMediaIE())
        downloader.extract_info(f"{media_server}/{source}", download=True, ie_key="LocalMedia")
    files = list(tmp_path.glob(f"*.{fmt.lower()}"))
    assert len(files) == 1
    probe = subprocess.run(
        [
            tool("ffprobe"),
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(files[0]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(probe.stdout)
    types = {stream["codec_type"] for stream in data["streams"]}
    assert types == ({"audio"} if kind == "audio" else {"video", "audio"})
    assert float(data["format"]["duration"]) > 0


@pytest.mark.parametrize("kind,fmt,quality", [("audio", "MP3", 192), ("video", "MP4", 360)])
def test_real_playlist_output_structure(media_server, tmp_path, kind, fmt, quality):
    request = DownloadRequest(
        "https://youtube.com/playlist?list=PLfixture", str(tmp_path), kind, fmt, quality, True
    )
    with YoutubeDL(build_options(request, tool("ffmpeg"))) as downloader:
        downloader.add_info_extractor(LocalMediaIE())
        downloader.process_ie_result(
            {
                "_type": "playlist",
                "id": "PLfixture",
                "title": "Local playlist",
                "extractor": "LocalMedia",
                "extractor_key": "LocalMedia",
                "entries": [
                    {"_type": "url", "url": f"{media_server}/{name}.mp4", "ie_key": "LocalMedia"}
                    for name in ("first", "second")
                ],
            },
            download=True,
        )
    files = sorted(tmp_path.rglob(f"*.{fmt.lower()}"))
    assert len(files) == 2
    assert files[0].parent.name == "Local playlist"
    assert files[0].name.startswith("001 - ")
    assert files[1].name.startswith("002 - ")


def local_downloader(media_server):
    class FixtureDownloader(YoutubeDL):
        def __init__(self, options):
            super().__init__(options)
            self.add_info_extractor(LocalMediaIE())

        def extract_info(self, url, download=True, **kwargs):
            # Production requests stay YouTube-only; all test bytes come from the local fixture server.
            name = "missing" if "missing" in url else "second" if "second" in url else "first"
            return super().extract_info(f"{media_server}/{name}.mp4", download=download, ie_key="LocalMedia")

    return FixtureDownloader


@pytest.mark.parametrize("fmt", ["MP3", "M4A", "FLAC"])
@pytest.mark.parametrize("subfolder", [False, True])
def test_production_worker_preserves_each_format_after_a_failed_track(media_server, tmp_path, fmt, subfolder):
    from yt_dlp.utils import DownloadError

    requests = [
        DownloadRequest(
            f"https://youtube.com/watch?v={name}",
            str(tmp_path),
            "audio",
            fmt,
            192,
            playlist_subfolder=subfolder,
            playlist_title="Fixture playlist",
            playlist_index=index,
            playlist_count=3,
        )
        for index, name in enumerate(("first", "missing", "second"), 1)
    ]
    results = []
    events = []
    for request in requests:
        try:
            results.append(
                download_media(
                    request,
                    tool("ffmpeg"),
                    None,
                    local_downloader(media_server),
                    lambda event, **data: events.append({"event": event, **data}),
                )
            )
        except DownloadError:
            results.append(1)
    assert results == [0, 1, 0]
    saved = [event for event in events if event["event"] == "saved"]
    assert len(saved) == 2
    assert [event["title"] for event in saved] == ["first", "second"]
    from pathlib import Path

    for event in saved:
        path = Path(event["path"])
        assert path.suffix == "." + fmt.lower()
        assert path.parent == (tmp_path / "Fixture playlist" if subfolder else tmp_path)
        probe = subprocess.run(
            [tool("ffprobe"), "-v", "error", "-show_streams", "-of", "json", str(path)],
            capture_output=True,
            text=True,
            check=True,
        )
        streams = json.loads(probe.stdout)["streams"]
        assert {stream["codec_type"] for stream in streams} == {"audio"}
        assert streams[0]["codec_name"] == {"MP3": "mp3", "M4A": "aac", "FLAC": "flac"}[fmt]
    assert not list(tmp_path.rglob("*.part"))


def test_failed_conversion_never_marks_source_as_ready_and_next_track_still_converts(
    media_server, tmp_path, monkeypatch
):
    from yt_dlp.utils import DownloadError

    from vidora.downloads import build_options as real_options

    request = DownloadRequest("https://youtube.com/watch?v=first", str(tmp_path), "audio", "MP3", 192)
    events = []

    def without_conversion(*args):
        options = real_options(*args)
        options["postprocessors"] = []  # Reproduce a pipeline that left the source container behind.
        return options

    with monkeypatch.context() as patch:
        patch.setattr("vidora.worker.build_options", without_conversion)
        with pytest.raises(DownloadError, match="requested output format"):
            download_media(
                request,
                tool("ffmpeg"),
                None,
                local_downloader(media_server),
                lambda event, **data: events.append({"event": event, **data}),
            )
    assert not any(event["event"] in ("saved", "complete") for event in events)
    next_request = replace(request, url="https://youtube.com/watch?v=second")
    assert (
        download_media(
            next_request,
            tool("ffmpeg"),
            None,
            local_downloader(media_server),
            lambda event, **data: events.append({"event": event, **data}),
        )
        == 0
    )
    saved = [event for event in events if event["event"] == "saved"]
    assert len(saved) == 1 and saved[0]["path"].endswith(".mp3")
