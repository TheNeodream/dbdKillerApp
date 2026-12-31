"""Colors, fonts and the style sheet."""

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

BG = "#141416"
PANEL = "#1d1d20"
RAISED = "#29292d"
LINE = "#3a3a40"
TEXT = "#ecebe8"
MUTED = "#a3a19c"
GREEN = "#1f8a43"
GREEN_HOVER = "#27a351"
RED = "#b3202a"
RED_HOVER = "#cf2b36"

PERK_COLOR = "#5f3680"
RARITY_COLORS = {
    "Common": "#8a6a4f",
    "Uncommon": "#4c9a3f",
    "Rare": "#4a72c4",
    "Very Rare": "#8d4fc0",
    "Visceral": "#dd2a5f",
}

STREAM_KEY = "#00ff00"

HEADING_FONT = "Bahnschrift SemiBold Condensed"
BODY_FONT = "Segoe UI"


def heading(pixels: int) -> QFont:
    font = QFont([HEADING_FONT, BODY_FONT])
    font.setPixelSize(pixels)
    return font


STYLE = f"""
* {{ font-family: "{BODY_FONT}"; font-size: 14px; color: {TEXT}; }}
QMainWindow, QDialog, #page {{ background: {BG}; }}
QScrollArea, #scrollBody {{ background: transparent; border: none; }}

#topBar {{ background: {PANEL}; border-bottom: 1px solid {LINE}; }}
#panel, #row {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 6px; }}
#row[state="won"] {{ background: #232326; border-color: #2c2c30; }}
#drawer {{
    background: {PANEL}; border: 1px solid {LINE}; border-top: none;
    border-bottom-left-radius: 8px; border-bottom-right-radius: 8px;
}}

/* The key color has to match the Color Key filter in OBS. */
#stream {{ background: {STREAM_KEY}; }}
#streamCard {{ background: {BG}; border: 2px solid {LINE}; }}

#muted {{ color: {MUTED}; }}
#statValue {{ font-family: "{HEADING_FONT}"; font-size: 22px; }}
#error {{ color: #ff8a8f; }}
#good {{ color: #5fd486; }}

QPushButton {{
    background: {RAISED}; border: 1px solid {LINE}; border-radius: 6px;
    padding: 8px 16px; min-height: 20px;
}}
QPushButton:hover {{ background: #35353a; }}
QPushButton:focus {{ border-color: {TEXT}; }}
QPushButton:disabled {{ color: #6d6b68; background: #202023; border-color: #2c2c30; }}
QPushButton[kind="green"], QPushButton[kind="red"] {{
    font-family: "{HEADING_FONT}"; font-size: 18px; color: white; padding: 7px 20px;
}}
QPushButton[kind="green"] {{ background: {GREEN}; border-color: {GREEN}; }}
QPushButton[kind="green"]:hover {{ background: {GREEN_HOVER}; }}
QPushButton[kind="red"] {{ background: {RED}; border-color: {RED}; }}
QPushButton[kind="red"]:hover {{ background: {RED_HOVER}; }}
QPushButton[kind="green"]:focus, QPushButton[kind="red"]:focus {{ border-color: white; }}
QPushButton[kind="green"]:disabled, QPushButton[kind="red"]:disabled {{
    color: #6d6b68; background: #202023; border-color: #2c2c30;
}}
QPushButton[kind="quiet"] {{ background: transparent; border-color: transparent; color: {MUTED}; }}
QPushButton[kind="quiet"]:hover {{ color: {TEXT}; background: {RAISED}; }}
QPushButton[kind="quiet"]:focus {{ border-color: {TEXT}; }}

QPushButton[mark="win"], QPushButton[mark="lost"] {{ min-width: 64px; font-weight: 600; }}
QPushButton[mark="win"] {{ color: #5fd486; }}
QPushButton[mark="lost"] {{ color: #ff8a8f; }}
QPushButton[mark="win"]:checked {{ background: {GREEN}; border-color: {GREEN}; color: white; }}
QPushButton[mark="lost"]:checked {{ background: {RED}; border-color: {RED}; color: white; }}
QPushButton[mark="win"]:checked:focus, QPushButton[mark="lost"]:checked:focus {{ border-color: white; }}

QPushButton[mark="kills"] {{
    font-family: "{HEADING_FONT}"; font-size: 20px; padding: 6px 0; min-width: 44px;
}}
QPushButton[mark="kills"]:checked {{ background: {TEXT}; color: {BG}; border-color: {TEXT}; }}

QPushButton[mark="period"] {{ padding: 4px 12px; }}
QPushButton[mark="period"]:checked {{ background: {TEXT}; color: {BG}; border-color: {TEXT}; }}

QComboBox, QLineEdit {{
    background: {RAISED}; border: 1px solid {LINE}; border-radius: 6px;
    padding: 8px 12px; min-height: 20px;
}}
QComboBox:focus, QLineEdit:focus {{ border-color: {TEXT}; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox QAbstractItemView {{
    background: {RAISED}; border: 1px solid {LINE}; selection-background-color: #45454c;
    outline: none;
}}

QCheckBox {{ spacing: 10px; padding: 4px 0; }}
QCheckBox::indicator {{
    width: 20px; height: 20px; border: 1px solid #6d6b68; border-radius: 4px; background: {RAISED};
}}
QCheckBox::indicator:checked {{ background: {GREEN}; border-color: {GREEN}; }}
QCheckBox::indicator:focus {{ border-color: {TEXT}; }}

QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
QScrollBar::handle:vertical {{
    background: #4a4a51; border-radius: 4px; min-height: 40px; margin: 2px;
}}
QScrollBar::handle:vertical:hover {{ background: #66666e; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    for role, color in {
        QPalette.ColorRole.Window: BG,
        QPalette.ColorRole.Base: PANEL,
        QPalette.ColorRole.Button: RAISED,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.Highlight: "#45454c",
        QPalette.ColorRole.HighlightedText: TEXT,
    }.items():
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(STYLE)
