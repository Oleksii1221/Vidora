from pathlib import Path

import yaml
from PySide6.QtCore import QLibraryInfo, QTranslator


class Translator:
    def __init__(self, language="uk"):
        self.language = language
        self.strings = yaml.safe_load(
            (Path(__file__).parent / "locales" / f"{language}.yml").read_text(encoding="utf-8")
        )

    def __call__(self, key, **values):
        return self.strings[key].format(**values)


def apply_qt_translation(app, language):
    previous = getattr(app, "_vidora_translator", None)
    if previous is not None:
        app.removeTranslator(previous)
    translator = QTranslator(app)
    if language == "uk":
        translator.load("qtbase_uk", QLibraryInfo.path(QLibraryInfo.TranslationsPath))
        app.installTranslator(translator)
    app._vidora_translator = translator
    if previous is not None:
        previous.deleteLater()
