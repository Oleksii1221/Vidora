from string import Formatter

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

from vidora.i18n import Translator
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
            for page in range(4):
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
