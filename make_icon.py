"""Renders the Thumbnail Studio logo to thumbnailstudio.ico (multi-size) and thumbnailstudio.png."""
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QGuiApplication, QImage, QPainter

app = QGuiApplication(sys.argv)
here = Path(__file__).parent
sys.path.insert(0, str(here))
import ui

S = 256
img = QImage(S, S, QImage.Format.Format_ARGB32)
img.fill(Qt.GlobalColor.transparent)
p = QPainter(img)
ui.draw_logo(p, QRectF(8, 8, S - 16, S - 16))
p.end()
img.save(str(here / "thumbnailstudio.png"))
print("ico saved:", img.save(str(here / "thumbnailstudio.ico"), "ICO"))
