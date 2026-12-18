"""Finestra per modificare l'elenco dei colori (nome e colore)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QTableWidget, QTableWidgetItem,
                               QPushButton, QColorDialog, QMessageBox, QHeaderView, QLabel,
                               QAbstractItemView)

from motore.formati import plurale
from .stile import icona_colore


class FinestraColori(QDialog):
    def __init__(self, impostazioni, zone_per_colore, parent=None, altrove=None):
        """zone_per_colore: {id colore: numero di zone che lo usano nel progetto};
        altrove: {id colore: [(cartella, numero di zone)]} nel lavoro delle altre cartelle."""
        super().__init__(parent)
        self.setWindowTitle('Elenco colori')
        self.resize(560, 560)
        self.imp = impostazioni
        self.usati = zone_per_colore
        self.altrove = altrove or {}
        self.colori = [type(c)(c.id, c.nome, c.hex) for c in impostazioni.colori]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(12)
        tit = QLabel('Elenco colori')
        tit.setObjectName('titolo')
        lay.addWidget(tit)
        l = QLabel('Ogni colore indica una destinazione. Doppio clic sul nome per cambiarlo, '
                   'clic sul riquadro colorato per cambiare il colore.')
        l.setWordWrap(True)
        l.setObjectName('sottotitolo')
        lay.addWidget(l)
        self.t = QTableWidget(0, 2)
        self.t.verticalHeader().setVisible(False)
        self.t.verticalHeader().setDefaultSectionSize(38)
        self.t.setShowGrid(False)
        self.t.setHorizontalHeaderLabels(['Colore', 'Nome'])
        self.t.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.t.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t.setSelectionMode(QAbstractItemView.SingleSelection)
        self.t.cellClicked.connect(self._cella)
        self.t.itemChanged.connect(self._nome)
        lay.addWidget(self.t, 1)
        bl = QHBoxLayout()
        for testo, f in (('Aggiungi', self.aggiungi), ('Togli', self.togli), ('Su', lambda: self.sposta(-1)),
                         ('Giù', lambda: self.sposta(+1))):
            b = QPushButton(testo)
            b.clicked.connect(f)
            bl.addWidget(b)
        lay.addLayout(bl)
        ok = QHBoxLayout()
        ok.addStretch(1)
        b_ann = QPushButton('Annulla')
        b_ann.clicked.connect(self.reject)
        b_ok = QPushButton('Salva')
        b_ok.setObjectName('primario')
        b_ok.clicked.connect(self.accept)
        ok.addWidget(b_ann)
        ok.addWidget(b_ok)
        lay.addLayout(ok)
        self._riempi()

    def _riempi(self, sel=None):
        self.t.blockSignals(True)
        self.t.setRowCount(len(self.colori))
        for r, c in enumerate(self.colori):
            a = QTableWidgetItem(icona_colore(c.hex, 22), c.hex.upper())
            a.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            n = QTableWidgetItem(c.nome)
            self.t.setItem(r, 0, a)
            self.t.setItem(r, 1, n)
        self.t.blockSignals(False)
        if sel is not None:
            self.t.selectRow(sel)

    def _cella(self, r, col):
        if col != 0:
            return
        c = self.colori[r]
        q = QColorDialog.getColor(QColor(c.hex), self, f'Colore per "{c.nome}"')
        if q.isValid():
            c.hex = q.name().upper()
            self._riempi(r)

    def _nome(self, it):
        if it.column() == 1:
            nome = it.text().strip()
            if nome:
                self.colori[it.row()].nome = nome

    def aggiungi(self):
        tmp = type(self.imp)(self.imp.percorso)
        tmp.colori = self.colori
        c = tmp.nuovo_colore(f'Colore {len(self.colori) + 1}', '#808080')
        self._riempi(len(self.colori) - 1)
        self.t.editItem(self.t.item(len(self.colori) - 1, 1))
        return c

    def togli(self):
        r = self.t.currentRow()
        if r < 0:
            return
        c = self.colori[r]
        n = self.usati.get(c.id, 0)
        if n:
            QMessageBox.information(self, 'Colore in uso',
                                    f'«{c.nome}» è usato da {plurale(n, "zona", "zone")} di questa cartella: '
                                    'cambia prima il colore di quelle zone.')
            return
        altre = self.altrove.get(c.id)
        if altre:
            elenco = '\n'.join(f'•  {nome} ({plurale(k, "zona", "zone")})' for nome, k in altre[:8])
            if len(altre) > 8:
                elenco += f'\n•  … e altre {len(altre) - 8} cartelle'
            QMessageBox.information(self, 'Colore in uso',
                                    f'«{c.nome}» è usato nel lavoro di altre cartelle:\n{elenco}\n\n'
                                    'Se lo togliessi, lì quelle zone resterebbero senza colore. '
                                    'Puoi invece cambiargli il nome o il colore.')
            return
        del self.colori[r]
        self._riempi(min(r, len(self.colori) - 1))

    def sposta(self, d):
        r = self.t.currentRow()
        if r < 0 or not 0 <= r + d < len(self.colori):
            return
        self.colori[r], self.colori[r + d] = self.colori[r + d], self.colori[r]
        self._riempi(r + d)

    def accept(self):
        if not self.colori:
            QMessageBox.information(self, 'Colori', 'Serve almeno un colore.')
            return
        vecchi = self.imp.colori
        self.imp.colori = self.colori
        try:
            self.imp.salva()
        except OSError:
            self.imp.colori = vecchi
            QMessageBox.warning(self, 'Colori', 'Impossibile salvare l\'elenco dei colori.')
            return
        super().accept()
