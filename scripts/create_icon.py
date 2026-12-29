"""Generate the multi-resolution Windows icon from Vidora's vector mark."""

import os
import struct
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from vidora.icons import icon


def main():
    application = QApplication.instance() or QApplication([])
    images = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        canvas = QImage(size, size, QImage.Format_ARGB32)
        canvas.fill(Qt.transparent)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#d83979"))
        painter.drawRoundedRect(QRectF(0, 0, size, size), size * 0.23, size * 0.23)
        mark_size = round(size * 0.72)
        margin = (size - mark_size) // 2
        painter.drawPixmap(
            margin, margin, mark_size, mark_size, icon("logo", "#ffffff", size).pixmap(size, size)
        )
        painter.end()
        encoded = QByteArray()
        buffer = QBuffer(encoded)
        buffer.open(QIODevice.WriteOnly)
        canvas.save(buffer, "PNG")
        images.append((size, bytes(encoded)))
    offset = 6 + 16 * len(images)
    result = bytearray(struct.pack("<HHH", 0, 1, len(images)))
    for size, content in images:
        result.extend(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(content), offset))
        offset += len(content)
    for _, content in images:
        result.extend(content)
    output = Path(__file__).resolve().parent.parent / "assets" / "vidora.ico"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(result)
    cover = QImage(1280, 720, QImage.Format_RGB32)
    cover.fill(QColor("#19151d"))
    painter = QPainter(cover)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#d83979"))
    painter.drawRoundedRect(QRectF(480, 200, 320, 320), 72, 72)
    painter.drawPixmap(525, 245, 230, 230, icon("logo", "#ffffff", 256).pixmap(256, 256))
    painter.end()
    cover_path = output.parent.parent / "vidora" / "assets" / "cover.png"
    cover_path.parent.mkdir(parents=True, exist_ok=True)
    cover.save(str(cover_path), "PNG")
    return application


if __name__ == "__main__":
    main()
