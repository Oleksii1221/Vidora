import sys
from dataclasses import replace

import pytest
from PySide6.QtCore import Qt

from tests.test_queue import wait_until
from vidora.downloads import DownloadRequest, build_options, playlist_entry, selected_requests
from vidora.i18n import Translator
from vidora.playlist_dialog import PlaylistDialog
from vidora.queue import DownloadThread
from vidora.worker import ProgressReporter, preview_playlist


def entries():
    return [
        playlist_entry({"id": f"fixture_{i:03d}", "title": title}, i)
        for i, title in enumerate(("First track", "Second track", "Third track"), 1)
    ]


def test_selected_tracks_are_independent_and_keep_original_positions(tmp_path):
    base = DownloadRequest(
        "https://youtube.com/playlist?list=PLtest", str(tmp_path), "audio", "MP3", 192, True
    )
    selected = selected_requests(base, "My playlist", [entries()[0], entries()[2]], 3)
    assert [request.playlist_index for request in selected] == [1, 3]
    assert all(not request.playlist and request.format == "MP3" for request in selected)
    assert all(build_options(request, "ffmpeg")["ignoreerrors"] is False for request in selected)
    assert [request.title for request in selected] == ["First track", "Third track"]


@pytest.mark.parametrize("subfolder", [True, False])
def test_playlist_folder_option_covers_legacy_and_selected_downloads(tmp_path, subfolder):
    base = DownloadRequest(
        "https://youtube.com/playlist?list=PLtest", str(tmp_path), playlist=True, playlist_subfolder=subfolder
    )
    single = selected_requests(base, "../Bad/name:%(title)s", [entries()[0]], 3)[0]
    for request in (base, single):
        template = build_options(request, "ffmpeg")["outtmpl"]["default"]
        assert ("/" in template) is subfolder
        assert not template.startswith(("../", "/"))
    if subfolder:
        assert "%%(title)s" in build_options(single, "ffmpeg")["outtmpl"]["default"]


def test_unavailable_entries_keep_their_positions():
    assert not playlist_entry(None, 2)["available"]
    private = playlist_entry({"id": "fixture_002", "title": "[Private video]", "availability": "private"}, 2)
    assert private["index"] == 2 and not private["available"]
    third = playlist_entry({"id": "fixture_003", "title": "Third", "playlist_index": 7}, 3)
    assert third["index"] == 7 and third["available"]


def test_preview_only_reads_metadata_and_reports_unavailable_items():
    calls = []
    events = []

    class MetadataDownloader:
        def __init__(self, options):
            assert options["skip_download"] is True
            assert options["extract_flat"] == "in_playlist"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def extract_info(self, url, download):
            calls.append(download)
            return {
                "title": "Fixture playlist",
                "entries": [
                    {"id": "fixture_001", "title": "First"},
                    None,
                    {"id": "fixture_003", "title": "Third"},
                ],
            }

    code = preview_playlist(
        "https://youtube.com/playlist?list=PLtest",
        MetadataDownloader,
        lambda event, **data: events.append({"event": event, **data}),
    )
    assert code == 0 and calls == [False]
    tracks = [event for event in events if event["event"] == "preview_entry"]
    assert [track["index"] for track in tracks] == [1, 2, 3]
    assert [track["available"] for track in tracks] == [True, False, True]
    assert events[-1] == {"event": "preview_complete", "count": 3}


@pytest.mark.parametrize("language", ["uk", "en"])
def test_dialog_selection_search_unavailable_and_folder_option(app, language):
    dialog = PlaylistDialog(
        "https://youtube.com/playlist?list=PLtest", "D:/Media", True, Translator(language), autoload=False
    )
    dialog.show()
    dialog.handle_event({"event": "preview_info", "title": "Fixture playlist"})
    for entry in entries():
        dialog.handle_event({"event": "preview_entry", **entry})
    dialog.handle_event(
        {"event": "preview_entry", "index": 4, "title": "Private", "url": "", "available": False}
    )
    assert not dialog.download_button.isEnabled()  # No incomplete list can be queued.
    dialog.handle_event({"event": "preview_complete", "count": 4})
    dialog.set_preview_result(True)
    assert dialog.download_button.isEnabled()
    assert len(dialog.selected_entries) == 3
    assert not (dialog.items.item(3).flags() & Qt.ItemIsUserCheckable)
    dialog.items.item(1).setCheckState(Qt.Unchecked)
    assert [entry["index"] for entry in dialog.selected_entries] == [1, 3]
    dialog.search.setText("Third")
    dialog.check_visible(Qt.Unchecked)
    assert [entry["index"] for entry in dialog.selected_entries] == [1]
    dialog.search.clear()
    dialog.check_visible(Qt.Unchecked)
    assert not dialog.download_button.isEnabled()
    dialog.items.item(2).setCheckState(Qt.Checked)
    dialog.subfolder.setChecked(False)
    dialog.accept()
    assert dialog.result() == PlaylistDialog.Accepted
    assert [entry["index"] for entry in dialog.selected_entries] == [3]
    assert not dialog.subfolder.isChecked()


def test_failed_preview_cannot_queue_a_partial_list(app):
    dialog = PlaylistDialog(
        "https://youtube.com/playlist?list=PLtest", "D:/Media", True, Translator("uk"), autoload=False
    )
    dialog.handle_event({"event": "preview_entry", **entries()[0]})
    dialog.handle_event({"event": "error", "message": "Network interrupted", "translated": False})
    dialog.set_preview_result(False)
    dialog.accept()
    assert not dialog.download_button.isEnabled()
    assert dialog.result() != PlaylistDialog.Accepted
    dialog.reject()


def test_progress_is_throttled_but_resets_on_every_track_and_stream(tmp_path, monkeypatch):
    monkeypatch.setattr("vidora.worker.time.monotonic", lambda: 1.0)
    events = []
    request = replace(
        DownloadRequest("https://youtu.be/fixture_001", str(tmp_path)),
        playlist_title="Fixture playlist",
        playlist_index=2,
        playlist_count=3,
    )
    reporter = ProgressReporter(request, lambda event, **data: events.append({"event": event, **data}))
    for _ in range(100):
        reporter(
            {
                "status": "downloading",
                "filename": "audio.part",
                "info_dict": {"id": "first"},
                "downloaded_bytes": 10,
                "total_bytes": 100,
            }
        )
    reporter({"status": "finished", "filename": "audio.part", "info_dict": {"id": "first"}})
    reporter({"status": "downloading", "filename": "video.part", "info_dict": {"id": "first"}})
    reporter({"status": "downloading", "filename": "audio.part", "info_dict": {"id": "second"}})
    assert len(events) == 4
    assert events[0]["index"] == 2
    assert events[1]["processing"] is True
    assert events[2]["processing"] is False and events[3]["processing"] is False


def test_cancelling_preview_stops_its_process(app):
    script = 'import sys,time,json; sys.stdin.readline(); print(json.dumps({"event":"preview_info","title":"Loading"}),flush=True); time.sleep(90)'
    threads = []

    def factory(request):
        thread = DownloadThread(request, [sys.executable, "-c", script])
        threads.append(thread)
        return thread

    dialog = PlaylistDialog(
        "https://youtube.com/playlist?list=PLtest",
        "D:/Media",
        True,
        Translator("uk"),
        autoload=False,
        thread_factory=factory,
    )
    dialog.start_preview()
    wait_until(app, lambda: dialog.playlist_title == "Loading")
    dialog.reject()
    assert not threads[0].isRunning()
    assert threads[0].process.poll() is not None
