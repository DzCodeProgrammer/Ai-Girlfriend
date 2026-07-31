"""Companion profile picture helpers."""

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QLabel

from desktop.theme import COLORS

AVATAR_PATH = Path(__file__).resolve().parent / "assets" / "yuehua.png"
_ROUND_CACHE = Path(__file__).resolve().parent / "assets" / "yuehua_round.png"


def avatar_exists() -> bool:
    return AVATAR_PATH.is_file()


def make_circular_pixmap(size: int, source: Path | None = None) -> QPixmap:
    path = source or AVATAR_PATH
    src = QPixmap(str(path))
    if src.isNull():
        blank = QPixmap(size, size)
        blank.fill(QColor(COLORS["panel"]))
        return blank

    scaled = src.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    x = max(0, (scaled.width() - size) // 2)
    y = max(0, (scaled.height() - size) // 2)
    cropped = scaled.copy(x, y, size, size)

    result = QPixmap(size, size)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path_clip = QPainterPath()
    path_clip.addEllipse(0, 0, size, size)
    painter.setClipPath(path_clip)
    painter.drawPixmap(0, 0, cropped)
    painter.setClipping(False)
    painter.setPen(QColor(COLORS["gold"]))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(1, 1, size - 2, size - 2)
    painter.end()
    return result


def ensure_round_file(size: int = 64) -> Path:
    """Write a circular PNG for use inside QTextEdit HTML."""
    if _ROUND_CACHE.is_file() and _ROUND_CACHE.stat().st_mtime >= AVATAR_PATH.stat().st_mtime:
        return _ROUND_CACHE
    pix = make_circular_pixmap(size)
    pix.save(str(_ROUND_CACHE), "PNG")
    return _ROUND_CACHE


def avatar_file_url(size: int = 64) -> str:
    path = ensure_round_file(size)
    return QUrl.fromLocalFile(str(path)).toString()


class AvatarLabel(QLabel):
    def __init__(self, size: int = 48, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setPixmap(make_circular_pixmap(size))
        self.setStyleSheet(
            f"background: transparent; border: none;"
        )
        self.setToolTip("月华 · Yuehua")
