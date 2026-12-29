"""Render all local themes/languages without reading the real user profile."""

import os
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows" if os.name == "nt" else "offscreen")

from PySide6.QtWidgets import QApplication

from vidora.playlist_dialog import PlaylistDialog
from vidora.storage import Store
from vidora.window import Window

app = QApplication([])
app.setStyle("Fusion")
output = Path("artifacts")
output.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as temp:
    store = Store(Path(temp))
    store.settings["folder"] = "D:/Media/Vidora"
    store.settings["converter_folder"] = "D:/Media/Converted"
    window = Window(store)
    window.show()
    for language in ("uk", "en"):
        for theme in ("light", "dark"):
            window.preference("language", language)
            window.preference("theme", theme)
            for page in range(5):
                window.navigate(page)
                app.processEvents()
                window.grab().save(str(output / f"{language}-{theme}-{page}.png"))
            window.navigate(3)
            window.converter.mode.setCurrentIndex(window.converter.mode.findData("audio_video"))
            app.processEvents()
            window.grab().save(str(output / f"{language}-{theme}-audio-video.png"))
            dialog = PlaylistDialog(
                "https://youtube.com/playlist?list=PLfixture",
                "D:/Media/Vidora",
                True,
                window.t,
                window,
                autoload=False,
            )
            dialog.handle_event({"event": "preview_info", "title": "Vidora · Audio tests"})
            for index, title in enumerate(
                ("First audio test", "Second audio test", "Third audio test", "Unavailable"), 1
            ):
                dialog.handle_event(
                    {
                        "event": "preview_entry",
                        "index": index,
                        "title": title,
                        "url": "https://youtu.be/fixture_001",
                        "available": index != 4,
                    }
                )
            dialog.handle_event({"event": "preview_complete", "count": 4})
            dialog.set_preview_result(True)
            dialog.show()
            app.processEvents()
            dialog.grab().save(str(output / f"{language}-{theme}-playlist.png"))
            dialog.reject()
            dialog.deleteLater()
    window.close()
