"""Draws icon.png (for the AppImage) and the app's icon.ico. Run again only to change the icon."""

import os
import struct
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter

HERE = Path(__file__).parent
app = QGuiApplication([])
image = QImage(256, 256, QImage.Format.Format_ARGB32)
image.fill(Qt.GlobalColor.transparent)
painter = QPainter(image)
painter.setRenderHint(QPainter.RenderHint.Antialiasing)
painter.setPen(Qt.PenStyle.NoPen)
painter.setBrush(QColor("#14181f"))
painter.drawRoundedRect(QRectF(0, 0, 256, 256), 48, 48)
painter.setBrush(QColor("#e6e9ee"))
painter.drawPie(QRectF(68, 48, 120, 120), 0, 180 * 16)  # dome
painter.drawRect(QRectF(122, 34, 12, 20))
painter.drawRect(QRectF(44, 196, 168, 16))
painter.setBrush(QColor("#4aa3e0"))
for x, top in ((58, 160), (94, 140), (130, 150), (166, 122)):  # columns, as a bar chart
    painter.drawRect(QRectF(x, top, 32, 188 - top))
painter.end()
assert image.save(str(HERE / "icon.png"))

# Qt writes only one size per .ico, and Windows scales that badly for small icons.
images = []
for size in (16, 20, 24, 32, 40, 48, 64, 256):
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.scaled(size, size, mode=Qt.TransformationMode.SmoothTransformation).save(buffer, "PNG")
    images.append((size % 256, bytes(buffer.data())))
offset = 6 + 16 * len(images)
entries = b""
for size, data in images:
    entries += struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(data), offset)
    offset += len(data)
target = HERE.parent / "src" / "politician_stat_tracker" / "ui" / "icon.ico"
target.write_bytes(struct.pack("<HHH", 0, 1, len(images)) + entries + b"".join(d for _, d in images))
