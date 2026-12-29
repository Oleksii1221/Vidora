from string import Formatter

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

from vidora.downloads import DownloadRequest, playlist_entry
from vidora.i18n import Translator
from vidora.playlist_dialog import PlaylistDialog
from vidora.storage import Store
from vidora.window import Window


def test_translation_parity_and_placeholders():
    uk, en = Translator("uk").strings, Translator("en").strings
    assert uk.keys() == en.keys()
    for key in uk:
        assert isinstance(key, str)
        assert isinstance(uk[key], str) and isinstance(en[key], str)

        def fields(value):
            return {name for _, name, _, _ in Formatter().parse(value) if name}

        assert fields(uk[key]) == fields(en[key])


def test_languages_themes_navigation_and_draft_survive(app, tmp_path):
    window = Window(Store(tmp_path))
    window.show()
    window.url.setText("https://youtu.be/abc")
    window.playlist.setChecked(True)
    window.set_kind("audio")
    window.formats.setCurrentText("FLAC")
    for language in ("en", "uk"):
        for theme in ("dark", "light"):
            window.preference("language", language)
            window.preference("theme", theme)
            assert window.url.text() == "https://youtu.be/abc"
            assert window.playlist.isChecked()
            assert window.formats.currentText() == "FLAC"
            for page in range(5):
                window.navigate(page)
                app.processEvents()
                assert window.pages.currentIndex() == page
            assert window.t("yes") in ("Yes", "Так")
            assert QCoreApplication.translate("QPlatformTheme", "Cancel") == window.t("cancel")
    window.close()
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def test_invalid_link_stays_out_of_queue(app, tmp_path):
    window = Window(Store(tmp_path))
    window.url.setText("https://example.com/watch?v=x")
    window.submit()
    assert not window.queue.jobs
    assert window.notice.text() == window.t("invalid_url")
    window.close()


def test_selected_playlist_submission_queues_only_checked_tracks_and_remembers_folder_option(
    app, tmp_path, monkeypatch
):
    class ChosenTracksDialog(PlaylistDialog):
        def __init__(self, url, folder, subfolder, translator, parent):
            super().__init__(url, folder, subfolder, translator, parent, autoload=False)
            self.handle_event({"event": "preview_info", "title": "Fixture playlist"})
            for index in (1, 2, 3):
                self.handle_event(
                    {
                        "event": "preview_entry",
                        **playlist_entry({"id": f"fixture_{index:03d}", "title": f"Track {index}"}, index),
                    }
                )
            self.handle_event({"event": "preview_complete", "count": 3})
            self.set_preview_result(True)
            from PySide6.QtCore import Qt

            self.items.item(1).setCheckState(Qt.Unchecked)
            self.subfolder.setChecked(False)

        def exec(self):
            self.accept()
            return self.result()

    monkeypatch.setattr("vidora.window.PlaylistDialog", ChosenTracksDialog)
    monkeypatch.setattr("vidora.window.tool", lambda name: name)
    window = Window(Store(tmp_path))
    window.store.settings["folder"] = str(tmp_path / "media")
    window.queue.closing = True  # Inspect submission without starting any network work.
    window.set_kind("audio")
    window.url.setText("https://youtube.com/playlist?list=PLfixture")
    window.playlist.setChecked(True)
    assert window.download_button.text() == window.t("select_tracks")
    window.submit()
    assert [job.request.playlist_index for job in window.queue.jobs] == [1, 3]
    assert all(job.request.format == "MP3" and not job.request.playlist for job in window.queue.jobs)
    assert all(not job.request.playlist_subfolder for job in window.queue.jobs)
    assert Store(tmp_path).settings["playlist_subfolder"] is False
    assert window.pages.currentIndex() == 1 and window.url.text() == ""
    window.confirm = lambda *args: True
    window.close()


def test_home_queue_follows_the_active_track_and_queued_tracks_can_be_skipped(app, tmp_path):
    window = Window(Store(tmp_path))
    window.queue.closing = True
    requests = [
        DownloadRequest("https://youtu.be/fixture_001", str(tmp_path), title=f"Track {i}") for i in range(4)
    ]
    jobs = window.queue.add_many(requests)
    first_all_row = window.all_jobs.itemAt(0).widget()
    jobs[0].status = "completed"
    window.update_job(jobs[0].id)
    assert [window.home_jobs.itemAt(i).widget().job.id for i in range(3)] == [job.id for job in jobs[1:]]
    assert window.all_jobs.itemAt(0).widget() is first_all_row
    window.all_jobs.itemAt(2).widget().activate()
    assert jobs[2].status == "skipped"
    assert jobs[1].status == "queued" and jobs[3].status == "queued"
    window.confirm = lambda *args: True
    window.close()
