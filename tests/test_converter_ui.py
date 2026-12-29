from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent

from tests.test_queue import wait_until
from vidora.conversions import CONVERSION_MODES, ConversionRequest, formats_for
from vidora.storage import Store
from vidora.window import Window


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / "photo.png"
    Image.new("RGBA", (20, 10), "red").save(path)
    return path


def test_converter_is_a_separate_page_with_all_modes(app, tmp_path):
    window = Window(Store(tmp_path))
    window.show()
    window.navigate(3)
    page = window.converter
    assert window.pages.count() == 5
    assert window.nav_buttons[3].text() == window.t("converter")
    for mode in CONVERSION_MODES:
        page.mode.setCurrentIndex(page.mode.findData(mode))
        assert [page.formats.itemText(i) for i in range(page.formats.count())] == list(formats_for(mode))
        assert page.cover_box.isHidden() is (mode != "audio_video")
    window.close()


def test_converter_draft_survives_language_and_theme_changes(app, tmp_path, photo):
    window = Window(Store(tmp_path))
    window.converter.mode.setCurrentIndex(window.converter.mode.findData("audio_video"))
    window.converter.formats.setCurrentText("MKV")
    window.converter.add_files([str(photo), str(photo)])
    window.converter.cover_path = str(photo)
    for language in ("en", "uk"):
        for theme in ("light", "dark"):
            window.preference("language", language)
            window.preference("theme", theme)
            assert window.converter.files.count() == 1
            assert window.converter.files.item(0).data(256) == str(photo.resolve())
            assert window.converter.mode.currentData() == "audio_video"
            assert window.converter.formats.currentText() == "MKV"
            assert window.converter.cover_path == str(photo)
    window.close()


def test_empty_or_missing_sources_do_not_start_jobs(app, tmp_path):
    window = Window(Store(tmp_path))
    page = window.converter
    page.submit()
    assert page.notice.text() == window.t("conversion_choose_files")
    assert not window.queue.jobs
    page.add_files([str(tmp_path / "missing.png")])
    page.submit()
    assert page.notice.text() == window.t("conversion_source_missing")
    assert not window.queue.jobs
    window.close()


def test_converter_submits_individual_jobs_and_opens_queue(app, tmp_path, photo):
    window = Window(Store(tmp_path))
    window.queue.closing = True
    page = window.converter
    page.folder.setText(str(tmp_path / "output"))
    page.formats.setCurrentText("JPEG")
    page.add_files([str(photo)])
    page.submit()
    assert window.pages.currentIndex() == 1
    assert len(window.queue.jobs) == 1
    request = window.queue.jobs[0].request
    assert isinstance(request, ConversionRequest) and request.format == "JPEG"
    assert page.files.count() == 0
    row = window.all_jobs.itemAt(0).widget()
    assert window.t("conversion_job") in row.meta.text()
    window.confirm = lambda *args: True
    window.close()


def test_real_background_image_conversion_reaches_library(app, tmp_path, photo):
    window = Window(Store(tmp_path))
    window.converter.folder.setText(str(tmp_path / "output"))
    window.converter.formats.setCurrentText("WebP")
    window.converter.add_files([str(photo)])
    window.converter.submit()
    job = window.queue.jobs[0]
    wait_until(app, lambda: window.queue.thread is None and job.status in ("completed", "failed"), timeout=20)
    assert job.status == "completed", job.details
    assert len(window.store.history) == 1
    assert window.store.history[0]["kind"] == "image"
    with Image.open(window.store.history[0]["path"]) as image:
        assert image.format == "WEBP"
    assert photo.exists()
    assert not list((tmp_path / "output").glob(".vidora-convert-*"))
    assert Path(job.files[0]).is_file()
    window.close()


def drag_files(app, target, urls):
    mime = QMimeData()
    mime.setUrls(urls)
    actions = Qt.CopyAction | Qt.MoveAction
    enter = QDragEnterEvent(QPointF(20, 20), actions, mime, Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(target, enter)
    move = QDragMoveEvent(QPointF(20, 20), actions, mime, Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(target, move)
    drop = QDropEvent(QPointF(20, 20), actions, mime, Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(target, drop)
    return enter, move, drop


@pytest.mark.parametrize("drop_target", ["viewport", "page", "format", "window"])
def test_dragging_multiple_files_adds_them_without_duplicates_or_moving_originals(
    app, tmp_path, photo, drop_target
):
    second = tmp_path / "another video.mp4"
    second.write_bytes(b"local video fixture")
    window = Window(Store(tmp_path))
    window.show()
    window.navigate(3)
    app.processEvents()
    page = window.converter
    targets = {"viewport": page.files.viewport(), "page": page, "format": page.formats, "window": window}
    urls = [QUrl.fromLocalFile(str(path)) for path in (photo, second, tmp_path, photo)]
    urls.append(QUrl("https://example.com/remote.mp4"))
    enter, move, drop = drag_files(app, targets[drop_target], urls)
    assert enter.isAccepted() and move.isAccepted() and drop.isAccepted()
    assert drop.dropAction() == Qt.CopyAction
    assert page.files.count() == 2
    assert page.files.item(0).data(Qt.UserRole) == str(photo.resolve())
    assert page.files.item(1).data(Qt.UserRole) == str(second.resolve())
    assert page.count.text() == window.t("conversion_file_count", count=2)
    assert page.files.property("dropActive") is False
    drag_files(app, targets[drop_target], urls)
    assert page.files.count() == 2
    assert photo.is_file() and second.read_bytes() == b"local video fixture"
    window.close()


def test_non_file_drops_are_ignored_and_hover_highlight_clears(app, tmp_path, photo):
    window = Window(Store(tmp_path))
    window.show()
    window.navigate(3)
    app.processEvents()
    page = window.converter
    target = page.files.viewport()
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(photo))])
    enter = QDragEnterEvent(QPointF(20, 20), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(target, enter)
    assert enter.isAccepted() and page.files.property("dropActive") is True
    app.sendEvent(target, QDragLeaveEvent())
    assert page.files.property("dropActive") is False
    for urls in (
        [QUrl.fromLocalFile(str(tmp_path))],
        [QUrl("https://example.com/photo.png")],
        [QUrl.fromLocalFile(str(tmp_path / "missing.png"))],
    ):
        enter, _, drop = drag_files(app, target, urls)
        assert not enter.isAccepted() and not drop.isAccepted()
    assert page.files.count() == 0
    window.navigate(0)
    enter, _, _ = drag_files(app, window, [QUrl.fromLocalFile(str(photo))])
    assert not enter.isAccepted() and page.files.count() == 0
    window.close()
