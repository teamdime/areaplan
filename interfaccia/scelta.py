"""Pagina 1: scelta della cartella e delle planimetrie da elaborare."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QPixmap, QColor, QPainter, QFont
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QListWidget,
                               QListWidgetItem, QListView, QAbstractItemView, QFrame)

from motore.formati import plurale
from . import stile as S
from .elementi import DelegatoScheda, R_NOME, R_STATO, R_DETTAGLIO, R_MINIATURA, R_ETICHETTA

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
        self.setObjectName('pagina')
        self.progetto = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        corpo = QVBoxLayout()
        corpo.setContentsMargins(24, 20, 24, 12)
        corpo.setSpacing(16)
        lay.addLayout(corpo, 1)

        # ---- cartella
        testa = QFrame()
        testa.setObjectName('scheda')
        tl = QHBoxLayout(testa)
        tl.setContentsMargins(20, 16, 20, 16)
        tl.setSpacing(16)
        ic = QLabel()
        ic.setFixedSize(48, 48)
        ic.setAlignment(Qt.AlignCenter)
        ic.setStyleSheet(f'background: {S.BLU_CHIARO}; border-radius: 12px;')
        ic.setPixmap(S.pixmap_svg(S.svg('cartella', S.BLU), 24))
        tl.addWidget(ic)
        tt = QVBoxLayout()
        tt.setSpacing(2)
        self.l_cartella = QLabel('Nessuna cartella aperta')
        self.l_cartella.setObjectName('titolo_grande')
        self.l_percorso = QLabel('Scegli la cartella che contiene le planimetrie in PDF.')
        self.l_percorso.setObjectName('sottotitolo')
        self.l_percorso.setTextInteractionFlags(Qt.TextSelectableByMouse)
        tt.addWidget(self.l_cartella)
        tt.addWidget(self.l_percorso)
        tl.addLayout(tt, 1)
        self.b_cartella = QPushButton('  Apri cartella…')
        self.b_cartella.setIcon(S.icona('cartella'))
        self.b_cartella.clicked.connect(self.apri_cartella)
        tl.addWidget(self.b_cartella)
        corpo.addWidget(testa)

        self.banner = QLabel()
        self.banner.setObjectName('banner')
        self.banner.setWordWrap(True)
        self.banner.hide()
        corpo.addWidget(self.banner)

        # ---- comandi di selezione
        barra = QHBoxLayout()
        barra.setSpacing(10)
        self.b_tutto = QPushButton('Seleziona tutto')
        self.b_niente = QPushButton('Deseleziona tutto')
        self.b_nuove = QPushButton('Solo le nuove')
        self.b_nuove.setToolTip('Seleziona solo le planimetrie non ancora elaborate')
        self.b_tutto.clicked.connect(lambda: self.seleziona(lambda pl: True))
        self.b_niente.clicked.connect(lambda: self.seleziona(lambda pl: False))
        self.b_nuove.clicked.connect(lambda: self.seleziona(lambda pl: not pl.elaborata))
        for b in (self.b_tutto, self.b_niente, self.b_nuove):
            barra.addWidget(b)
        barra.addStretch(1)
        self.l_suggerimento = QLabel('Clic su una scheda per sceglierla · doppio clic per aprirla')
        self.l_suggerimento.setObjectName('nota')
        barra.addWidget(self.l_suggerimento)
        corpo.addLayout(barra)

        self.lista = QListWidget()
        self.lista.setObjectName('piatto')
        self.lista.setViewMode(QListView.IconMode)
        self.lista.setItemDelegate(DelegatoScheda(self.lista))
        self.lista.setGridSize(QSize(DelegatoScheda.LARGO + 8, DelegatoScheda.ALTO_IMG + DelegatoScheda.ALTO_TESTO + 8))
        self.lista.setResizeMode(QListView.Adjust)
        self.lista.setMovement(QListView.Static)
        self.lista.setUniformItemSizes(True)
        self.lista.setMouseTracking(True)
        self.lista.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.lista.setSelectionMode(QAbstractItemView.NoSelection)
        self.lista.itemChanged.connect(lambda *_: self._conta())
        self.lista.itemClicked.connect(self._clic)
        self.lista.itemDoubleClicked.connect(self._doppio)
        corpo.addWidget(self.lista, 1)

        self.vuoto = QLabel('Apri una cartella che contiene le planimetrie in PDF.\n'
                            'I PDF originali non vengono mai modificati.')
        self.vuoto.setAlignment(Qt.AlignCenter)
        self.vuoto.setObjectName('suggerimento')
        corpo.addWidget(self.vuoto, 1)

        # ---- piede
        piede = QFrame()
        piede.setObjectName('barra')
        piede.setStyleSheet(f'QFrame#barra {{ border-bottom: none; border-top: 1px solid {S.BORDO}; }}')
        pl_ = QHBoxLayout(piede)
        pl_.setContentsMargins(24, 12, 24, 12)
        pl_.setSpacing(12)
        self.l_conta = QLabel()
        pl_.addWidget(self.l_conta, 1)
        self.b_revisione = QPushButton('Vai alla revisione')
        self.b_revisione.clicked.connect(self.vai_revisione)
        self.b_elabora = QPushButton('Elabora le selezionate')
        self.b_elabora.setObjectName('primario')
        self.b_elabora.setIcon(S.icona('freccia', '#FFFFFF', colore_spento='#FFFFFF'))
        self.b_elabora.setLayoutDirection(Qt.RightToLeft)
        self.b_elabora.setMinimumHeight(48)
        self.b_elabora.clicked.connect(self._elabora)
        pl_.addWidget(self.b_revisione)
        pl_.addWidget(self.b_elabora)
        lay.addWidget(piede)
        self.items = {}
        self._mostra_vuoto(True)

    def _mostra_vuoto(self, v):
        self.vuoto.setVisible(v)
        self.lista.setVisible(not v)
        self.l_suggerimento.setVisible(not v)
        for b in (self.b_tutto, self.b_niente, self.b_nuove, self.b_elabora, self.b_revisione):
            b.setEnabled(not v)

    def _clic(self, it):
        # un clic sulla scheda (non solo sulla casella) cambia la spunta
        it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked)

    def _doppio(self, it):
        pl = self.progetto.trova(it.data(Qt.UserRole)) if self.progetto else None
        self._clic(it)          # il doppio clic non deve cambiare la scelta
        if pl is not None and pl.elaborata:
            self.progetto.ultima = pl.chiave
            self.vai_revisione.emit()

    def imposta_progetto(self, progetto, miniature=None):
        self.progetto = progetto
        cart = Path(progetto.cartella)
        self.l_cartella.setText(cart.name or str(cart))
        n_file = len({pl.file for pl in progetto.planimetrie})
        self.l_percorso.setText(f'{cart} · {plurale(n_file, "PDF", "PDF")}, '
                                f'{plurale(len(progetto.planimetrie), "pagina", "pagine")}')
        self.b_cartella.setText('  Cambia cartella…')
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
            if pm is not None:
                it.setData(R_MINIATURA, pm)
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
        nome = pl.file
        self.lista.blockSignals(True)
        it.setData(R_NOME, nome)
        it.setData(R_STATO, stato)
        it.setData(R_DETTAGLIO, ('Nuova' if stato == 'Da elaborare' else stato)
                   + (f' · {plurale(n, "zona", "zone")}' if n else ''))
        it.setData(R_ETICHETTA, f'pag. {pl.pagina + 1} di {pl.pagine_totali}' if pl.pagine_totali > 1 else '')
        it.setToolTip(pl.descrizione_stato())
        self.lista.blockSignals(False)

    def cartella_mancante(self, percorso):
        """La cartella usata l'ultima volta non c'è (chiavetta tolta, cartella spostata)."""
        self.l_percorso.setText(f'La cartella usata l\'ultima volta non si trova: {percorso}')
        self.vuoto.setText('La cartella usata l\'ultima volta non si trova.\n'
                           'Se era su una chiavetta, inseriscila e premi «Apri cartella…».\n'
                           'Il lavoro fatto non è perso: si ritrova anche se la cartella è stata spostata.')
        self._mostra_vuoto(True)

    def imposta_miniatura(self, chiave, pixmap):
        it = self.items.get(chiave)
        if it is not None:
            self.lista.blockSignals(True)
            it.setData(R_MINIATURA, pixmap)
            self.lista.blockSignals(False)

    def aggiorna_banner(self):
        p = self.progetto
        if p is None or not p.planimetrie:
            self.banner.hide()
            return
        c = p.conteggio()
        fatte = sum(v for k, v in c.items() if k != 'Da elaborare')
        if fatte:
            parti = [f'{c[k]} {k.lower()}' for k in ('Pronta', 'Da controllare', 'Confermata', 'Errore') if c.get(k)]
            self.banner.setText(f'<b>Lavoro salvato:</b> {fatte} di {len(p.planimetrie)} planimetrie elaborate '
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
        self.lista.viewport().update()
        self._conta()

    def _conta(self):
        n = len(self.selezionate())
        tot = len(self.items)
        self.l_conta.setText(f'<b>{plurale(n, "planimetria scelta", "planimetrie scelte")}</b> '
                             f'<span style="color:{S.TESTO_2}">su {tot} · i PDF originali non vengono mai modificati</span>')
        self.b_elabora.setText(f'Elabora le selezionate ({n})  ')
        self.b_elabora.setEnabled(n > 0)

    def _elabora(self):
        sel = self.selezionate()
        if sel:
            self.elabora.emit(sel)
