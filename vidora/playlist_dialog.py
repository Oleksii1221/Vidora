from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from .downloads import PlaylistPreviewRequest
from .queue import DownloadThread


def text_label(text, name=None):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    if name:
        widget.setObjectName(name)
    return widget


class PlaylistDialog(QDialog):
    def __init__(
        self, url, folder, subfolder, translator, parent=None, *, autoload=True, thread_factory=DownloadThread
    ):
        super().__init__(parent)
        self.url, self.t = url, translator
        self.thread_factory = thread_factory
        self.thread = None
        self.closing = False
        self.ready = False
        self.received_complete = False
        self.error_message = ""
        self.warnings = []
        self.playlist_title = self.t("playlist")
        self.total_count = 0
        self.selected_count_value = 0
        self.setWindowTitle(self.t("select_tracks"))
        self.setMinimumSize(640, 480)
        self.resize(820, 650)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)
        self.heading = text_label(self.t("select_tracks"), "heading")
        layout.addWidget(self.heading)
        self.status = text_label(self.t("playlist_loading"), "muted")
        layout.addWidget(self.status)
        self.search = QLineEdit()
        self.search.setPlaceholderText(self.t("search_tracks"))
        self.search.setAccessibleName(self.t("search_tracks"))
        self.search.textChanged.connect(self.filter_items)
        layout.addWidget(self.search)
        actions = QHBoxLayout()
        for key, state in (("select_visible", Qt.Checked), ("clear_visible", Qt.Unchecked)):
            button = QPushButton(self.t(key))
            button.clicked.connect(lambda checked=False, value=state: self.check_visible(value))
            actions.addWidget(button)
        self.selection_count = text_label("", "muted")
        actions.addStretch()
        actions.addWidget(self.selection_count)
        layout.addLayout(actions)
        self.items = QListWidget()
        self.items.setUniformItemSizes(True)
        self.items.setAccessibleName(self.t("select_tracks"))
        self.items.itemChanged.connect(self.selection_changed)
        layout.addWidget(self.items, 1)
        self.subfolder = QCheckBox(self.t("playlist_subfolder"))
        self.subfolder.setChecked(subfolder)
        layout.addWidget(self.subfolder)
        layout.addWidget(text_label(folder, "muted"))
        layout.addWidget(text_label(self.t("playlist_queue_hint"), "muted"))
        bottom = QHBoxLayout()
        bottom.addStretch()
        cancel = QPushButton(self.t("cancel"))
        cancel.clicked.connect(self.reject)
        bottom.addWidget(cancel)
        self.download_button = QPushButton(self.t("download_selected"))
        self.download_button.setObjectName("primary")
        self.download_button.setDefault(True)
        self.download_button.clicked.connect(self.accept)
        self.download_button.setEnabled(False)
        bottom.addWidget(self.download_button)
        layout.addLayout(bottom)
        self.selection_changed()
        if autoload:
            QTimer.singleShot(0, self.start_preview)

    def start_preview(self):
        if self.closing:
            return
        self.thread = self.thread_factory(PlaylistPreviewRequest(self.url))
        self.thread.event.connect(self.handle_event)
        self.thread.finished.connect(self.finish_preview)
        self.thread.start()

    def handle_event(self, data):
        if self.closing:
            return
        event = data.get("event")
        if event == "preview_info":
            self.playlist_title = data.get("title") or self.t("playlist")
            self.heading.setText(self.playlist_title)
        elif event == "preview_entry":
            index = data["index"]
            self.total_count = max(self.total_count, index)
            title = data.get("title") or self.t("unavailable_track")
            item = QListWidgetItem(f"{index:03d}  {title}")
            item.setData(Qt.UserRole, data)
            item.setToolTip(title)
            if data["available"]:
                item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked)
            else:
                item.setText(f"{index:03d}  {title} · {self.t('unavailable_track')}")
                item.setFlags(Qt.NoItemFlags)
            self.items.addItem(item)
            item.setHidden(self.search.text().casefold() not in item.text().casefold())
            self.status.setText(self.t("playlist_loading_count", count=self.items.count()))
            self.selected_count_value += int(data["available"])
            self.update_selection_controls()
        elif event == "preview_complete":
            self.total_count = max(self.total_count, data.get("count", 0))
            self.received_complete = True
        elif event == "warning":
            self.warnings.append(str(data.get("message", "")))
            self.warnings = self.warnings[-5:]
        elif event == "error":
            message = str(data.get("message", ""))
            self.error_message = self.t(message) if data.get("translated") else message
            self.status.setText(self.t("playlist_preview_failed") + "\n" + self.error_message[:2000])

    def finish_preview(self):
        if not self.thread:
            return
        succeeded = self.thread.exitcode == 0
        self.thread.deleteLater()
        self.thread = None
        self.set_preview_result(succeeded)

    def set_preview_result(self, succeeded):
        self.ready = succeeded and self.received_complete and not self.error_message
        if self.ready:
            self.status.setText(
                self.t("playlist_loaded", count=self.items.count())
                if self.items.count()
                else self.t("playlist_empty")
            )
        elif not self.error_message:
            self.status.setText(self.t("playlist_preview_failed") + "\n" + "\n".join(self.warnings)[:2000])
        self.selection_changed()

    @property
    def selected_entries(self):
        return [
            self.items.item(i).data(Qt.UserRole)
            for i in range(self.items.count())
            if self.items.item(i).checkState() == Qt.Checked
            and self.items.item(i).data(Qt.UserRole)["available"]
        ]

    def selection_changed(self, item=None):
        self.selected_count_value = len(self.selected_entries)
        self.update_selection_controls()

    def update_selection_controls(self):
        self.selection_count.setText(self.t("tracks_selected", count=self.selected_count_value))
        self.download_button.setEnabled(self.ready and self.selected_count_value > 0)

    def filter_items(self):
        query = self.search.text().casefold()
        for i in range(self.items.count()):
            item = self.items.item(i)
            item.setHidden(query not in item.text().casefold())

    def check_visible(self, state):
        with QSignalBlocker(self.items):
            for i in range(self.items.count()):
                item = self.items.item(i)
                if not item.isHidden() and item.data(Qt.UserRole)["available"]:
                    item.setCheckState(state)
        self.selection_changed()

    def accept(self):
        if self.ready and self.selected_entries:
            super().accept()

    def done(self, result):
        self.closing = True
        if self.thread:
            self.thread.cancel()
            self.thread.wait()
            self.thread.deleteLater()
            self.thread = None
        super().done(result)
