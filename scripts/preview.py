"""Render all local themes/languages without reading the real user profile."""

import os
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows" if os.name == "nt" else "offscreen")

from PySide6.QtWidgets import QApplication

from vidora.storage import Store
from vidora.window import Window

app = QApplication([])
app.setStyle("Fusion")
output = Path("artifacts")
output.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as temp:
    store = Store(Path(temp))
    store.settings["folder"] = "D:/Media/Vidora"
    window = Window(store)
    window.show()
    for language in ("uk", "en"):
        for theme in ("light", "dark"):
            window.preference("language", language)
            window.preference("theme", theme)
            for page in range(4):
                window.navigate(page)
                app.processEvents()
                window.grab().save(str(output / f"{language}-{theme}-{page}.png"))
    window.close()
