"""Aspetto del programma: tema chiaro fisso, caratteri grandi, colori degli stati, icone.

Tutti i colori sono scritti in modo esplicito e il tema chiaro è forzato: con il tema
scuro di Windows i pulsanti restano leggibili (prima il testo diventava bianco su bianco).
"""
from PySide6.QtCore import Qt, QByteArray, QRectF
from PySide6.QtGui import QColor, QIcon, QPixmap, QPainter, QBrush, QPen, QPalette, QFont
from PySide6.QtSvg import QSvgRenderer

# ---------------------------------------------------------------- colori
SFONDO = '#F4F5F7'
CARTA = '#FFFFFF'
BORDO = '#E3E6EB'
BORDO_FORTE = '#D3D8DF'
LINEA = '#EEF0F3'
TESTO = '#1B2430'
TESTO_2 = '#5B6573'          # testo secondario (contrasto 5,9:1 sul bianco)
SPENTO = '#9AA3AF'
BLU = '#1D5FD1'
BLU_SCURO = '#164AA6'
BLU_CHIARO = '#EAF1FD'
VERDE = '#1E7A46'
VERDE_SCURO = '#17603A'
VERDE_CHIARO = '#E7F3EC'
AMBRA = '#9A5B00'
AMBRA_CHIARO = '#FFF6E5'
AMBRA_BORDO = '#F2D49B'
ROSSO = '#B42318'
ROSSO_CHIARO = '#FDECEA'
ROSSO_BORDO = '#F4B7B0'

COLORI_STATO = {
    'Da elaborare': '#5B6573',
    'Pronta': BLU,
    'Da controllare': AMBRA,
    'Confermata': VERDE,
    'Errore': ROSSO,
}
# sfondo, bordo, testo del riquadro di stato
RIQUADRO_STATO = {
    'Da elaborare': ('#F1F3F6', BORDO, TESTO),
    'Pronta': (BLU_CHIARO, '#BCD2F5', '#123F8C'),
    'Da controllare': (AMBRA_CHIARO, AMBRA_BORDO, '#5C4A26'),
    'Confermata': (VERDE_CHIARO, '#B5DBC4', '#114A2B'),
    'Errore': (ROSSO_CHIARO, ROSSO_BORDO, '#7A1A12'),
}

FONT = '"Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif'


def font_base(px=15, peso=QFont.Normal):
    f = QFont()
    f.setFamilies(['Segoe UI', 'Inter', 'Helvetica Neue', 'Arial'])
    f.setPixelSize(px)
    f.setWeight(peso)
    return f


FOGLIO = f"""
QWidget {{ font-family: {FONT}; font-size: 15px; color: {TESTO}; }}
QMainWindow, QDialog, QWidget#pagina {{ background: {SFONDO}; }}
QWidget#trasparente, QScrollArea#trasparente, QScrollArea#trasparente > QWidget > QWidget {{ background: transparent; }}
QToolTip {{ background: {TESTO}; color: white; border: none; padding: 6px 8px; border-radius: 6px; }}

/* ---------- barra in alto */
QFrame#barra {{ background: {CARTA}; border: none; border-bottom: 1px solid {BORDO}; }}
QLabel#marchio {{ font-size: 18px; font-weight: 700; }}
QPushButton#passo {{ background: transparent; border: none; border-radius: 18px; color: {TESTO_2};
                    font-weight: 500; padding: 8px 16px; min-height: 20px; }}
QPushButton#passo:hover {{ background: #EEF1F5; }}
QPushButton#passo:checked {{ background: {BLU_CHIARO}; color: {BLU}; font-weight: 600; }}
QPushButton#passo:disabled {{ color: {SPENTO}; background: transparent; }}
QLabel#salvato {{ color: {TESTO_2}; font-size: 14px; }}
QFrame#trattino {{ background: {BORDO_FORTE}; max-height: 1px; min-height: 1px; min-width: 28px; max-width: 28px; }}

/* ---------- pulsanti */
QPushButton, QToolButton {{ background: {CARTA}; color: {TESTO}; border: 1px solid {BORDO_FORTE};
                           border-radius: 10px; padding: 0 16px; min-height: 42px; font-weight: 500; }}
QPushButton:hover, QToolButton:hover {{ background: #F3F6FA; border-color: #BCC4CF; }}
QPushButton:pressed, QToolButton:pressed {{ background: #E8ECF2; }}
QPushButton:checked {{ background: {BLU_CHIARO}; border: 2px solid {BLU}; color: {BLU}; }}
QPushButton:disabled, QToolButton:disabled {{ background: #F6F7F9; color: {SPENTO}; border-color: {BORDO}; }}
QPushButton:focus {{ outline: none; }}
QPushButton#primario {{ background: {BLU}; border: 1px solid {BLU}; color: white; font-weight: 600; }}
QPushButton#primario:hover {{ background: {BLU_SCURO}; border-color: {BLU_SCURO}; }}
QPushButton#primario:disabled {{ background: #A9C1EC; border-color: #A9C1EC; color: white; }}
QPushButton#conferma {{ background: {VERDE}; border: 1px solid {VERDE}; color: white; font-weight: 600; }}
QPushButton#conferma:hover {{ background: {VERDE_SCURO}; }}
QPushButton#conferma:checked {{ background: {CARTA}; border: 1px solid #B5DBC4; color: {VERDE}; }}
QPushButton#conferma:disabled {{ background: #F6F7F9; color: {SPENTO}; border-color: {BORDO}; }}
QPushButton#collegamento {{ background: transparent; border: none; color: {BLU}; padding: 0 4px;
                           min-height: 24px; font-size: 14px; font-weight: 500; }}
QPushButton#collegamento:hover {{ color: {BLU_SCURO}; text-decoration: underline; }}
QPushButton#icona {{ padding: 0; min-width: 44px; max-width: 44px; min-height: 44px; max-height: 44px; }}

/* barra degli strumenti sopra il disegno */
QFrame#galleggiante {{ background: {CARTA}; border: 1px solid #DDE1E7; border-radius: 12px; }}
QFrame#galleggiante QPushButton {{ background: transparent; border: none; border-radius: 8px;
                                  min-height: 38px; padding: 0 12px; font-size: 14px; font-weight: 600; }}
QFrame#galleggiante QPushButton:hover {{ background: #EEF1F5; }}
QFrame#galleggiante QPushButton:checked {{ background: {BLU}; color: white; border: none; }}
QFrame#galleggiante QPushButton:disabled {{ background: transparent; color: {SPENTO}; }}
QFrame#galleggiante QPushButton#icona {{ min-width: 38px; max-width: 38px; min-height: 38px; max-height: 38px; }}
QFrame#separatore {{ background: {BORDO}; min-width: 1px; max-width: 1px; }}

/* ---------- schede (riquadri bianchi) */
QFrame#scheda {{ background: {CARTA}; border: 1px solid {BORDO}; border-radius: 14px; }}
QFrame#scheda QLabel {{ background: transparent; }}
QGroupBox {{ background: {CARTA}; border: 1px solid {BORDO}; border-radius: 14px; margin-top: 0;
            padding: 38px 14px 14px 14px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: padding; subcontrol-position: top left; left: 16px; top: 14px;
                   color: {TESTO_2}; font-size: 13px; font-weight: 600; background: transparent; }}
QLabel#sezione {{ color: {TESTO_2}; font-size: 13px; font-weight: 600; letter-spacing: 0.5px; }}
QLabel#titolo {{ font-size: 20px; font-weight: 700; }}
QLabel#titolo_grande {{ font-size: 22px; font-weight: 700; }}
QLabel#sottotitolo, QLabel#nota {{ color: {TESTO_2}; font-size: 14px; }}
QLabel#numero {{ font-size: 26px; font-weight: 700; }}
QLabel#totale {{ font-size: 24px; font-weight: 700; }}
QLabel#suggerimento {{ font-size: 18px; color: {TESTO_2}; }}
QLabel#aiuto {{ color: #3F4855; font-size: 14px; }}
QFrame#barra_aiuto {{ background: {CARTA}; border: 1px solid {BORDO}; border-radius: 10px; }}
QLabel#banner {{ background: {BLU_CHIARO}; border: 1px solid #BCD2F5; border-radius: 12px; padding: 12px 16px;
                color: #123F8C; }}
QLabel#avviso {{ background: {AMBRA_CHIARO}; border: 1px solid {AMBRA_BORDO}; border-radius: 10px;
                padding: 10px 14px; color: #5C4A26; font-size: 14px; }}

/* ---------- campi */
QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox {{ background: {CARTA}; color: {TESTO}; border: 1px solid {BORDO_FORTE};
    border-radius: 10px; padding: 0 10px; min-height: 40px; selection-background-color: {BLU}; selection-color: white; }}
QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QComboBox:focus {{ border: 2px solid {BLU}; }}
QLineEdit:disabled, QDoubleSpinBox:disabled, QSpinBox:disabled, QComboBox:disabled {{ background: #F6F7F9; color: {SPENTO}; border-color: {BORDO}; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button, QSpinBox::up-button, QSpinBox::down-button {{ width: 22px; border: none; }}
QComboBox QAbstractItemView {{ background: {CARTA}; color: {TESTO}; selection-background-color: {BLU_CHIARO};
    selection-color: {TESTO}; border: 1px solid {BORDO}; }}
QCheckBox, QRadioButton {{ spacing: 10px; background: transparent; color: {TESTO}; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 20px; height: 20px; }}
QCheckBox::indicator {{ border: 2px solid #8A94A3; border-radius: 5px; background: {CARTA}; }}
QCheckBox::indicator:checked {{ border-color: {BLU}; background: {BLU}; image: url(@SPUNTA@); }}
QCheckBox::indicator:disabled {{ border-color: {BORDO}; background: #F6F7F9; }}
QRadioButton::indicator {{ width: 16px; height: 16px; border: 2px solid #8A94A3; border-radius: 10px; background: {CARTA}; }}
QRadioButton::indicator:checked {{ border-color: {BLU}; background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5,
    stop:0 {BLU}, stop:0.52 {BLU}, stop:0.6 {CARTA}, stop:1 {CARTA}); }}
QListWidget::indicator, QTableWidget::indicator {{ width: 18px; height: 18px; border: 2px solid #8A94A3;
    border-radius: 5px; background: {CARTA}; }}
QListWidget::indicator:checked, QTableWidget::indicator:checked {{ border-color: {BLU}; background: {BLU};
    image: url(@SPUNTA@); }}
QCheckBox#formato {{ background: {CARTA}; border: 2px solid {BORDO}; border-radius: 10px; padding: 10px 12px; }}
QCheckBox#formato:checked {{ background: #F5F8FE; border-color: {BLU}; }}

/* ---------- elenchi, tabelle, barre */
QListWidget, QListView, QTableWidget, QTableView {{ background: {CARTA}; color: {TESTO}; border: 1px solid {BORDO};
    border-radius: 12px; outline: none; selection-background-color: {BLU_CHIARO}; selection-color: {TESTO};
    alternate-background-color: #F7F8FA; gridline-color: {LINEA}; }}
QListWidget#piatto, QListView#piatto {{ border: none; background: transparent; }}
QListWidget::item {{ padding: 4px; border-radius: 8px; color: {TESTO}; }}
QListWidget::item:selected {{ background: {BLU_CHIARO}; color: {TESTO}; }}
QListWidget::item:hover {{ background: #F3F5F8; }}
QHeaderView::section {{ background: #F7F8FA; color: {TESTO_2}; border: none; border-bottom: 1px solid {BORDO};
    padding: 8px 10px; font-size: 13px; font-weight: 600; }}
QTableCornerButton::section {{ background: #F7F8FA; border: none; }}
QProgressBar {{ background: {LINEA}; border: none; border-radius: 6px; min-height: 12px; max-height: 12px;
    text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {BLU}; border-radius: 6px; }}
QProgressBar#avanzamento {{ min-height: 8px; max-height: 8px; border-radius: 4px; }}
QProgressBar#avanzamento::chunk {{ background: {VERDE}; border-radius: 4px; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
QScrollBar::handle {{ background: #C5CBD3; border-radius: 4px; min-height: 30px; min-width: 30px; }}
QScrollBar::handle:hover {{ background: #9AA3AF; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: transparent; width: 12px; }}
QStatusBar {{ background: {CARTA}; color: {TESTO_2}; border-top: 1px solid {BORDO}; }}
QMenu {{ background: {CARTA}; color: {TESTO}; border: 1px solid {BORDO}; padding: 4px; }}
QMenu::item:selected {{ background: {BLU_CHIARO}; }}
QMessageBox QLabel {{ color: {TESTO}; }}
QGraphicsView {{ border: none; background: {CARTA}; }}
"""


def palette_chiara():
    p = QPalette()
    ruoli = {
        QPalette.Window: SFONDO, QPalette.WindowText: TESTO, QPalette.Base: CARTA, QPalette.AlternateBase: '#F7F8FA',
        QPalette.Text: TESTO, QPalette.Button: CARTA, QPalette.ButtonText: TESTO, QPalette.BrightText: '#FFFFFF',
        QPalette.Highlight: BLU, QPalette.HighlightedText: '#FFFFFF', QPalette.ToolTipBase: TESTO,
        QPalette.ToolTipText: '#FFFFFF', QPalette.PlaceholderText: SPENTO, QPalette.Link: BLU,
        QPalette.Light: '#FFFFFF', QPalette.Midlight: '#F3F5F8', QPalette.Mid: BORDO_FORTE, QPalette.Dark: '#9AA3AF',
        QPalette.Shadow: '#5B6573',
    }
    for ruolo, c in ruoli.items():
        p.setColor(QPalette.All, ruolo, QColor(c))
    for ruolo in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, ruolo, QColor(SPENTO))
    return p


def applica_tema(app):
    """Tema chiaro sempre, anche se Windows è impostato sul tema scuro."""
    try:
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    except AttributeError:        # Qt più vecchio di 6.8
        pass
    app.setStyle('Fusion')
    app.setPalette(palette_chiara())
    app.setFont(font_base())
    spunta = _registra_risorse()
    app.setStyleSheet(FOGLIO.replace('@SPUNTA@', spunta))


# ---------------------------------------------------------------- icone
TRATTI = {
    'spunta': '<path d="M5 12l5 5L20 7"/>',
    'sinistra': '<path d="M15 6l-6 6 6 6"/>',
    'destra': '<path d="M9 6l6 6-6 6"/>',
    'cartella': '<path d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z"/>',
    'scarica': '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
    'avviso': '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18h.01"/>',
    'info': '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/>',
    'errore': '<circle cx="12" cy="12" r="9"/><path d="M15 9l-6 6M9 9l6 6"/>',
    'annulla': '<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 010 12h-3"/>',
    'ripeti': '<path d="M15 14l5-5-5-5"/><path d="M20 9H10a6 6 0 000 12h3"/>',
    'piu': '<path d="M12 5v14M5 12h14"/>',
    'meno': '<path d="M5 12h14"/>',
    'inquadra': '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    'pagina': '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/>',
    'freccia': '<path d="M5 12h14M13 6l6 6-6 6"/>',
    'riapri': '<path d="M4 12a8 8 0 1 0 3-6.3"/><path d="M4 4v5h5"/>',
    'aiuto': '<circle cx="12" cy="12" r="9"/><path d="M9.6 9.4a2.5 2.5 0 014.9.6c0 1.6-2.5 2.1-2.5 3.6M12 17h.01"/>',
}


def svg(nome, colore=TESTO, spessore=2.0):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
            f'stroke="{colore}" stroke-width="{spessore}" stroke-linecap="round" stroke-linejoin="round">'
            f'{TRATTI[nome]}</svg>')


def pixmap_svg(testo, lato, rapporto=2.0):
    pm = QPixmap(int(lato * rapporto), int(lato * rapporto))
    pm.fill(Qt.transparent)
    r = QSvgRenderer(QByteArray(testo.encode()))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    pm.setDevicePixelRatio(rapporto)
    return pm


def icona(nome, colore=TESTO, lato=20, spessore=2.0, colore_spento=SPENTO, colore_attivo=None):
    """Icona a tratto. colore_attivo: colore quando il pulsante è premuto (checked)."""
    ic = QIcon()
    ic.addPixmap(pixmap_svg(svg(nome, colore, spessore), lato), QIcon.Normal, QIcon.Off)
    ic.addPixmap(pixmap_svg(svg(nome, colore_spento, spessore), lato), QIcon.Disabled, QIcon.Off)
    if colore_attivo:
        ic.addPixmap(pixmap_svg(svg(nome, colore_attivo, spessore), lato), QIcon.Normal, QIcon.On)
    return ic


_RISORSE = {}


def _registra_risorse():
    """Il segno di spunta delle caselle, servito come file virtuale al foglio di stile."""
    if _RISORSE:
        return _RISORSE['spunta']
    from PySide6.QtCore import QTemporaryDir
    d = QTemporaryDir()
    d.setAutoRemove(True)
    percorso = d.path() + '/spunta.svg'
    with open(percorso, 'w', encoding='utf-8') as f:
        f.write(svg('spunta', '#FFFFFF', 3))
    _RISORSE['dir'] = d          # resta viva finché il programma è aperto
    _RISORSE['spunta'] = percorso.replace('\\', '/')
    return _RISORSE['spunta']


def logo(lato=32):
    """Il marchio: quattro zone colorate su fondo blu."""
    pm = QPixmap(lato * 2, lato * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = lato * 2
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(BLU))
    p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.25, s * 0.25)
    m, g = s * 0.19, s * 0.06
    c = (s - 2 * m - g) / 2
    for i, col in enumerate(('#FFAD5B', '#32CD32', '#FFD700', '#7B7BC0')):
        x = m + (i % 2) * (c + g)
        y = m + (i // 2) * (c + g)
        p.setBrush(QColor(col))
        p.drawRoundedRect(QRectF(x, y, c, c), s * 0.04, s * 0.04)
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def icona_stato(stato, lato=14):
    pm = QPixmap(lato * 2, lato * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QBrush(QColor(COLORI_STATO.get(stato or 'Da elaborare', '#888'))))
    p.setPen(Qt.NoPen)
    p.drawEllipse(QRectF(lato * 0.5, lato * 0.5, lato, lato))
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def icona_colore(hx, lato=18):
    pm = QPixmap(lato * 2, lato * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QBrush(QColor(hx)))
    p.setPen(QPen(QColor(0, 0, 0, 40), 2))
    p.drawRoundedRect(QRectF(1, 1, lato * 2 - 2, lato * 2 - 2), lato * 0.5, lato * 0.5)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)
