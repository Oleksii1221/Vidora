from dataclasses import replace

import pytest

from vidora.downloads import DownloadRequest, build_options, validate_url


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=BaW_jenozKc",
        "https://youtu.be/BaW_jenozKc",
        "https://music.youtube.com/watch?v=BaW_jenozKc",
        "https://www.youtube.com/shorts/abc",
        "https://www.youtube.com/live/abc",
    ],
)
def test_youtube_links(url):
    assert validate_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "file:///secret",
        "https://youtube.com.evil.test/watch?v=x",
        "https://example.com/watch?v=x",
        "https://youtube.com@evil.test/watch?v=x",
        "https://u:p@youtube.com/watch?v=x",
        "",
        "https://youtube.com/",
        "https://[",
        "https://youtube.com:abc/watch?v=x",
    ],
)
def test_reject_unrelated_or_non_video_links(url):
    with pytest.raises(ValueError):
        validate_url(url)


def test_playlist_is_independent_of_output_type(tmp_path):
    base = DownloadRequest("https://www.youtube.com/watch?v=abc&list=PLtest", str(tmp_path))
    single = build_options(base, "ffmpeg")
    audio_list = build_options(
        replace(base, kind="audio", format="MP3", quality=320, playlist=True), "ffmpeg"
    )
    video_list = build_options(replace(base, playlist=True), "ffmpeg")
    assert single["noplaylist"] is True
    assert audio_list["noplaylist"] is False
    assert video_list["noplaylist"] is False
    assert "playlist_index" in audio_list["outtmpl"]["default"]
    assert audio_list["postprocessors"][0]["preferredcodec"] == "mp3"
    assert "height<=1080" in video_list["format"]


@pytest.mark.parametrize("fmt", ["MP3", "M4A", "FLAC", "WAV"])
def test_audio_conversion(fmt, tmp_path):
    req = DownloadRequest("https://youtu.be/abc", str(tmp_path), "audio", fmt, 192)
    options = build_options(req, "ffmpeg", ("deno", "deno.exe"))
    assert options["postprocessors"][0]["preferredcodec"] == fmt.lower()
    assert options["js_runtimes"] == {"deno": {"path": "deno.exe"}}
    assert options["overwrites"] is False
    assert options.get("nocheckcertificate", False) is False


def test_playlist_requires_playlist_link():
    with pytest.raises(ValueError, match="playlist_required"):
        validate_url("https://youtu.be/abc", playlist=True)
