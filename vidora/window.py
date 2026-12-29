import os
import subprocess
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import VERSION
from .conversions import ConversionError, ConversionRequest
from .converter_page import ConverterPage
from .downloads import (
    AUDIO_FORMATS,
    AUDIO_QUALITIES,
    VIDEO_FORMATS,
    VIDEO_QUALITIES,
    DownloadRequest,
    selected_requests,
)
from .i18n import Translator, apply_qt_translation
from .icons import icon
from .paths import tool
from .playlist_dialog import PlaylistDialog
from .queue import TERMINAL, DownloadQueue
from .storage import Store
from .themes import PALETTES, apply_theme


def label(text, name=None, wrap=False):
    result = QLabel(text)
    result.setTextFormat(Qt.PlainText)
    if name:
        result.setObjectName(name)
    result.setWordWrap(wrap)
    return result


def panel(name="card", spacing=16, margins=24):
    widget = QFrame()
    widget.setObjectName(name)
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(margins, margins, margins, margins)
    layout.setSpacing(spacing)
    return widget, layout


def human_bytes(value):
    value = float(value or 0)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{value:.1f} {unit}"
        value /= 1024


class JobRow(QFrame):
    def __init__(self, window, job):
        super().__init__()
        self.window, self.job = window, job
        self.setObjectName("job")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)
        badge = QLabel()
        badge.setPixmap(icon(job.request.kind, window.colors["accent"], 30).pixmap(36, 36))
        badge.setFixedWidth(42)
        layout.addWidget(badge)
        content = QVBoxLayout()
        content.setSpacing(7)
        self.title = label("")
        self.title.setStyleSheet("font-weight: 600;")
        self.title.setWordWrap(True)
        content.addWidget(self.title)
        self.meta = label("", "muted", True)
        content.addWidget(self.meta)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        content.addWidget(self.bar)
        self.error = label("", "danger", True)
        content.addWidget(self.error)
        layout.addLayout(content, 1)
        actions = QVBoxLayout()
        self.status = label("")
        self.status.setAlignment(Qt.AlignRight)
        actions.addWidget(self.status)
        self.action = QPushButton()
        self.action.setObjectName("small")
        self.action.clicked.connect(self.activate)
        actions.addWidget(self.action)
        self.details = QPushButton(window.t("details"))
        self.details.setObjectName("small")
        self.details.clicked.connect(self.show_details)
        actions.addWidget(self.details)
        layout.addLayout(actions)
        self.update_job()

    def update_job(self):
        j, t = self.job, self.window.t
        conversion = isinstance(j.request, ConversionRequest)
        self.title.setText(
            j.title
            or (j.request.title if conversion else t("playlist" if j.request.playlist else j.request.kind))
        )
        p = j.progress
        parts = (
            [t("conversion_job"), f"{Path(j.request.source).suffix.lstrip('.').upper()} → {j.request.format}"]
            if conversion
            else [
                j.request.format,
                f"{j.request.quality}p"
                if j.request.kind == "video"
                else t("lossless")
                if j.request.format in ("FLAC", "WAV")
                else f"{j.request.quality} kbps",
            ]
        )
        if not conversion and j.request.playlist_title:
            parts.append(j.request.playlist_title)
        index = None if conversion else (p.get("index") or j.request.playlist_index)
        count = None if conversion else (p.get("count") or j.request.playlist_count)
        if index:
            parts.append(
                t("playlist_progress", index=index, count=count)
                if count
                else t("playlist_index", index=index)
            )
        if j.status == "downloading":
            parts.append(human_bytes(p.get("downloaded")))
            if p.get("speed"):
                parts.append(t("speed", speed=human_bytes(p["speed"])))
            if p.get("eta") is not None:
                parts.append(t("eta", seconds=int(p["eta"])))
        if j.files:
            parts.append(t("files_saved", count=len(j.files)))
        self.meta.setText(" · ".join(parts))
        percent = min(100, int(100 * p.get("downloaded", 0) / (p.get("total") or 1)))
        self.status.setText(
            t(j.status)
            + (f" · {percent}%" if j.status in ("downloading", "converting") and p.get("total") else "")
        )
        self.status.setStyleSheet(
            f"color: {self.window.colors['success' if j.status == 'completed' else 'accent']}; font-weight: 600;"
        )
        if j.status == "completed":
            self.bar.setRange(0, 100)
            self.bar.setValue(100)
        elif j.status in ("processing", "starting") or (
            j.status in ("downloading", "converting") and not p.get("total")
        ):
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 100)
            self.bar.setValue(percent)
        self.bar.setVisible(j.status not in ("failed", "cancelled", "skipped", "queued"))
        self.action.setText(
            t(
                "open_folder"
                if j.status == "completed"
                else "retry"
                if j.status in TERMINAL
                else "skip"
                if j.status == "queued"
                else "cancel"
            )
        )
        self.error.setText(
            t(j.error_key or ("conversion_failed" if conversion else "download_failed"))
            if j.status == "failed"
            else ""
        )
        self.error.setVisible(j.status == "failed")
        self.details.setVisible(bool(j.details))

    def activate(self):
        if self.job.status == "completed":
            self.window.open_folder(
                str(Path(self.job.files[0]).parent) if self.job.files else self.job.request.folder
            )
        elif self.job.status in TERMINAL:
            self.window.queue.add(self.job.request)
        elif self.job.status == "queued":
            self.window.queue.skip(self.job)
        else:
            self.window.queue.cancel(self.job)

    def show_details(self):
        self.window.message(self.window.t("details"), "\n\n".join(self.job.details))


class Window(QMainWindow):
    def __init__(self, store=None):
        super().__init__()
        self.store = store or Store()
        self.queue = DownloadQueue()
        self.queue.list_changed.connect(self.refresh_queue)
        self.queue.changed.connect(self.update_job)
        self.queue.file_saved.connect(self.saved_file)
        self.page_index = 0
        self.kind = "video"
        self.queue_rows = {}
        self.setMinimumSize(960, 740)
        self.resize(1240, 930)
        self.setWindowTitle(f"Vidora · {VERSION}")
        self.build()

    def button(self, text, callback=None, name=None, glyph=None):
        b = QPushButton(text)
        b.setCursor(Qt.PointingHandCursor)
        if name:
            b.setObjectName(name)
        if glyph:
            b.setIcon(icon(glyph, self.colors["bg"] if name == "primary" else self.colors["accent"]))
            b.setIconSize(QSize(21, 21))
        if callback:
            b.clicked.connect(callback)
        return b

    def build(self):
        draft = None
        conversion_draft = self.converter.state() if hasattr(self, "converter") else None
        if hasattr(self, "url"):
            draft = (
                self.url.text(),
                self.playlist.isChecked(),
                self.formats.currentText(),
                self.quality.currentData(),
            )
        self.t = Translator(self.store.settings["language"])
        apply_qt_translation(QApplication.instance(), self.store.settings["language"])
        self.colors = PALETTES[self.store.settings["theme"]]
        apply_theme(QApplication.instance(), self.store.settings["theme"])
        self.setWindowIcon(icon("logo", self.colors["accent"], 64))
        old = self.takeCentralWidget()
        if old:
            old.deleteLater()
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        sidebar, side = panel("sidebar", 28, 22)
        sidebar.setFixedWidth(226)
        brand_row = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(icon("logo", self.colors["accent"], 42).pixmap(42, 42))
        brand_row.addWidget(logo)
        brand = QVBoxLayout()
        brand.setSpacing(0)
        brand.addWidget(label("vidora", "brand"))
        tag = label(self.t("tagline"), "section")
        tag.setStyleSheet("font-size: 9px; letter-spacing: 1px;")
        brand.addWidget(tag)
        brand_row.addLayout(brand)
        side.addLayout(brand_row)
        nav = QVBoxLayout()
        nav.setSpacing(7)
        nav.addWidget(label(self.t("menu"), "section"))
        self.nav_buttons = []
        self.nav_group = QButtonGroup(self)
        for i, (key, glyph) in enumerate(
            (
                ("home", "home"),
                ("downloads", "download"),
                ("library", "folder"),
                ("converter", "convert"),
                ("settings", "settings"),
            )
        ):
            b = self.button(self.t(key), lambda checked=False, index=i: self.navigate(index), "nav", glyph)
            b.setCheckable(True)
            self.nav_group.addButton(b)
            nav.addWidget(b)
            self.nav_buttons.append(b)
        side.addLayout(nav)
        side.addStretch()
        local, local_layout = panel("local", 5, 13)
        local_layout.addWidget(label(self.t("local_title"), "success"))
        local_layout.addWidget(label(self.t("local_text"), "muted", True))
        side.addWidget(local)
        side.addWidget(label(f"VIDORA / {VERSION}", "section"))
        layout.addWidget(sidebar)
        self.pages = QStackedWidget()
        self.page_layouts = []
        for _ in range(5):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            canvas = QWidget()
            canvas.setObjectName("canvas")
            body = QVBoxLayout(canvas)
            body.setContentsMargins(32, 28, 32, 22)
            body.setSpacing(22)
            scroll.setWidget(canvas)
            self.pages.addWidget(scroll)
            self.page_layouts.append(body)
        layout.addWidget(self.pages, 1)
        self.build_home()
        self.build_downloads()
        self.build_library()
        self.build_converter()
        self.build_settings()
        if conversion_draft:
            self.converter.restore(conversion_draft)
        self.queue_rows = {}
        self.refresh_queue()
        if draft:
            self.url.setText(draft[0])
            self.playlist.setChecked(draft[1])
            self.formats.setCurrentText(draft[2])
            index = self.quality.findData(draft[3])
            if index >= 0:
                self.quality.setCurrentIndex(index)
        self.navigate(self.page_index)

    def top(self, layout, key):
        row = QHBoxLayout()
        row.addWidget(label(f"Vidora / {self.t(key)}", "muted"))
        row.addStretch()
        row.addWidget(label(VERSION, "section"))
        layout.addLayout(row)

    def build_home(self):
        t = self.t
        body = self.page_layouts[0]
        self.top(body, "home")
        hero, h = panel("hero", 10, 28)
        hero.setMinimumHeight(188)
        h.addWidget(label(t("eyebrow"), "eyebrow"))
        h.addWidget(label(t("hero_title"), "heroTitle", True))
        h.addWidget(label(t("hero_text"), "heroText", True))
        body.addWidget(hero)
        card, form = panel()
        form.addWidget(label(t("new_download"), "heading"))
        mode_row = QHBoxLayout()
        self.mode_group = QButtonGroup(self)
        for kind in ("video", "audio"):
            b = self.button(t(kind), lambda checked=False, k=kind: self.set_kind(k), "mode", kind)
            b.setCheckable(True)
            b.setChecked(kind == self.kind)
            self.mode_group.addButton(b)
            mode_row.addWidget(b)
        mode_row.addStretch()
        self.playlist = QCheckBox(t("playlist"))
        mode_row.addWidget(self.playlist)
        form.addLayout(mode_row)
        url_row = QHBoxLayout()
        self.url = QLineEdit()
        self.url.setPlaceholderText(t("url_placeholder"))
        self.url.setAccessibleName(t("url_label"))
        self.url.setClearButtonEnabled(True)
        self.url.returnPressed.connect(self.submit)
        self.url.addAction(icon("link", self.colors["accent"]), QLineEdit.LeadingPosition)
        url_row.addWidget(self.url, 1)
        url_row.addWidget(self.button(t("paste"), self.paste))
        form.addLayout(url_row)
        options = QGridLayout()
        options.setHorizontalSpacing(12)
        self.formats = QComboBox()
        self.formats.setAccessibleName(t("format"))
        self.quality = QComboBox()
        self.quality.setAccessibleName(t("quality"))
        self.populate_formats()
        self.formats.currentTextChanged.connect(self.update_quality_state)
        options.addWidget(label(t("format"), "section"), 0, 0)
        options.addWidget(label(t("quality"), "section"), 0, 1)
        options.addWidget(self.formats, 1, 0)
        options.addWidget(self.quality, 1, 1)
        self.download_button = self.button(t("download"), self.submit, "primary", "download")
        options.addWidget(self.download_button, 1, 2)
        self.playlist.toggled.connect(
            lambda checked: self.download_button.setText(t("select_tracks" if checked else "download"))
        )
        options.setColumnStretch(0, 1)
        options.setColumnStretch(1, 1)
        form.addLayout(options)
        form.addWidget(label(t("folder"), "section"))
        folder_row = QHBoxLayout()
        self.folder_display = QLineEdit(self.store.settings["folder"])
        self.folder_display.setReadOnly(True)
        self.folder_display.setAccessibleName(t("folder"))
        folder_row.addWidget(self.folder_display, 1)
        folder_row.addWidget(self.button(t("choose_folder"), self.choose_folder, glyph="folder"))
        form.addLayout(folder_row)
        form.addWidget(label(t("hint"), "muted", True))
        quality_note = label(t("quality_hint"), "muted", True)
        quality_note.setStyleSheet("font-size: 11px;")
        form.addWidget(quality_note)
        self.notice = label("", "danger", True)
        self.notice.hide()
        form.addWidget(self.notice)
        body.addWidget(card)
        queue_card, queue_layout = panel()
        heading = QHBoxLayout()
        heading.addWidget(label(t("queue"), "heading"))
        heading.addStretch()
        self.home_count = label("", "muted")
        heading.addWidget(self.home_count)
        queue_layout.addLayout(heading)
        self.home_jobs = QVBoxLayout()
        self.home_jobs.setSpacing(10)
        queue_layout.addLayout(self.home_jobs)
        body.addWidget(queue_card)
        body.addStretch()
        footer = label(t("footer"), "muted")
        footer.setAlignment(Qt.AlignCenter)
        body.addWidget(footer)

    def build_downloads(self):
        body = self.page_layouts[1]
        self.top(body, "downloads")
        heading = QHBoxLayout()
        heading.addWidget(label(self.t("queue"), "pageTitle"))
        heading.addStretch()
        heading.addWidget(self.button(self.t("clear_finished"), self.queue.clear_finished))
        body.addLayout(heading)
        self.all_jobs = QVBoxLayout()
        self.all_jobs.setSpacing(12)
        body.addLayout(self.all_jobs)
        body.addStretch()

    def build_library(self):
        body = self.page_layouts[2]
        self.top(body, "library")
        body.addWidget(label(self.t("library_title"), "pageTitle"))
        body.addWidget(label(self.t("library_description"), "muted", True))
        tools = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(self.t("search_library"))
        self.search.setAccessibleName(self.t("search_library"))
        self.search.textChanged.connect(self.refresh_library)
        tools.addWidget(self.search, 1)
        tools.addWidget(self.button(self.t("clear_history"), self.clear_history))
        body.addLayout(tools)
        self.library_items = QVBoxLayout()
        self.library_items.setSpacing(12)
        body.addLayout(self.library_items)
        body.addStretch()
        self.refresh_library()

    def build_converter(self):
        body = self.page_layouts[3]
        self.top(body, "converter")
        self.converter = ConverterPage(self.t, self.store, self)
        self.converter.submitted.connect(self.enqueue_conversions)
        body.addWidget(self.converter)
        body.addStretch()

    def enqueue_conversions(self, requests):
        try:
            self.queue.add_many(requests)
            self.navigate(1)
        except ConversionError as error:
            self.message(self.t("converter"), self.t(error.key))

    def build_settings(self):
        t = self.t
        body = self.page_layouts[4]
        self.top(body, "settings")
        body.addWidget(label(t("preferences"), "pageTitle"))
        body.addWidget(label(t("preferences_text"), "muted", True))
        card, settings = panel()
        settings.addWidget(label(t("language"), "heading"))
        self.language = QComboBox()
        self.language.addItem("Українська", "uk")
        self.language.addItem("English", "en")
        self.language.setCurrentIndex(self.language.findData(self.store.settings["language"]))
        self.language.setAccessibleName(t("language"))
        self.language.currentIndexChanged.connect(
            lambda _: self.preference("language", self.language.currentData())
        )
        settings.addWidget(self.language)
        settings.addWidget(label(t("theme"), "heading"))
        self.theme = QComboBox()
        self.theme.addItem(t("light"), "light")
        self.theme.addItem(t("dark"), "dark")
        self.theme.setCurrentIndex(self.theme.findData(self.store.settings["theme"]))
        self.theme.setAccessibleName(t("theme"))
        self.theme.currentIndexChanged.connect(lambda _: self.preference("theme", self.theme.currentData()))
        settings.addWidget(self.theme)
        settings.addWidget(label(t("folder"), "section"))
        self.settings_folder = label(self.store.settings["folder"], "muted", True)
        settings.addWidget(self.settings_folder)
        settings.addWidget(self.button(t("choose_folder"), self.choose_folder, glyph="folder"))
        body.addWidget(card)
        deps, deps_layout = panel()
        deps_layout.addWidget(label(t("dependencies"), "heading"))
        missing = [name for name in ("ffmpeg", "ffprobe") if not tool(name)]
        if not (tool("deno") or tool("node")):
            missing.append("Deno / Node.js")
        deps_layout.addWidget(
            label(
                t("dependencies_missing", names=", ".join(missing)) if missing else t("dependencies_ready"),
                "danger" if missing else "success",
                True,
            )
        )
        body.addWidget(deps)
        privacy, p = panel("hero")
        p.addWidget(label(t("privacy_title"), "heading"))
        p.addWidget(label(t("privacy_text"), "heroText", True))
        body.addWidget(privacy)
        body.addStretch()

    def navigate(self, index):
        self.page_index = index
        self.pages.setCurrentIndex(index)
        self.nav_buttons[index].setChecked(True)

    def set_kind(self, kind):
        self.kind = kind
        self.populate_formats()

    def populate_formats(self):
        self.formats.clear()
        self.quality.clear()
        self.formats.addItems(VIDEO_FORMATS if self.kind == "video" else AUDIO_FORMATS)
        for quality in VIDEO_QUALITIES if self.kind == "video" else AUDIO_QUALITIES:
            self.quality.addItem(
                self.t("best_available", height=quality) if self.kind == "video" else f"{quality} kbps",
                quality,
            )
        if self.kind == "video":
            self.quality.setCurrentIndex(self.quality.findData(1080))
        self.update_quality_state()

    def update_quality_state(self):
        self.quality.setEnabled(self.formats.currentText() not in ("FLAC", "WAV"))

    def preference(self, key, value):
        self.store.settings[key] = value
        self.save_settings()
        self.build()

    def save_settings(self):
        try:
            self.store.save_settings()
        except OSError:
            self.message(self.t("settings"), self.t("storage_error"))

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, self.t("choose_folder"), self.store.settings["folder"], QFileDialog.DontUseNativeDialog
        )
        if folder:
            self.store.settings["folder"] = folder
            self.save_settings()
            self.folder_display.setText(folder)
            self.settings_folder.setText(folder)

    def paste(self):
        text = QApplication.clipboard().text().strip()
        if text:
            self.url.setText(text)
            self.notice.hide()
        else:
            self.notice.setText(self.t("clipboard_empty"))
            self.notice.show()

    def submit(self):
        request = DownloadRequest(
            self.url.text().strip(),
            self.store.settings["folder"],
            self.kind,
            self.formats.currentText(),
            self.quality.currentData(),
            self.playlist.isChecked(),
            playlist_subfolder=self.store.settings["playlist_subfolder"],
        )
        try:
            request.validate()
            folder = Path(request.folder)
            folder.mkdir(parents=True, exist_ok=True)
            import tempfile

            with tempfile.TemporaryFile(dir=folder):
                pass
            if not tool("ffmpeg") or not tool("ffprobe"):
                raise ValueError("missing_ffmpeg")
            if not (tool("deno") or tool("node")):
                raise ValueError("missing_runtime")
            if request.playlist:
                dialog = PlaylistDialog(request.url, request.folder, request.playlist_subfolder, self.t, self)
                try:
                    if dialog.exec() != PlaylistDialog.Accepted:
                        return
                    request = replace(request, playlist_subfolder=dialog.subfolder.isChecked())
                    requests = selected_requests(
                        request, dialog.playlist_title, dialog.selected_entries, dialog.total_count
                    )
                finally:
                    dialog.deleteLater()
                self.store.settings["playlist_subfolder"] = request.playlist_subfolder
                self.save_settings()
                self.queue.add_many(requests)
                self.navigate(1)
            else:
                self.queue.add(request)
            self.notice.hide()
            self.url.clear()
        except ValueError as error:
            self.notice.setText(self.t(str(error) if str(error) in self.t.strings else "invalid_options"))
            self.notice.show()
        except OSError:
            self.notice.setText(self.t("folder_error"))
            self.notice.show()

    @staticmethod
    def clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def refresh_queue(self):
        self.queue_rows = {}
        self.home_count.setText(self.t("queue_count", count=len(self.queue.jobs)))
        self.render_jobs(self.home_jobs, self.visible_home_jobs())
        self.render_jobs(self.all_jobs, self.queue.jobs)

    def visible_home_jobs(self):
        return [job for job in self.queue.jobs if job.status not in TERMINAL][:3] or self.queue.jobs[-3:]

    def render_jobs(self, target, jobs):
        for index in range(target.count()):
            widget = target.itemAt(index).widget()
            if isinstance(widget, JobRow) and widget in self.queue_rows.get(widget.job.id, []):
                self.queue_rows[widget.job.id].remove(widget)
        self.clear_layout(target)
        if not jobs:
            empty, e = panel("local", 8, 24)
            e.addWidget(label(self.t("empty_queue"), "heading", True))
            e.addWidget(label(self.t("empty_queue_text"), "muted", True))
            target.addWidget(empty)
        for job in jobs:
            row = JobRow(self, job)
            target.addWidget(row)
            self.queue_rows.setdefault(job.id, []).append(row)

    def update_job(self, job_id):
        for row in self.queue_rows.get(job_id, []):
            row.update_job()
        visible = self.visible_home_jobs()
        current = [
            self.home_jobs.itemAt(index).widget().job.id
            for index in range(self.home_jobs.count())
            if isinstance(self.home_jobs.itemAt(index).widget(), JobRow)
        ]
        if current != [job.id for job in visible]:
            self.render_jobs(self.home_jobs, visible)

    def saved_file(self, title, path, kind):
        try:
            self.store.add_file(title, path, kind)
            self.refresh_library()
        except OSError:
            self.message(self.t("library"), self.t("storage_error"))

    def refresh_library(self):
        self.clear_layout(self.library_items)
        query = self.search.text().casefold()
        items = [x for x in self.store.history if query in str(x.get("title", "")).casefold()]
        if not items:
            empty, e = panel()
            e.addWidget(label(self.t("empty_library"), "heading", True))
            e.addWidget(label(self.t("empty_library_text"), "muted", True))
            self.library_items.addWidget(empty)
        for item in items:
            card, content = panel("card", 9, 18)
            content.addWidget(label(item.get("title", Path(item["path"]).stem), "heading", True))
            content.addWidget(label(item["path"], "muted", True))
            row = QHBoxLayout()
            row.addStretch()
            row.addWidget(
                self.button(
                    self.t("show_file"),
                    lambda checked=False, p=item["path"]: self.show_file(p),
                    glyph="folder",
                )
            )
            row.addWidget(
                self.button(self.t("open_file"), lambda checked=False, p=item["path"]: self.open_file(p))
            )
            content.addLayout(row)
            self.library_items.addWidget(card)

    def clear_history(self):
        if self.confirm(self.t("clear_history"), self.t("clear_history_question")):
            try:
                self.store.clear_history()
                self.refresh_library()
            except OSError:
                self.message(self.t("library"), self.t("storage_error"))

    def open_folder(self, folder):
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(folder).resolve())))
        except OSError:
            self.message(self.t("library"), self.t("folder_error"))

    def open_file(self, path):
        if Path(path).is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            self.message(self.t("library"), self.t("missing_file"))

    def show_file(self, path):
        if not Path(path).is_file():
            self.message(self.t("library"), self.t("missing_file"))
        elif os.name == "nt":
            subprocess.Popen(["explorer.exe", "/select,", str(Path(path).resolve())])
        else:
            self.open_folder(str(Path(path).parent))

    def message(self, title, text):
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.PlainText)
        box.setText(text)
        box.addButton(self.t("ok"), QMessageBox.AcceptRole)
        box.exec()

    def confirm(self, title, text):
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.PlainText)
        box.setText(text)
        yes = box.addButton(self.t("yes"), QMessageBox.YesRole)
        no = box.addButton(self.t("no"), QMessageBox.NoRole)
        box.setDefaultButton(no)
        box.exec()
        return box.clickedButton() is yes

    def closeEvent(self, event):
        if any(j.status not in TERMINAL for j in self.queue.jobs) and not self.confirm(
            self.t("close_title"), self.t("close_question")
        ):
            event.ignore()
            return
        self.queue.shutdown()
        event.accept()
