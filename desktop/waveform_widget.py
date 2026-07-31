from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from desktop.theme import COLORS


class WaveformWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(60)
        self.setMaximumHeight(80)
        self._levels: list[float] = [0.0] * 40
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._decay)
        self._timer.start(50)

    def set_level(self, level: float) -> None:
        level = max(0.0, min(1.0, level))
        self._levels.pop(0)
        self._levels.append(level)
        self.update()

    def _decay(self) -> None:
        if self._levels[-1] > 0.01:
            self._levels[-1] *= 0.85
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(COLORS["panel"]))

        w = self.width()
        h = self.height()
        bar_w = max(2, w // len(self._levels) - 2)
        gap = 2

        for i, level in enumerate(self._levels):
            bar_h = max(4, int(level * (h - 8)))
            x = i * (bar_w + gap) + gap
            y = (h - bar_h) // 2
            if level > 0.15:
                color = QColor(COLORS["vermillion"])
            elif level > 0.05:
                color = QColor(COLORS["gold"])
            else:
                color = QColor(COLORS["border"])
            painter.fillRect(x, y, bar_w, bar_h, color)

        painter.setPen(QPen(QColor(COLORS["gold"])))
        painter.drawRect(0, 0, w - 1, h - 1)
