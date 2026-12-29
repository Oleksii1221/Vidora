import hashlib
import io
import json
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest
from PIL import Image

from vidora.conversions import (
    IMAGE_FORMATS,
    MEDIA_AUDIO_FORMATS,
    MEDIA_VIDEO_FORMATS,
    ConversionError,
    ConversionRequest,
    checked_work_dir,
    convert_media,
    default_cover,
    probe_media,
)
from vidora.paths import tool


@pytest.fixture
def image_source(tmp_path):
    path = tmp_path / "original.png"
    image = Image.new("RGBA", (24, 14), (255, 0, 0, 255))
    image.paste((0, 0, 0, 0), (0, 0, 8, 8))
    image.save(path)
    return path


@pytest.fixture(scope="module")
def av_sources(tmp_path_factory):
    if not tool("ffmpeg") or not tool("ffprobe"):
        pytest.skip("FFmpeg tools not installed")
    root = tmp_path_factory.mktemp("conversion-sources")
    audio, video = root / "original.wav", root / "original.mkv"
    subprocess.run(
        [
            tool("ffmpeg"),
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100",
            "-t",
            "1.5",
            "-c:a",
            "pcm_s16le",
            str(audio),
        ],
        capture_output=True,
        check=True,
    )
    subprocess.run(
        [
            tool("ffmpeg"),
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x90:rate=6",
            "-i",
            str(audio),
            "-t",
            "1.5",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(video),
        ],
        capture_output=True,
        check=True,
    )
    return audio, video


def converted(request):
    original = hashlib.sha256(Path(request.source).read_bytes()).hexdigest()
    events = []
    assert convert_media(request, lambda event, **data: events.append({"event": event, **data})) == 0
    assert hashlib.sha256(Path(request.source).read_bytes()).hexdigest() == original
    assert not list(Path(request.folder).glob(".vidora-convert-*"))
    assert events[-1] == {"event": "complete", "count": 1}
    saved = [event for event in events if event["event"] == "saved"]
    assert len(saved) == 1
    output = Path(saved[0]["path"])
    assert output.is_file() and output.stat().st_size > 0
    assert output.resolve() != Path(request.source).resolve()
    assert events[0]["event"] == "progress"
    return output


@pytest.mark.parametrize("fmt", IMAGE_FORMATS)
def test_image_formats_preserve_original_and_dimensions(image_source, tmp_path, fmt):
    path = converted(ConversionRequest(str(image_source), str(tmp_path / "output"), "image", fmt, 90))
    with Image.open(path) as image:
        assert image.format == {"WebP": "WEBP"}.get(fmt, fmt)
        assert image.size == (24, 14)
        if fmt in ("JPEG", "BMP"):
            assert min(image.convert("RGB").getpixel((0, 0))) > 230
        if fmt in ("PNG", "WebP", "TIFF"):
            assert image.convert("RGBA").getpixel((0, 0))[3] == 0


def test_image_orientation_is_applied(tmp_path):
    source = tmp_path / "rotated.jpg"
    image = Image.new("RGB", (16, 10), "red")
    exif = image.getexif()
    exif[274] = 6
    image.save(source, exif=exif)
    result = converted(ConversionRequest(str(source), str(tmp_path), "image", "PNG", 90))
    with Image.open(result) as output:
        assert output.size == (10, 16)


def test_animated_photo_uses_first_frame(tmp_path):
    source = tmp_path / "animated.gif"
    first, second = Image.new("RGB", (10, 10), "red"), Image.new("RGB", (10, 10), "blue")
    first.save(source, save_all=True, append_images=[second], duration=100, loop=0)
    result = converted(ConversionRequest(str(source), str(tmp_path), "image", "PNG", 90))
    with Image.open(result) as output:
        assert output.convert("RGB").getpixel((0, 0)) == (255, 0, 0)


@pytest.mark.parametrize("fmt", MEDIA_AUDIO_FORMATS)
def test_audio_formats(av_sources, tmp_path, fmt):
    path = converted(ConversionRequest(str(av_sources[0]), str(tmp_path), "audio", fmt, 192))
    streams = probe_media(path)["streams"]
    assert {stream["codec_type"] for stream in streams} == {"audio"}
    assert (
        streams[0]["codec_name"]
        == {
            "MP3": "mp3",
            "M4A": "aac",
            "AAC": "aac",
            "FLAC": "flac",
            "WAV": "pcm_s24le",
            "OGG": "vorbis",
            "OPUS": "opus",
        }[fmt]
    )


@pytest.mark.parametrize("fmt", MEDIA_VIDEO_FORMATS)
def test_video_formats_including_mkv_to_mp4(av_sources, tmp_path, fmt):
    path = converted(ConversionRequest(str(av_sources[1]), str(tmp_path), "video", fmt, 23))
    streams = probe_media(path)["streams"]
    assert {stream["codec_type"] for stream in streams} == {"video", "audio"}
    video = next(stream for stream in streams if stream["codec_type"] == "video")
    assert video["width"] == 160 and video["height"] == 90
    assert path.suffix == "." + fmt.lower()


@pytest.mark.parametrize("fmt", ["MP3", "FLAC", "WAV"])
def test_extract_audio_from_video(av_sources, tmp_path, fmt):
    path = converted(ConversionRequest(str(av_sources[1]), str(tmp_path), "video_audio", fmt, 192))
    assert {stream["codec_type"] for stream in probe_media(path)["streams"]} == {"audio"}


@pytest.mark.parametrize("fmt", MEDIA_VIDEO_FORMATS)
def test_audio_to_video_with_vidora_logo(av_sources, tmp_path, fmt):
    path = converted(ConversionRequest(str(av_sources[0]), str(tmp_path), "audio_video", fmt, 23))
    info = probe_media(path)
    assert {stream["codec_type"] for stream in info["streams"]} == {"video", "audio"}
    video = next(stream for stream in info["streams"] if stream["codec_type"] == "video")
    assert (video["width"], video["height"]) == (1280, 720)
    assert abs(float(info["format"]["duration"]) - 1.5) < 0.7
    if fmt == "MP4":
        frame = tmp_path / "frame.png"
        subprocess.run(
            [tool("ffmpeg"), "-v", "error", "-i", str(path), "-frames:v", "1", str(frame)],
            capture_output=True,
            check=True,
        )
        with Image.open(frame) as image:
            # A visible pink logo appears in the middle, not an empty black video.
            red, green, blue = image.convert("RGB").getpixel((500, 400))
            assert red > 140 and red > green * 1.5
    assert default_cover().is_file()


def test_audio_to_video_with_custom_portrait_image(av_sources, tmp_path):
    cover = tmp_path / "portrait.png"
    Image.new("RGBA", (20, 40), "red").save(cover)
    path = converted(
        ConversionRequest(str(av_sources[0]), str(tmp_path / "output"), "audio_video", "MP4", 23, str(cover))
    )
    frame = tmp_path / "frame.png"
    subprocess.run(
        [tool("ffmpeg"), "-v", "error", "-i", str(path), "-frames:v", "1", str(frame)],
        capture_output=True,
        check=True,
    )
    with Image.open(frame) as image:
        center = image.convert("RGB").getpixel((640, 360))
        assert center[0] > 200 and center[1] < 30


def test_existing_files_and_original_are_never_overwritten(image_source, tmp_path):
    original = image_source.read_bytes()
    request = ConversionRequest(str(image_source), str(tmp_path), "image", "PNG", 90)
    first = converted(request)
    second = converted(request)
    assert first != second and first != image_source and second != image_source
    assert image_source.read_bytes() == original
    assert first.is_file() and second.is_file()


def test_invalid_input_leaves_no_partial_output(tmp_path):
    source = tmp_path / "broken.png"
    source.write_bytes(b"not an image")
    events = []
    with pytest.raises(ConversionError, match="conversion_invalid_image"):
        convert_media(
            ConversionRequest(str(source), str(tmp_path / "output"), "image", "JPEG", 90),
            lambda event, **data: events.append(event),
        )
    assert "saved" not in events and "complete" not in events
    assert list((tmp_path / "output").iterdir()) == []
    assert source.read_bytes() == b"not an image"


def test_audio_cannot_be_used_as_video_without_cover_mode(av_sources, tmp_path):
    with pytest.raises(ConversionError, match="conversion_no_video"):
        convert_media(
            ConversionRequest(str(av_sources[0]), str(tmp_path), "video", "MP4", 23),
            lambda *args, **kwargs: None,
        )
    assert not list(tmp_path.glob(".vidora-convert-*"))


def test_cleanup_refuses_paths_outside_the_owned_work_folder(image_source, tmp_path):
    request = ConversionRequest(str(image_source), str(tmp_path), "image", "PNG", 90)
    for path in (tmp_path, tmp_path.parent, image_source):
        with pytest.raises(ConversionError):
            checked_work_dir(request, path)


def test_image_worker_action_does_not_need_network_or_media_tools(image_source, tmp_path, monkeypatch):
    from vidora import worker

    request = ConversionRequest(str(image_source), str(tmp_path / "output"), "image", "WebP", 90)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(asdict(request)) + "\n"))
    monkeypatch.setattr("vidora.conversions.tool", lambda name: None)
    events = []
    monkeypatch.setattr(worker, "emit", lambda event, **data: events.append({"event": event, **data}))
    assert worker.run() == 0
    assert events[-1]["event"] == "complete"


def test_cancel_cleans_work_files_and_preserves_source(app, image_source, tmp_path):
    from tests.test_queue import wait_until
    from vidora.queue import DownloadThread

    request = ConversionRequest(str(image_source), str(tmp_path / "output"), "image", "PNG", 90)
    script = (
        "import sys,json,time,pathlib; r=json.loads(sys.stdin.readline()); "
        'pathlib.Path(r["_work_dir"],"partial.png").write_bytes(b"partial"); '
        'print(json.dumps({"event":"progress","downloaded":1,"total":100}),flush=True); time.sleep(90)'
    )
    events = []
    thread = DownloadThread(request, [sys.executable, "-c", script])
    thread.event.connect(events.append)
    thread.start()
    wait_until(app, lambda: bool(events))
    work = thread.work_dir
    assert (work / "partial.png").is_file()
    thread.cancel()
    wait_until(app, lambda: not thread.isRunning())
    assert not work.exists() and image_source.exists()
    assert list((tmp_path / "output").iterdir()) == []


def test_cancel_real_ffmpeg_removes_partial_video(app, av_sources, tmp_path):
    from tests.test_queue import wait_until
    from vidora.queue import DownloadThread

    source = tmp_path / "long-audio.wav"
    subprocess.run(
        [
            tool("ffmpeg"),
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100",
            "-t",
            "60",
            "-c:a",
            "pcm_s16le",
            str(source),
        ],
        check=True,
        capture_output=True,
    )
    request = ConversionRequest(str(source), str(tmp_path / "output"), "audio_video", "WebM", 23)
    thread = DownloadThread(request)
    thread.start()
    wait_until(
        app, lambda: thread.work_dir is not None and (thread.work_dir / "result.webm").is_file(), timeout=15
    )
    work_dir = thread.work_dir
    thread.cancel()
    wait_until(app, lambda: not thread.isRunning())
    assert source.is_file() and not work_dir.exists()
    assert list((tmp_path / "output").iterdir()) == []
