"""Local image and audiovisual conversions. Originals are never overwritten."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .paths import tool

IMAGE_FORMATS = ("PNG", "JPEG", "WebP", "BMP", "TIFF", "GIF")
MEDIA_VIDEO_FORMATS = ("MP4", "MKV", "WebM", "MOV", "AVI")
MEDIA_AUDIO_FORMATS = ("MP3", "M4A", "AAC", "FLAC", "WAV", "OGG", "OPUS")
CONVERSION_MODES = ("image", "video", "audio", "video_audio", "audio_video")


class ConversionError(Exception):
    def __init__(self, key, details=""):
        super().__init__(key)
        self.key, self.details = key, details


def formats_for(mode):
    return (
        IMAGE_FORMATS
        if mode == "image"
        else MEDIA_AUDIO_FORMATS
        if mode in ("audio", "video_audio")
        else MEDIA_VIDEO_FORMATS
    )


def default_cover():
    return Path(__file__).parent / "assets" / "cover.png"


@dataclass(frozen=True)
class ConversionRequest:
    source: str
    folder: str
    mode: str
    format: str
    quality: int = 192
    cover: str = ""
    action: str = field(default="convert", init=False)

    @property
    def title(self):
        return Path(self.source).name

    @property
    def kind(self):
        return (
            "image" if self.mode == "image" else "audio" if self.mode in ("audio", "video_audio") else "video"
        )

    def validate(self):
        if self.mode not in CONVERSION_MODES or self.format not in formats_for(self.mode):
            raise ConversionError("conversion_invalid_options")
        if not Path(self.source).is_file():
            raise ConversionError("conversion_source_missing")
        if not self.folder.strip():
            raise ConversionError("folder_required")
        qualities = (
            (80, 90, 95)
            if self.kind == "image"
            else (128, 192, 256, 320)
            if self.kind == "audio"
            else (18, 23, 28)
        )
        if self.quality not in qualities:
            raise ConversionError("conversion_invalid_options")
        if self.mode == "audio_video" and not Path(self.cover or default_cover()).is_file():
            raise ConversionError("conversion_cover_missing")


def create_work_dir(request):
    folder = Path(request.folder).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=".vidora-convert-", dir=folder))


def checked_work_dir(request, work_dir):
    path = Path(work_dir)
    root = Path(request.folder).expanduser().resolve()
    resolved = path.resolve()
    if (
        path.is_symlink()
        or resolved.parent != root
        or not resolved.name.startswith(".vidora-convert-")
        or Path(request.source).resolve().is_relative_to(resolved)
    ):
        raise ConversionError("conversion_invalid_options")
    return resolved


def cleanup_work_dir(request, work_dir):
    if work_dir:
        path = checked_work_dir(request, work_dir)
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)


def process_options():
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def probe_media(path):
    ffprobe = tool("ffprobe")
    if not ffprobe:
        raise ConversionError("missing_ffmpeg")
    try:
        result = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                str(Path(path).resolve()),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            **process_options(),
        )
        if result.returncode != 0:
            raise ConversionError("conversion_invalid_media", result.stderr[-6000:])
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        raise ConversionError("conversion_invalid_media", str(error)) from error


def media_duration(info):
    for candidate in [info.get("format", {})] + info.get("streams", []):
        try:
            value = float(candidate.get("duration", 0))
            if value > 0:
                return value
        except (TypeError, ValueError):
            pass
    return 0


def report_progress(send, request, percent):
    send(
        "progress",
        title=request.title,
        downloaded=max(0, min(99, int(percent))),
        total=100,
        processing=False,
        converted=True,
    )


def convert_image(request, target, send):
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(request.source) as original:
            original.seek(0)
            image = ImageOps.exif_transpose(original).convert("RGBA")
        report_progress(send, request, 30)
        if request.format in ("JPEG", "BMP"):
            background = Image.new("RGB", image.size, "white")
            background.paste(image, mask=image.getchannel("A"))
            image = background
        options = {"quality": request.quality} if request.format in ("JPEG", "WebP") else {}
        if request.format == "TIFF":
            options["compression"] = "tiff_deflate"
        image.save(target, format=request.format.upper(), **options)
        with Image.open(target) as result:
            result.verify()
        report_progress(send, request, 95)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
        raise ConversionError("conversion_invalid_image", str(error)) from error


def prepare_cover(request, work_dir):
    from PIL import Image, ImageOps

    try:
        with Image.open(request.cover or default_cover()) as source:
            image = ImageOps.exif_transpose(source).convert("RGBA")
            image = ImageOps.contain(image, (1280, 720), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (1280, 720), "#19151d")
        canvas.paste(image, ((1280 - image.width) // 2, (720 - image.height) // 2), image)
        output = work_dir / "cover.png"
        canvas.save(output, format="PNG")
        return output
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise ConversionError("conversion_invalid_image", str(error)) from error


def audio_arguments(fmt, bitrate):
    if fmt == "MP3":
        return ["-c:a", "libmp3lame", "-b:a", f"{bitrate}k", "-ar", "44100"]
    if fmt in ("M4A", "AAC"):
        return ["-c:a", "aac", "-b:a", f"{bitrate}k", "-ar", "48000"]
    if fmt == "FLAC":
        return ["-c:a", "flac"]
    if fmt == "WAV":
        return ["-c:a", "pcm_s24le"]
    if fmt == "OGG":
        return ["-c:a", "libvorbis", "-b:a", f"{bitrate}k", "-ar", "48000"]
    return ["-c:a", "libopus", "-b:a", f"{bitrate}k", "-ar", "48000"]


def video_arguments(fmt, quality, still=False):
    if fmt == "WebM":
        return [
            "-c:v",
            "libvpx-vp9",
            "-crf",
            str({18: 24, 23: 32, 28: 40}[quality]),
            "-b:v",
            "0",
            "-cpu-used",
            "4",
            "-row-mt",
            "1",
            "-c:a",
            "libopus",
            "-b:a",
            "192k",
            "-ar",
            "48000",
        ]
    if fmt == "AVI":
        return [
            "-c:v",
            "mpeg4",
            "-q:v",
            str({18: 2, 23: 4, 28: 7}[quality]),
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            "-ar",
            "44100",
        ]
    result = [
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        str(quality),
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
    ]
    if still:
        result.extend(["-tune", "stillimage"])
    return result


def convert_av(request, target, work_dir, send):
    ffmpeg = tool("ffmpeg")
    if not ffmpeg:
        raise ConversionError("missing_ffmpeg")
    info = probe_media(request.source)
    types = {stream.get("codec_type") for stream in info.get("streams", [])}
    required = "video" if request.mode == "video" else "audio"
    if required not in types:
        raise ConversionError("conversion_no_video" if required == "video" else "conversion_no_audio")
    duration = media_duration(info)
    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-progress", "pipe:1", "-nostats"]
    if request.mode == "audio_video":
        cover = prepare_cover(request, work_dir)
        args += [
            "-loop",
            "1",
            "-framerate",
            "2",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            str(cover),
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            str(Path(request.source).resolve()),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-shortest",
        ]
        if duration:
            args += ["-t", f"{duration:.6f}"]
    else:
        args += ["-protocol_whitelist", "file,pipe", "-i", str(Path(request.source).resolve())]
        args += ["-map", "0:a:0", "-vn"] if request.kind == "audio" else ["-map", "0:v:0", "-map", "0:a:0?"]
    args += ["-map_metadata", "-1", "-sn", "-dn"]
    if request.kind == "audio":
        args += audio_arguments(request.format, request.quality)
    else:
        args += video_arguments(request.format, request.quality, request.mode == "audio_video")
        args += ["-vf", "scale=ceil(iw/2)*2:ceil(ih/2)*2,setsar=1", "-pix_fmt", "yuv420p"]
    if request.format in ("MP4", "MOV", "M4A"):
        args += ["-movflags", "+faststart"]
    args.append(str(target))
    log_path = work_dir / "ffmpeg.log"
    with log_path.open("wb") as log:
        with subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
            encoding="utf-8",
            errors="replace",
            **process_options(),
        ) as process:
            for line in process.stdout:
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and duration:
                    try:
                        report_progress(send, request, float(value) / 1_000_000 / duration * 100)
                    except ValueError:
                        pass
            code = process.wait()
    if code != 0 or not target.is_file() or target.stat().st_size == 0:
        raise ConversionError(
            "conversion_failed", log_path.read_text(encoding="utf-8", errors="replace")[-6000:]
        )
    output_types = {stream.get("codec_type") for stream in probe_media(target).get("streams", [])}
    expected = {request.kind} | ({"audio"} if request.mode == "audio_video" else set())
    if not expected.issubset(output_types):
        raise ConversionError("conversion_failed")


def publish_output(request, temporary):
    root = Path(request.folder).expanduser().resolve()
    extension = ".jpg" if request.format == "JPEG" else "." + request.format.lower()
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(request.source).stem).strip(" .")[:120] or "Converted"
    for index in range(10001):
        suffix = f" ({index})" if index else ""
        candidate = root / f"{stem}{suffix}{extension}"
        if candidate == Path(request.source).resolve() or candidate.exists():
            continue
        try:
            # Windows rename fails if a destination appeared concurrently, preserving existing files.
            if os.name == "nt":
                os.rename(temporary, candidate)
            else:
                os.link(temporary, candidate)
                temporary.unlink()
            return candidate
        except FileExistsError:
            continue
    raise ConversionError("conversion_write_failed")


def convert_media(request, send, work_dir=None):
    request.validate()
    work_dir = checked_work_dir(request, work_dir) if work_dir else create_work_dir(request)
    try:
        extension = ".jpg" if request.format == "JPEG" else "." + request.format.lower()
        target = work_dir / ("result" + extension)
        report_progress(send, request, 0)
        if request.kind == "image":
            convert_image(request, target, send)
        else:
            convert_av(request, target, work_dir, send)
        output = publish_output(request, target)
        send("saved", title=output.name, path=str(output))
        send("complete", count=1)
        return 0
    except OSError as error:
        raise ConversionError("conversion_write_failed", str(error)) from error
    finally:
        cleanup_work_dir(request, work_dir)
