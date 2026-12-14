"""Visual design system: palette, typography and the global Qt stylesheet.

Every page uses these tokens only — no page defines its own colours — so the
whole application stays visually consistent.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from PySide6.QtGui import QColor, QFont, QFontDatabase

from config.settings import PROJECT_ROOT

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Palette:
    bg0: str = "#060B17"        # window
    bg1: str = "#0A1224"        # sidebar / header
    surface: str = "#0E1A31"    # cards
    surface2: str = "#132341"   # raised / hover
    surface3: str = "#192C52"   # pressed / selected
    border: str = "#1C2C4C"
    border_soft: str = "#16233F"
    text: str = "#E7EEF9"
    muted: str = "#93A3BF"
    dim: str = "#5E6F8E"
    cyan: str = "#22D3EE"
    teal: str = "#2DD4BF"
    cyan_dark: str = "#0E7490"
    success: str = "#34D399"
    warning: str = "#F5B544"
    danger: str = "#F87171"
    violet: str = "#A78BFA"


P = Palette()
FONT_FAMILY = "Inter"
FONT_STACK = '"Inter", "Segoe UI Variable", "Segoe UI", "Helvetica Neue", Arial'


def rgba(hex_color: str, alpha: float) -> str:
    c = QColor(hex_color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha:.3f})"


def qcolor(hex_color: str, alpha: float = 1.0) -> QColor:
    c = QColor(hex_color)
    c.setAlphaF(alpha)
    return c


_FONTS_LOADED = False


def load_fonts() -> str:
    """Register bundled fonts once per process; return the family name that will be used."""
    global _FONTS_LOADED
    if _FONTS_LOADED:
        return FONT_FAMILY
    _FONTS_LOADED = True
    loaded = False
    for f in sorted((PROJECT_ROOT / "assets" / "fonts").glob("*.otf")):
        if QFontDatabase.addApplicationFont(str(f)) >= 0:
            loaded = True
    if not loaded:
        log.warning("Bundled Inter font not loaded; falling back to system UI font")
    return FONT_FAMILY


def app_font(size: int = 10) -> QFont:
    f = QFont(FONT_FAMILY, size)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return f


def build_stylesheet() -> str:
    p = P
    return f"""
* {{
    font-family: {FONT_STACK};
    color: {p.text};
    outline: none;
}}
QMainWindow, #Root {{ background: {p.bg0}; }}
#Content {{
    background: qradialgradient(cx:0.85, cy:0.0, radius:1.1, fx:0.85, fy:0.0,
        stop:0 {rgba(p.cyan, 0.07)}, stop:0.45 {rgba(p.bg0, 0)}, stop:1 {rgba(p.bg0, 0)});
}}
QToolTip {{
    background: {p.surface2}; color: {p.text}; border: 1px solid {p.border};
    padding: 6px 8px; border-radius: 6px; font-size: 12px;
}}

/* ---------- Sidebar ---------- */
#Sidebar {{ background: {p.bg1}; border-right: 1px solid {p.border_soft}; }}
#AppName {{ font-size: 15px; font-weight: 700; letter-spacing: 0.5px; }}
#AppTag {{ font-size: 11px; color: {p.dim}; }}
#NavSection {{ font-size: 10px; font-weight: 600; color: {p.dim}; letter-spacing: 1.4px; padding: 14px 12px 6px 14px; }}
QPushButton#NavButton {{
    text-align: left; padding: 10px 12px 10px 14px; border: none; border-radius: 10px;
    font-size: 13px; font-weight: 500; color: {p.muted}; background: transparent;
}}
QPushButton#NavButton:hover {{ background: {rgba(p.cyan, 0.06)}; color: {p.text}; }}
QPushButton#NavButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {rgba(p.cyan, 0.16)}, stop:1 {rgba(p.cyan, 0.02)});
    color: {p.text}; font-weight: 600;
}}
#SidebarFooter {{ background: {rgba(p.surface, 0.7)}; border: 1px solid {p.border_soft}; border-radius: 12px; }}

/* ---------- Header ---------- */
#Header {{ background: transparent; border-bottom: 1px solid {p.border_soft}; }}
#PageTitle {{ font-size: 21px; font-weight: 700; }}
#PageSubtitle {{ font-size: 12.5px; color: {p.muted}; }}
#Disclaimer {{ background: {p.bg1}; border-top: 1px solid {p.border_soft}; }}
#DisclaimerText {{ font-size: 11px; color: {p.dim}; }}

/* ---------- Cards ---------- */
#Card {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {rgba(p.surface2, 0.78)}, stop:1 {rgba(p.surface, 0.78)});
    border: 1px solid {p.border}; border-radius: 16px;
}}
#CardTitle {{ font-size: 13.5px; font-weight: 600; }}
#CardSubtitle {{ font-size: 11.5px; color: {p.muted}; }}
#Muted {{ color: {p.muted}; font-size: 12px; }}
#Dim {{ color: {p.dim}; font-size: 11.5px; }}
#Value {{ font-size: 22px; font-weight: 700; }}
#ValueSmall {{ font-size: 14px; font-weight: 600; }}
#Mono {{ font-family: "Cascadia Mono", "JetBrains Mono", Consolas, monospace; font-size: 12px; color: {p.muted}; }}
#KeyLabel {{ color: {p.dim}; font-size: 11.5px; }}
#ValLabel {{ color: {p.text}; font-size: 12.5px; font-weight: 500; }}
#Divider {{ background: {p.border_soft}; max-height: 1px; min-height: 1px; }}

/* ---------- Buttons ---------- */
QPushButton {{
    background: {p.surface2}; border: 1px solid {p.border}; border-radius: 10px;
    padding: 8px 14px; font-size: 12.5px; font-weight: 500; min-height: 18px;
}}
QPushButton:hover {{ background: {p.surface3}; border-color: {rgba(p.cyan, 0.35)}; }}
QPushButton:pressed {{ background: {p.border}; }}
QPushButton:disabled {{ color: {p.dim}; background: {rgba(p.surface2, 0.5)}; border-color: {p.border_soft}; }}
QPushButton#Primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p.cyan}, stop:1 {p.teal});
    color: #04212B; border: none; font-weight: 700;
}}
QPushButton#Primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #5EE7F7, stop:1 #5EEAD4); }}
QPushButton#Primary:disabled {{ background: {rgba(p.cyan, 0.18)}; color: {rgba(p.text, 0.4)}; }}
QPushButton#Ghost {{ background: transparent; border: 1px solid transparent; color: {p.muted}; }}
QPushButton#Ghost:hover {{ background: {rgba(p.cyan, 0.07)}; color: {p.text}; }}
QPushButton#Danger:hover {{ border-color: {rgba(p.danger, 0.6)}; color: {p.danger}; }}
QPushButton#Segment {{
    background: transparent; border: none; border-radius: 8px; padding: 6px 9px; color: {p.muted};
    min-height: 14px; font-size: 12px;
}}
QPushButton#Segment:checked {{ background: {p.surface3}; color: {p.text}; font-weight: 600; }}
QPushButton#Segment:hover:!checked {{ color: {p.text}; }}
#SegmentBar {{ background: {p.bg1}; border: 1px solid {p.border}; border-radius: 10px; }}
QPushButton#QuickAction {{
    text-align: left; padding: 14px; border-radius: 14px; background: {rgba(p.surface2, 0.6)};
    font-size: 12.5px; font-weight: 600;
}}
QPushButton#QuickAction:hover {{ background: {rgba(p.cyan, 0.09)}; border-color: {rgba(p.cyan, 0.45)}; }}
QPushButton#MicButton {{
    border-radius: 26px; min-width: 52px; max-width: 52px; min-height: 52px; max-height: 52px; padding: 0;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p.cyan}, stop:1 {p.teal}); border: none;
}}
QPushButton#MicButton:checked {{ background: {p.danger}; }}

/* ---------- Inputs ---------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {{
    background: {p.bg1}; border: 1px solid {p.border}; border-radius: 10px;
    padding: 8px 10px; font-size: 12.5px; selection-background-color: {p.cyan_dark};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {{ border-color: {rgba(p.cyan, 0.7)}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: {p.dim}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{
    background: {p.surface2}; border: 1px solid {p.border}; selection-background-color: {p.surface3}; padding: 4px;
}}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QCheckBox {{ font-size: 12.5px; spacing: 8px; }}
QCheckBox::indicator {{ width: 34px; height: 18px; border-radius: 9px; background: {p.border}; }}
QCheckBox::indicator:checked {{ background: {p.teal}; }}

QSlider::groove:horizontal {{ height: 4px; background: {p.border}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {p.cyan}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {p.text}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; border: 2px solid {p.cyan};
}}

/* ---------- Scroll ---------- */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {p.dim}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p.border}; border-radius: 4px; min-width: 30px; }}

/* ---------- Tables ---------- */
QTableWidget {{
    background: transparent; border: none; gridline-color: transparent; font-size: 12.5px;
    alternate-background-color: {rgba(p.surface2, 0.35)};
}}
QTableWidget::item {{ padding: 6px 8px; border-bottom: 1px solid {p.border_soft}; }}
QTableWidget::item:selected {{ background: {rgba(p.cyan, 0.10)}; color: {p.text}; }}
QHeaderView::section {{
    background: transparent; color: {p.dim}; border: none; border-bottom: 1px solid {p.border};
    padding: 6px 8px; font-size: 11px; font-weight: 600; text-transform: uppercase;
}}

QGraphicsView {{ background: {p.bg0}; border: 1px solid {p.border_soft}; border-radius: 12px; }}
QListWidget {{ background: transparent; border: none; font-size: 12.5px; }}
QListWidget::item {{ padding: 8px; border-radius: 8px; }}
QListWidget::item:hover {{ background: {rgba(p.cyan, 0.06)}; }}
QListWidget::item:selected {{ background: {rgba(p.cyan, 0.12)}; color: {p.text}; }}
"""
