from PySide6.QtGui import QColor, QPalette

PALETTES = {
    "light": dict(
        bg="#fdf5f8",
        surface="#fffafd",
        input="#ffffff",
        text="#30212d",
        muted="#786272",
        line="#ecd8e3",
        accent="#c82e6c",
        hover="#ae225b",
        soft="#fce3ed",
        hero="#f9c5dc",
        hero_text="#71354f",
        success="#237b5b",
        danger="#b32848",
        track="#f2e1e9",
    ),
    "dark": dict(
        bg="#19151d",
        surface="#241e29",
        input="#302735",
        text="#f6eaf2",
        muted="#c0a9b8",
        line="#48374a",
        accent="#f88db7",
        hover="#ffb0cf",
        soft="#482b3f",
        hero="#593047",
        hero_text="#f5d2e2",
        success="#88d8b4",
        danger="#ff9eb4",
        track="#403146",
    ),
}


def apply_theme(app, theme):
    c = PALETTES[theme]
    palette = QPalette()
    for role, key in (
        (QPalette.Window, "bg"),
        (QPalette.WindowText, "text"),
        (QPalette.Base, "input"),
        (QPalette.AlternateBase, "surface"),
        (QPalette.Text, "text"),
        (QPalette.Button, "surface"),
        (QPalette.ButtonText, "text"),
        (QPalette.Highlight, "accent"),
        (QPalette.ToolTipBase, "surface"),
        (QPalette.ToolTipText, "text"),
        (QPalette.PlaceholderText, "muted"),
    ):
        palette.setColor(role, QColor(c[key]))
    palette.setColor(QPalette.HighlightedText, QColor(c["bg"]))
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor(c["muted"]))
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(c["muted"]))
    app.setPalette(palette)
    app.setStyleSheet(
        """
        QWidget { color: %(text)s; font-family: 'Segoe UI'; font-size: 14px; }
        QMainWindow, QWidget#root, QScrollArea, QWidget#canvas { background: %(bg)s; }
        QLabel { background: transparent; border: none; }
        QLabel#muted { color: %(muted)s; }
        QLabel#eyebrow { color: %(hero_text)s; font-size: 11px; font-weight: 700; }
        QLabel#section { color: %(muted)s; font-size: 11px; font-weight: 700; }
        QLabel#heading { font-size: 21px; font-weight: 700; }
        QLabel#pageTitle { font-size: 30px; font-weight: 700; }
        QLabel#heroTitle { font-size: 34px; font-weight: 700; color: %(text)s; }
        QLabel#heroText { color: %(hero_text)s; }
        QLabel#brand { font-size: 31px; font-weight: 800; }
        QLabel#success { color: %(success)s; }
        QLabel#danger { color: %(danger)s; }
        QFrame#sidebar { background: %(surface)s; border-right: 1px solid %(line)s; }
        QFrame#card, QFrame#job { background: %(surface)s; border: 1px solid %(line)s; border-radius: 18px; }
        QFrame#hero { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 %(soft)s,stop:1 %(hero)s);
                       border: 1px solid %(line)s; border-radius: 23px; }
        QFrame#local { background: %(surface)s; border: 1px solid %(line)s; border-radius: 13px; }
        QPushButton { background: %(input)s; color: %(text)s; border: 1px solid %(line)s;
                      border-radius: 10px; padding: 10px 15px; font-weight: 600; min-height: 20px; }
        QPushButton:hover { background: %(soft)s; border-color: %(accent)s; }
        QPushButton:pressed { background: %(line)s; }
        QPushButton:focus, QComboBox:focus, QLineEdit:focus, QCheckBox:focus { border: 2px solid %(accent)s; }
        QPushButton:disabled { color: %(muted)s; background: %(track)s; }
        QPushButton#primary { background: %(accent)s; color: %(bg)s; border: none; padding: 12px 23px; }
        QPushButton#primary:hover { background: %(hover)s; }
        QPushButton#nav { background: transparent; border: none; text-align: left; padding: 13px 16px; color: %(muted)s; }
        QPushButton#nav:checked, QPushButton#mode:checked { background: %(soft)s; color: %(accent)s; }
        QPushButton#nav:hover { background: %(soft)s; }
        QPushButton#small { padding: 5px 10px; font-size: 12px; }
        QLineEdit, QComboBox { background: %(input)s; color: %(text)s; border: 1px solid %(line)s;
                              border-radius: 10px; padding: 11px 12px; min-height: 20px;
                              selection-background-color: %(accent)s; selection-color: %(bg)s; }
        QComboBox { padding-right: 30px; }
        QComboBox::drop-down { border: none; width: 25px; }
        QComboBox::down-arrow { width: 0; height: 0; border-left: 4px solid transparent;
                               border-right: 4px solid transparent; border-top: 5px solid %(muted)s; }
        QComboBox QAbstractItemView { background: %(input)s; color: %(text)s; border: 1px solid %(line)s;
                                    selection-background-color: %(soft)s; selection-color: %(text)s; padding: 5px; }
        QCheckBox { spacing: 9px; background: transparent; padding: 5px; border: 2px solid transparent; }
        QCheckBox::indicator { width: 18px; height: 18px; border: 1px solid %(muted)s; border-radius: 5px; background: %(input)s; }
        QCheckBox::indicator:checked { background: %(accent)s; border: 1px solid %(accent)s; }
        QCheckBox::indicator:hover { border: 1px solid %(accent)s; }
        QProgressBar { background: %(track)s; border: none; border-radius: 3px; min-height: 6px; max-height: 6px; }
        QProgressBar::chunk { background: %(accent)s; border-radius: 3px; }
        QScrollArea { border: none; }
        QScrollBar:vertical { background: %(bg)s; width: 9px; margin: 0; }
        QScrollBar::handle:vertical { background: %(line)s; border-radius: 4px; min-height: 30px; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
        QToolTip { background: %(surface)s; color: %(text)s; border: 1px solid %(line)s; padding: 7px; }
        QMessageBox, QFileDialog, QDialog { background: %(surface)s; }
        QTextEdit, QPlainTextEdit { background: %(input)s; color: %(text)s; border: 1px solid %(line)s; }
        QListWidget { background: %(input)s; color: %(text)s; border: 1px solid %(line)s;
                      border-radius: 10px; outline: none; }
        QListWidget::item { padding: 9px 10px; border-bottom: 1px solid %(line)s; }
        QListWidget::item:selected { background: %(soft)s; color: %(text)s; }
        QListWidget::item:disabled { color: %(muted)s; }
        QListWidget::indicator { width: 18px; height: 18px; }
        QListWidget[dropActive="true"] { background: %(soft)s; border: 2px dashed %(accent)s; }
    """
        % c
    )
