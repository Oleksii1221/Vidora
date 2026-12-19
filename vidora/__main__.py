import sys

from PySide6.QtWidgets import QApplication

from .window import Window


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Vidora")
    app.setOrganizationName("Vidora")
    app.setStyle("Fusion")
    window = Window()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
