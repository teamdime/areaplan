"""Pagina 1: scelta della cartella e delle planimetrie da elaborare."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QIcon, QPixmap, QColor, QPainter, QFont, QPen, QBrush
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QListWidget,
                               QListWidgetItem, QListView, QAbstractItemView, QFrame)

from motore import progetto as PR
from .canvas import pil_a_pixmap
from .stile import COLORI_STATO, icona_stato

LATO = 150


def elenca_pdf(cartella: Path):
    """PDF della cartella (non nelle sottocartelle). I file *_MISURATA.pdf sono risultati: si saltano."""
    out = []
    for f in sorted(Path(cartella).iterdir(), key=lambda p: p.name.lower()):
        if f.is_file() and f.suffix.lower() == '.pdf' and not f.stem.upper().endswith('_MISURATA'):
            out.append(f.name)
    return out


def segnaposto(testo='…'):
    pm = QPixmap(LATO, int(LATO * 1.41))
    pm.fill(QColor('#f4f4f4'))
    p = QPainter(pm)
    p.setPen(QColor('#aaa'))
    p.drawRect(0, 0, pm.width() - 1, pm.height() - 1)
    p.setFont(QFont('Segoe UI', 11))
    p.drawText(pm.rect(), Qt.AlignCenter, testo)
    p.end()
    return pm


class PaginaScelta(QWidget):
    apri_cartella = Signal()
    elabora = Signal(list)          # chiavi selezionate
    vai_revisione = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.progetto = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)

        alto = QHBoxLayout()
        self.b_cartella = QPushButton('Apri cartella…')
        self.b_cartella.setObjectName('grande')
        self.b_cartella.clicked.connect(self.apri_cartella)
        self.l_cartella = QLabel('Nessuna cartella aperta')
        self.l_cartella.setObjectName('titolo')
        alto.addWidget(self.b_cartella)
        alto.addWidget(self.l_cartella, 1)
        lay.addLayout(alto)

        self.banner = QLabel()
        self.banner.setObjectName('banner')
        self.banner.setWordWrap(True)
        self.banner.hide()
        lay.addWidget(self.banner)

        barra = QHBoxLayout()
        self.b_tutto = QPushButton('Seleziona tutto')
        self.b_niente = QPushButton('Deseleziona tutto')
        self.b_nuove = QPushButton('Seleziona solo le nuove')
        self.b_tutto.clicked.connect(lambda: self.seleziona(lambda pl: True))
        self.b_niente.clicked.connect(lambda: self.seleziona(lambda pl: False))
        self.b_nuove.clicked.connect(lambda: self.seleziona(lambda pl: not pl.elaborata))
        self.l_conta = QLabel()
        for b in (self.b_tutto, self.b_niente, self.b_nuove):
            barra.addWidget(b)
        barra.addWidget(self.l_conta, 1)
        self.b_revisione = QPushButton('Vai alla revisione →')
        self.b_revisione.clicked.connect(self.vai_revisione)
        self.b_elabora = QPushButton('Elabora le selezionate')
        self.b_elabora.setObjectName('primario')
        self.b_elabora.clicked.connect(self._elabora)
        barra.addWidget(self.b_revisione)
        barra.addWidget(self.b_elabora)
        lay.addLayout(barra)

        self.lista = QListWidget()
        self.lista.setViewMode(QListView.IconMode)
        self.lista.setIconSize(QSize(LATO, int(LATO * 1.41)))
        self.lista.setGridSize(QSize(LATO + 60, int(LATO * 1.41) + 62))
        self.lista.setResizeMode(QListView.Adjust)
        self.lista.setMovement(QListView.Static)
        self.lista.setWordWrap(True)
        self.lista.setSpacing(6)
        self.lista.setSelectionMode(QAbstractItemView.NoSelection)
        self.lista.itemChanged.connect(lambda *_: self._conta())
        self.lista.itemClicked.connect(self._clic)
        self.lista.itemDoubleClicked.connect(lambda it: self.vai_revisione.emit())
        lay.addWidget(self.lista, 1)

        self.vuoto = QLabel('Apri una cartella che contiene le planimetrie in PDF.\n'
                            'I PDF originali non vengono mai modificati.')
        self.vuoto.setAlignment(Qt.AlignCenter)
        self.vuoto.setObjectName('suggerimento')
        lay.addWidget(self.vuoto, 1)
        self.items = {}
        self._mostra_vuoto(True)

    def _mostra_vuoto(self, v):
        self.vuoto.setVisible(v)
        self.lista.setVisible(not v)
        for b in (self.b_tutto, self.b_niente, self.b_nuove, self.b_elabora, self.b_revisione):
            b.setEnabled(not v)

    def _clic(self, it):
        # un clic sulla miniatura (non solo sulla casella) cambia la spunta
        it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked)

    def imposta_progetto(self, progetto, miniature=None):
        self.progetto = progetto
        self.l_cartella.setText(str(progetto.cartella))
        self.lista.blockSignals(True)
        self.lista.clear()
        self.items = {}
        miniature = miniature or {}
        for pl in progetto.planimetrie:
            it = QListWidgetItem()
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if not pl.elaborata else Qt.Unchecked)
            it.setData(Qt.UserRole, pl.chiave)
            pm = miniature.get(pl.chiave)
            it.setIcon(QIcon(pm if pm is not None else segnaposto()))
            self.lista.addItem(it)
            self.items[pl.chiave] = it
            self.aggiorna_voce(pl)
        self.lista.blockSignals(False)
        self._mostra_vuoto(not progetto.planimetrie)
        if not progetto.planimetrie:
            self.vuoto.setText('In questa cartella non ci sono PDF.\nScegli un\'altra cartella.')
        self._conta()
        self.aggiorna_banner()

    def aggiorna_voce(self, pl):
        it = self.items.get(pl.chiave)
        if it is None:
            return
        stato = pl.stato or 'Da elaborare'
        n = len(pl.zone)
        extra = f' · {n} zone' if n else ''
        it.setText(f'{pl.nome}\n{stato}{extra}')
        it.setToolTip(pl.descrizione_stato())
        it.setForeground(QBrush(QColor(COLORI_STATO.get(stato, '#333'))))

    def imposta_miniatura(self, chiave, pixmap):
        it = self.items.get(chiave)
        if it is not None:
            it.setIcon(QIcon(pixmap))

    def aggiorna_banner(self):
        p = self.progetto
        if p is None or not p.planimetrie:
            self.banner.hide()
            return
        c = p.conteggio()
        fatte = sum(v for k, v in c.items() if k != 'Da elaborare')
        if fatte:
            parti = [f'{c[k]} {k.lower()}' for k in ('Pronta', 'Da controllare', 'Confermata', 'Errore') if c.get(k)]
            self.banner.setText(f'Lavoro salvato: {fatte} di {len(p.planimetrie)} planimetrie elaborate '
                                f'({", ".join(parti)}). Puoi riprendere dalla revisione.')
            self.banner.show()
        else:
            self.banner.hide()
        self.b_revisione.setEnabled(fatte > 0)

    def selezionate(self):
        return [it.data(Qt.UserRole) for it in self.items.values() if it.checkState() == Qt.Checked]

    def seleziona(self, criterio):
        self.lista.blockSignals(True)
        for pl in self.progetto.planimetrie if self.progetto else []:
            it = self.items.get(pl.chiave)
            if it is not None:
                it.setCheckState(Qt.Checked if criterio(pl) else Qt.Unchecked)
        self.lista.blockSignals(False)
        self._conta()

    def _conta(self):
        n = len(self.selezionate())
        tot = len(self.items)
        self.l_conta.setText(f'  {n} di {tot} selezionate')
        self.b_elabora.setText(f'Elabora le selezionate ({n})')
        self.b_elabora.setEnabled(n > 0)

    def _elabora(self):
        sel = self.selezionate()
        if sel:
            self.elabora.emit(sel)
