"""Aspetto: caratteri grandi, colori degli stati."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap, QPainter, QBrush, QPen

COLORI_STATO = {
    'Da elaborare': '#6b6b6b',
    'Pronta': '#1565c0',
    'Da controllare': '#c46a00',
    'Confermata': '#2e7d32',
    'Errore': '#c62828',
}

FOGLIO = """
* { font-size: 11pt; }
QPushButton { padding: 6px 12px; border: 1px solid #b9b9b9; border-radius: 5px; background: #fafafa; }
QPushButton:hover { background: #eef4ff; border-color: #7aa7e8; }
QPushButton:checked { background: #d7e6ff; border: 2px solid #2a6ad8; }
QPushButton:disabled { color: #a0a0a0; background: #f0f0f0; }
QPushButton#primario { background: #2a6ad8; color: white; border-color: #1d4fa8; font-weight: bold; }
QPushButton#primario:hover { background: #3a7af0; }
QPushButton#primario:disabled { background: #9db7e2; }
QPushButton#conferma { background: #2e7d32; color: white; border-color: #1f5a22; font-weight: bold; }
QPushButton#conferma:checked { background: #e8f5e9; color: #2e7d32; }
QPushButton#grande { font-size: 13pt; padding: 10px 18px; }
QLabel#titolo { font-size: 13pt; font-weight: bold; color: #333; }
QLabel#suggerimento { font-size: 14pt; color: #666; }
QLabel#banner { background: #e8f1ff; border: 1px solid #9cbcf0; border-radius: 5px; padding: 8px; }
QLabel#stato { font-size: 12pt; font-weight: bold; padding: 6px 10px; border-radius: 5px; }
QLabel#aiuto { color: #444; background: #fffbe6; border: 1px solid #e8d98a; border-radius: 5px; padding: 6px; }
QLabel#totale { font-size: 12pt; font-weight: bold; }
QListWidget { border: 1px solid #cfcfcf; }
QGroupBox { font-weight: bold; border: 1px solid #cfcfcf; border-radius: 5px; margin-top: 12px; padding-top: 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; }
"""


def icona_stato(stato, lato=14):
    pm = QPixmap(lato, lato)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QBrush(QColor(COLORI_STATO.get(stato or 'Da elaborare', '#888'))))
    p.setPen(QPen(QColor('white'), 1))
    p.drawEllipse(1, 1, lato - 2, lato - 2)
    p.end()
    return QIcon(pm)


def icona_colore(hx, lato=18):
    pm = QPixmap(lato, lato)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QBrush(QColor(hx)))
    p.setPen(QPen(QColor(hx).darker(150), 1))
    p.drawRoundedRect(1, 1, lato - 2, lato - 2, 3, 3)
    p.end()
    return QIcon(pm)
