import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .conversions import CONVERSION_MODES, ConversionError, ConversionRequest, formats_for
from .paths import tool


def caption(text, name=None):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    if name:
        widget.setObjectName(name)
    return widget


def card():
    widget = QFrame()
    widget.setObjectName("card")
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(24, 24, 24, 24)
    layout.setSpacing(14)
    return widget, layout


class ConverterFilesList(QListWidget):
    def __init__(self, translator):
        super().__init__()
        self.t = translator
        self.setProperty("dropActive", False)
        self.setAccessibleDescription(self.t("conversion_drop_hint"))

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.count():
            active = bool(self.property("dropActive"))
            painter = QPainter(self.viewport())
            painter.setPen(self.palette().color(QPalette.Highlight if active else QPalette.PlaceholderText))
            painter.drawText(
                self.viewport().rect().adjusted(18, 10, -18, -10),
                Qt.AlignCenter | Qt.TextWordWrap,
                self.t("conversion_drop_release" if active else "conversion_drop_hint"),
            )


class ConverterPage(QWidget):
    submitted = Signal(list)

    def __init__(self, translator, store, parent=None):
        super().__init__(parent)
        self.t, self.store = translator, store
        self.cover_path = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(22)
        layout.addWidget(caption(self.t("converter_title"), "pageTitle"))
        layout.addWidget(caption(self.t("converter_description"), "muted"))
        source_card, source = card()
        source.addWidget(caption(self.t("conversion_mode"), "heading"))
        self.mode = QComboBox()
        self.mode.setAccessibleName(self.t("conversion_mode"))
        for mode in CONVERSION_MODES:
            self.mode.addItem(self.t("mode_" + mode), mode)
        self.mode.currentIndexChanged.connect(self.change_mode)
        source.addWidget(self.mode)
        actions = QHBoxLayout()
        actions.addWidget(self.button("add_files", self.choose_files))
        actions.addWidget(self.button("remove_selected", self.remove_selected))
        actions.addWidget(self.button("clear_list", self.clear_files))
        actions.addStretch()
        self.count = caption("", "muted")
        actions.addWidget(self.count)
        source.addLayout(actions)
        self.files = ConverterFilesList(self.t)
        self.files.setAccessibleName(self.t("conversion_sources"))
        self.files.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.files.setMinimumHeight(100)
        self.files.setMaximumHeight(160)
        source.addWidget(self.files)
        source.addWidget(caption(self.t("conversion_originals_hint"), "muted"))
        layout.addWidget(source_card)

        settings_card, settings = card()
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.addWidget(caption(self.t("format"), "section"), 0, 0)
        grid.addWidget(caption(self.t("quality"), "section"), 0, 1)
        self.formats, self.quality = QComboBox(), QComboBox()
        self.formats.setAccessibleName(self.t("format"))
        self.quality.setAccessibleName(self.t("quality"))
        self.formats.currentTextChanged.connect(self.update_quality)
        grid.addWidget(self.formats, 1, 0)
        grid.addWidget(self.quality, 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        settings.addLayout(grid)
        self.cover_box = QFrame()
        cover = QVBoxLayout(self.cover_box)
        cover.setContentsMargins(0, 0, 0, 0)
        cover.addWidget(caption(self.t("conversion_cover"), "section"))
        cover_row = QHBoxLayout()
        self.cover_display = QLineEdit(self.t("app_logo"))
        self.cover_display.setReadOnly(True)
        self.cover_display.setAccessibleName(self.t("conversion_cover"))
        cover_row.addWidget(self.cover_display, 1)
        cover_row.addWidget(self.button("choose_image", self.choose_cover))
        cover_row.addWidget(self.button("use_app_logo", self.reset_cover))
        cover.addLayout(cover_row)
        settings.addWidget(self.cover_box)
        settings.addWidget(caption(self.t("folder"), "section"))
        folder_row = QHBoxLayout()
        self.folder = QLineEdit(self.store.settings["converter_folder"])
        self.folder.setReadOnly(True)
        self.folder.setAccessibleName(self.t("folder"))
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(self.button("choose_folder", self.choose_folder))
        settings.addLayout(folder_row)
        self.hint = caption("", "muted")
        settings.addWidget(self.hint)
        self.notice = caption("", "danger")
        self.notice.hide()
        settings.addWidget(self.notice)
        start_row = QHBoxLayout()
        start_row.addStretch()
        self.start_button = self.button("convert_files", self.submit)
        self.start_button.setObjectName("primary")
        start_row.addWidget(self.start_button)
        settings.addLayout(start_row)
        layout.addWidget(settings_card)
        self.change_mode()
        self.update_count()
        # Item-view viewports and text fields otherwise handle or reject drops before the page sees them.
        for target in [self, *self.findChildren(QWidget), self.window()]:
            target.setAcceptDrops(True)
            target.installEventFilter(self)

    def set_drop_active(self, active):
        if bool(self.files.property("dropActive")) != active:
            self.files.setProperty("dropActive", active)
            self.files.style().unpolish(self.files)
            self.files.style().polish(self.files)
            self.files.update()
            self.files.viewport().update()

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.DragLeave:
            self.set_drop_active(False)
            event.accept()
            return True
        if kind not in (QEvent.DragEnter, QEvent.DragMove, QEvent.Drop) or not self.isVisible():
            return super().eventFilter(watched, event)
        paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile() and Path(url.toLocalFile()).is_file()
        ]
        if not paths:
            self.set_drop_active(False)
            event.ignore()
            return True
        if kind == QEvent.Drop:
            self.add_files(paths)
            self.set_drop_active(False)
        else:
            self.set_drop_active(True)
        # Register the sources for conversion; never suggest moving the original files.
        event.setDropAction(Qt.CopyAction)
        event.accept()
        return True

    def button(self, key, callback):
        button = QPushButton(self.t(key))
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(callback)
        return button

    def change_mode(self):
        mode = self.mode.currentData()
        self.formats.clear()
        self.formats.addItems(formats_for(mode))
        self.quality.clear()
        if mode == "image":
            for quality in (95, 90, 80):
                self.quality.addItem(f"{quality}%", quality)
            self.quality.setCurrentIndex(1)
        elif mode in ("audio", "video_audio"):
            for quality in (320, 256, 192, 128):
                self.quality.addItem(f"{quality} kbps", quality)
            self.quality.setCurrentIndex(2)
        else:
            for key, quality in (("quality_high", 18), ("quality_balanced", 23), ("quality_small", 28)):
                self.quality.addItem(self.t(key), quality)
            self.quality.setCurrentIndex(1)
        self.cover_box.setVisible(mode == "audio_video")
        self.hint.setText(
            self.t(
                "conversion_image_hint"
                if mode == "image"
                else "conversion_cover_hint"
                if mode == "audio_video"
                else "conversion_quality_hint"
            )
        )
        self.update_quality()

    def update_quality(self):
        self.quality.setEnabled(
            self.formats.currentText() not in ("PNG", "BMP", "TIFF", "GIF", "FLAC", "WAV")
        )

    def choose_files(self):
        filters = self.t("image_files") if self.mode.currentData() == "image" else self.t("media_files")
        paths, _ = QFileDialog.getOpenFileNames(
            self, self.t("add_files"), "", filters, options=QFileDialog.DontUseNativeDialog
        )
        self.add_files(paths)

    def add_files(self, paths):
        known = {self.files.item(i).data(Qt.UserRole) for i in range(self.files.count())}
        for value in paths:
            path = str(Path(value).expanduser().resolve())
            if any(os.path.normcase(path) == os.path.normcase(old) for old in known):
                continue
            item = QListWidgetItem(Path(path).name)
            item.setData(Qt.UserRole, path)
            item.setToolTip(path)
            self.files.addItem(item)
            known.add(path)
        self.notice.hide()
        self.update_count()

    def update_count(self):
        self.count.setText(self.t("conversion_file_count", count=self.files.count()))

    def remove_selected(self):
        for item in self.files.selectedItems():
            self.files.takeItem(self.files.row(item))
        self.update_count()

    def clear_files(self):
        self.files.clear()
        self.update_count()

    def choose_cover(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self.t("choose_image"), "", self.t("image_files"), options=QFileDialog.DontUseNativeDialog
        )
        if path:
            self.cover_path = path
            self.cover_display.setText(path)

    def reset_cover(self):
        self.cover_path = ""
        self.cover_display.setText(self.t("app_logo"))

    def choose_folder(self):
        path = QFileDialog.getExistingDirectory(
            self, self.t("choose_folder"), self.folder.text(), QFileDialog.DontUseNativeDialog
        )
        if path:
            self.folder.setText(path)
            self.store.settings["converter_folder"] = path
            try:
                self.store.save_settings()
            except OSError:
                self.notice.setText(self.t("storage_error"))
                self.notice.show()

    def state(self):
        return {
            "paths": [self.files.item(i).data(Qt.UserRole) for i in range(self.files.count())],
            "mode": self.mode.currentData(),
            "format": self.formats.currentText(),
            "quality": self.quality.currentData(),
            "cover": self.cover_path,
        }

    def restore(self, state):
        self.mode.setCurrentIndex(self.mode.findData(state["mode"]))
        self.formats.setCurrentText(state["format"])
        index = self.quality.findData(state["quality"])
        if index >= 0:
            self.quality.setCurrentIndex(index)
        self.cover_path = state["cover"]
        self.cover_display.setText(self.cover_path or self.t("app_logo"))
        self.add_files(state["paths"])

    def submit(self):
        try:
            if not self.files.count():
                raise ConversionError("conversion_choose_files")
            requests = [
                ConversionRequest(
                    self.files.item(i).data(Qt.UserRole),
                    self.folder.text(),
                    self.mode.currentData(),
                    self.formats.currentText(),
                    self.quality.currentData(),
                    self.cover_path,
                )
                for i in range(self.files.count())
            ]
            for request in requests:
                request.validate()
            if self.mode.currentData() != "image" and (not tool("ffmpeg") or not tool("ffprobe")):
                raise ConversionError("missing_ffmpeg")
            folder = Path(self.folder.text())
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=folder):
                pass
            self.submitted.emit(requests)
            self.clear_files()
            self.notice.hide()
        except ConversionError as error:
            self.notice.setText(self.t(error.key))
            self.notice.show()
        except OSError:
            self.notice.setText(self.t("folder_error"))
            self.notice.show()
