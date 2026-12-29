"""A small, restrained stylesheet for the desktop window."""

from __future__ import annotations

STYLE_SHEET = """
QWidget {
    color: #1c2430;
    font-size: 13px;
}
QMainWindow, #root {
    background: #f5f6f8;
}
#header {
    background: #ffffff;
    border: 1px solid #e1e5ea;
    border-radius: 12px;
}
#appName {
    font-size: 24px;
    font-weight: 600;
    color: #14213d;
}
#tagline {
    color: #64748b;
}
#statusCard {
    background: #ffffff;
    border: 1px solid #e1e5ea;
    border-radius: 12px;
}
#statusCaption {
    color: #64748b;
    font-size: 12px;
}
#statusValue {
    font-size: 13px;
    font-weight: 600;
}
#transcriptCard {
    background: #ffffff;
    border: 1px solid #e1e5ea;
    border-radius: 12px;
}
QPlainTextEdit {
    background: #ffffff;
    border: 1px solid #e1e5ea;
    border-radius: 8px;
    padding: 10px;
    selection-background-color: #cfe0ff;
    selection-color: #14213d;
}
QPlainTextEdit:focus {
    border: 1px solid #8fb4f2;
}
QPushButton {
    background: #ffffff;
    border: 1px solid #cfd6df;
    border-radius: 8px;
    padding: 8px 16px;
    font-weight: 600;
}
QPushButton:hover:enabled {
    background: #f0f4fa;
}
QPushButton:pressed:enabled {
    background: #e3eaf5;
}
QPushButton:disabled {
    color: #9aa4b1;
    background: #f2f4f7;
    border-color: #e3e7ed;
}
QPushButton#primaryButton {
    background: #1f5dd8;
    border: 1px solid #1f5dd8;
    color: #ffffff;
}
QPushButton#primaryButton:hover:enabled {
    background: #1a4fba;
}
QPushButton#primaryButton:disabled {
    background: #c3d3ef;
    border-color: #c3d3ef;
    color: #ffffff;
}
QPushButton#stopButton {
    background: #ffffff;
    border: 1px solid #d64545;
    color: #b42323;
}
QPushButton#stopButton:hover:enabled {
    background: #fdf1f1;
}
QComboBox {
    background: #ffffff;
    color: #1c2430;
    border: 1px solid #cfd6df;
    border-radius: 8px;
    padding: 6px 10px;
    min-width: 90px;
}
QComboBox:disabled {
    color: #9aa4b1;
    background: #f2f4f7;
    border-color: #e3e7ed;
}
QComboBox QAbstractItemView {
    background: #ffffff;
    color: #1c2430;
    selection-background-color: #cfe0ff;
    selection-color: #14213d;
}
QMessageBox {
    background: #ffffff;
}
QMessageBox QLabel {
    color: #1c2430;
    background: transparent;
}
QMessageBox QPushButton {
    min-width: 96px;
}
#messageLabel {
    color: #475569;
}
#messageLabel[severity="error"] {
    color: #b42323;
    font-weight: 600;
}
#messageLabel[severity="info"] {
    color: #475569;
}
"""
