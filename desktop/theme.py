"""Chinese ink–lacquer visual theme for AI GF."""

from PySide6.QtGui import QFont, QFontDatabase


# Ink paper + vermillion + gold (classical Chinese; not purple tech)
COLORS = {
    "ink": "#14100C",
    "lacquer": "#1E1612",
    "panel": "#2A1F18",
    "panel_soft": "#34261C",
    "vermillion": "#C23A2B",
    "vermillion_hot": "#E04A38",
    "vermillion_deep": "#8E2418",
    "gold": "#C9A227",
    "gold_soft": "#E4C96A",
    "jade": "#3D7A62",
    "cream": "#F3E6D0",
    "muted": "#A89078",
    "user": "#6BA3C4",
    "border": "#5C3D28",
}

BRAND_CN = "月华"
BRAND_EN = "Yuehua"
COMPANION_NAME = "月华"

STAGE_CN = {
    "stranger": "初识",
    "acquaintance": "相识",
    "friend": "友人",
    "close_friend": "知己",
    "intimate": "贴心",
}


def pick_ui_font(point_size: int = 10, bold: bool = False) -> QFont:
    families = QFontDatabase.families()
    for name in (
        "Microsoft YaHei UI",
        "Microsoft YaHei",
        "PingFang SC",
        "Noto Sans SC",
        "Source Han Sans SC",
        "SimHei",
    ):
        if name in families:
            font = QFont(name, point_size)
            if bold:
                font.setWeight(QFont.Weight.Bold)
            return font
    font = QFont("Segoe UI", point_size)
    if bold:
        font.setWeight(QFont.Weight.Bold)
    return font


def pick_display_font(point_size: int = 16) -> QFont:
    families = QFontDatabase.families()
    for name in ("KaiTi", "STKaiti", "FangSong", "SimSun", "Microsoft YaHei"):
        if name in families:
            font = QFont(name, point_size, QFont.Weight.Bold)
            return font
    return pick_ui_font(point_size, bold=True)


def stylesheet() -> str:
    c = COLORS
    return f"""
        QMainWindow, QWidget {{
            background-color: {c["ink"]};
            color: {c["cream"]};
        }}
        QSplitter::handle {{
            background: {c["border"]};
            width: 2px;
        }}
        QTextEdit, QLineEdit, QListWidget {{
            background-color: {c["panel"]};
            border: 1px solid {c["border"]};
            border-radius: 2px;
            padding: 10px;
            color: {c["cream"]};
            selection-background-color: {c["vermillion_deep"]};
            selection-color: {c["cream"]};
        }}
        QListWidget::item {{
            padding: 8px 6px;
            border-bottom: 1px solid {c["border"]};
        }}
        QListWidget::item:selected {{
            background-color: {c["vermillion_deep"]};
            color: {c["gold_soft"]};
        }}
        QListWidget::item:hover {{
            background-color: {c["panel_soft"]};
        }}
        QPushButton {{
            background-color: {c["vermillion"]};
            color: {c["cream"]};
            border: 1px solid {c["gold"]};
            border-radius: 2px;
            padding: 8px 16px;
            font-weight: bold;
        }}
        QPushButton:hover {{
            background-color: {c["vermillion_hot"]};
            border-color: {c["gold_soft"]};
        }}
        QPushButton:pressed {{
            background-color: {c["vermillion_deep"]};
        }}
        QPushButton#micBtn {{
            font-size: 18px;
            padding: 4px;
            border-radius: 22px;
            background-color: {c["vermillion"]};
        }}
        QPushButton#micBtn:pressed, QPushButton#bigMicBtn:pressed {{
            background-color: {c["vermillion_deep"]};
        }}
        QPushButton#bigMicBtn {{
            border-radius: 4px;
            background-color: {c["vermillion"]};
            border: 1px solid {c["gold"]};
            min-height: 56px;
        }}
        QLabel {{
            color: {c["muted"]};
        }}
        QLabel#brandTitle {{
            color: {c["gold_soft"]};
            letter-spacing: 2px;
        }}
        QLabel#sectionTitle {{
            color: {c["gold"]};
            font-weight: bold;
            padding: 4px 0;
            border-bottom: 1px solid {c["border"]};
        }}
        QLabel#headerTitle {{
            color: {c["cream"]};
        }}
        QLabel#sealLabel {{
            color: {c["vermillion"]};
            font-weight: bold;
        }}
        QLabel#voiceStatus {{
            color: {c["gold_soft"]};
            padding: 8px;
        }}
        QLabel#typingLabel {{
            color: {c["gold_soft"]};
            font-style: italic;
            font-size: 13px;
        }}
        QLabel#relValue {{
            color: {c["cream"]};
            padding: 2px 0;
        }}
        QWidget#typingBar {{
            background-color: {c["panel_soft"]};
            border: 1px solid {c["vermillion"]};
            border-radius: 2px;
        }}
        QWidget#brandBar {{
            background-color: {c["lacquer"]};
            border-bottom: 2px solid {c["gold"]};
        }}
        QWidget#sidePanel, QWidget#statusPanel {{
            background-color: {c["lacquer"]};
            border: 1px solid {c["border"]};
        }}
        QCheckBox {{
            color: {c["muted"]};
            spacing: 8px;
        }}
        QCheckBox::indicator {{
            width: 16px;
            height: 16px;
            border: 1px solid {c["gold"]};
            background: {c["panel"]};
            border-radius: 2px;
        }}
        QCheckBox::indicator:checked {{
            background: {c["vermillion"]};
            border-color: {c["gold_soft"]};
        }}
        QScrollBar:vertical {{
            background: {c["ink"]};
            width: 10px;
            margin: 0;
        }}
        QScrollBar::handle:vertical {{
            background: {c["border"]};
            min-height: 24px;
            border-radius: 2px;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0;
        }}
    """
