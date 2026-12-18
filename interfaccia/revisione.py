"""Pagina 2: revisione delle planimetrie (stato, scala, zone)."""
from __future__ import annotations

import math

from PySide6.QtCore import Qt, Signal, QPointF, QTimer, QRectF
from PySide6.QtGui import QColor, QKeySequence, QShortcut, QBrush
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QLabel, QListWidget,
                               QListWidgetItem, QSplitter, QFrame, QDoubleSpinBox, QInputDialog,
                               QMessageBox, QGroupBox, QGridLayout, QButtonGroup, QSizePolicy,
                               QToolButton, QComboBox, QScrollArea)

from motore import geometria as G, pdf as P
from motore.progetto import Zona, PRONTA, DA_CONTROLLARE, CONFERMATA, ERRORE
from .canvas import Vista, pil_a_pixmap
from .stile import COLORI_STATO, icona_stato, icona_colore
from .testi import formato_m2
from motore.formati import plurale

MODO_ASSEGNA, MODO_TRACCIA, MODO_DIVIDI, MODO_SCALA = 'assegna', 'traccia', 'dividi', 'scala'

AIUTI = {
    MODO_ASSEGNA: 'Clic su una stanza tratteggiata: diventa una zona del colore scelto. '
                  'Clic su una zona per selezionarla (Ctrl+clic per sceglierne più d\'una), '
                  'poi trascina i punti blu; doppio clic su un lato aggiunge un punto, tasto destro su un punto lo toglie. '
                  'Rotellina = zoom, tasto centrale = spostare.',
    MODO_TRACCIA: 'Traccia a mano: clic sui vertici; per chiudere doppio clic, Invio o clic sul primo punto. '
                  'Backspace toglie l\'ultimo punto, Esc annulla.',
    MODO_DIVIDI: 'Dividi: traccia una linea che attraversa la zona selezionata '
                 '(clic sui punti, doppio clic o Invio per finire). Esc annulla.',
    MODO_SCALA: 'Imposta la scala: clic sul primo e poi sul secondo estremo di una misura nota '
                '(di solito le tacche della quota "10 metri").',
}


class PaginaRevisione(QWidget):
    modificato = Signal()                # chiedere il salvataggio automatico
    torna_scelta = Signal()
    esporta = Signal()
    gestisci_colori = Signal()

    def __init__(self, impostazioni, carica_immagine, parent=None):
        super().__init__(parent)
        self.imp = impostazioni
        self.carica_immagine = carica_immagine      # funzione(planimetria) -> QPixmap | None
        self.progetto = None
        self.pl = None
        self.modo = MODO_ASSEGNA
        self.colore = self.imp.colori[0].id if self.imp.colori else ''
        self.selezione = []                         # id delle zone selezionate
        self.traccia = []                           # punti in corso (traccia/dividi/scala)
        self._cache_pix = {}
        self._costruisci()
        self._scorciatoie()

    # =============================================================== layout
    def _costruisci(self):
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        split = QSplitter(Qt.Horizontal)
        lay.addWidget(split)

        # ---- elenco planimetrie
        sx = QWidget()
        sxl = QVBoxLayout(sx)
        sxl.setContentsMargins(0, 0, 0, 0)
        b_cart = QPushButton('← Cartella e selezione')
        b_cart.clicked.connect(self.torna_scelta)
        sxl.addWidget(b_cart)
        self.elenco = QListWidget()
        self.elenco.currentRowChanged.connect(self._riga_cambiata)
        sxl.addWidget(self.elenco, 1)
        self.l_riepilogo = QLabel()
        sxl.addWidget(self.l_riepilogo)
        b_esp = QPushButton('Esporta…')
        b_esp.setObjectName('primario')
        b_esp.clicked.connect(self.esporta)
        sxl.addWidget(b_esp)
        split.addWidget(sx)

        # ---- centro: barra + vista
        cen = QWidget()
        cl = QVBoxLayout(cen)
        cl.setContentsMargins(0, 0, 0, 0)
        barra = QHBoxLayout()
        self.b_prec = QPushButton('◀  Precedente')
        self.b_succ = QPushButton('Successiva  ▶')
        self.b_prec.setToolTip('Freccia sinistra')
        self.b_succ.setToolTip('Freccia destra')
        self.b_prec.clicked.connect(lambda: self.vai(-1))
        self.b_succ.clicked.connect(lambda: self.vai(+1))
        self.l_nome = QLabel()
        self.l_nome.setObjectName('titolo')
        self.l_nome.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.b_zoom_dis = QPushButton('Inquadra l\'edificio')
        self.b_zoom_dis.clicked.connect(self.inquadra)
        self.b_zoom_pag = QPushButton('Pagina intera')
        self.b_zoom_pag.clicked.connect(lambda: self.vista.adatta())
        barra.addWidget(self.b_prec)
        barra.addWidget(self.l_nome, 1)
        barra.addWidget(self.b_zoom_dis)
        barra.addWidget(self.b_zoom_pag)
        barra.addWidget(self.b_succ)
        cl.addLayout(barra)
        riga_stato = QHBoxLayout()
        self.l_stato = QLabel()
        self.l_stato.setObjectName('stato')
        self.l_stato.setWordWrap(True)
        self.b_conferma = QPushButton('✓  Conferma planimetria')
        self.b_conferma.setObjectName('conferma')
        self.b_conferma.setCheckable(True)
        self.b_conferma.clicked.connect(self._conferma)
        riga_stato.addWidget(self.l_stato, 1)
        riga_stato.addWidget(self.b_conferma)
        cl.addLayout(riga_stato)
        self.vista = Vista()
        cl.addWidget(self.vista, 1)
        self.l_aiuto = QLabel()
        self.l_aiuto.setObjectName('aiuto')
        self.l_aiuto.setWordWrap(True)
        cl.addWidget(self.l_aiuto)
        split.addWidget(cen)

        # ---- destra: strumenti, colori, totali
        dx = QWidget()
        dl = QVBoxLayout(dx)
        dl.setContentsMargins(0, 0, 0, 0)

        g_scala = QGroupBox('Scala')
        gl = QGridLayout(g_scala)
        self.l_scala = QLabel()
        self.l_scala.setWordWrap(True)
        gl.addWidget(self.l_scala, 0, 0, 1, 2)
        gl.addWidget(QLabel('Distanza fra i due punti:'), 1, 0)
        self.s_metri = QDoubleSpinBox()
        self.s_metri.setRange(0.1, 1000)
        self.s_metri.setDecimals(2)
        self.s_metri.setSuffix(' m')
        self.s_metri.setValue(10)
        self.s_metri.editingFinished.connect(self._metri_cambiati)
        gl.addWidget(self.s_metri, 1, 1)
        self.b_scala = QPushButton('Imposta la scala con due clic')
        self.b_scala.setCheckable(True)
        self.b_scala.clicked.connect(lambda c: self.imposta_modo(MODO_SCALA if c else MODO_ASSEGNA))
        gl.addWidget(self.b_scala, 2, 0, 1, 2)
        dl.addWidget(g_scala)

        self.pannello_zone = QWidget()
        self.pannello_zone_layout = QVBoxLayout(self.pannello_zone)
        self.pannello_zone_layout.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(self.pannello_zone, 1)
        # su uno schermo basso il pannello di destra scorre invece di schiacciarsi
        scorri = QScrollArea()
        scorri.setWidget(dx)
        scorri.setWidgetResizable(True)
        scorri.setFrameShape(QFrame.NoFrame)
        scorri.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scorri.setMinimumWidth(360)
        split.addWidget(scorri)
        split.setSizes([240, 880, 360])
        split.setStretchFactor(1, 1)

        self.vista.clic_scena.connect(self._clic)
        self.vista.doppio_clic_scena.connect(self._doppio_clic)
        self.vista.clic_destro_scena.connect(self._clic_destro)
        self.vista.movimento.connect(self._movimento)
        self.vista.scala_spostata.connect(self._scala_spostata)
        self.vista.scala_rilasciata.connect(self._scala_rilasciata)
        self.vista.vertice_spostato.connect(self._vertice_spostato)
        self.vista.vertice_rilasciato.connect(self._vertice_rilasciato)
        self.vista.tasto.connect(self._tasto)
        self._costruisci_zone()
        self.imposta_modo(MODO_ASSEGNA)

    def _costruisci_zone(self):
        lay = self.pannello_zone_layout
        g_col = QGroupBox('Colori e superfici di questa planimetria')
        cl = QVBoxLayout(g_col)
        self.l_colori_aiuto = QLabel('Scegli un colore, poi clicca le stanze.')
        self.l_colori_aiuto.setWordWrap(True)
        cl.addWidget(self.l_colori_aiuto)
        self.lista_colori = QListWidget()
        self.lista_colori.setMinimumHeight(170)
        self.lista_colori.itemClicked.connect(self._colore_cliccato)
        cl.addWidget(self.lista_colori, 1)
        self.l_totale = QLabel()
        self.l_totale.setObjectName('totale')
        cl.addWidget(self.l_totale)
        b_col = QPushButton('Modifica elenco colori…')
        b_col.clicked.connect(self.gestisci_colori)
        cl.addWidget(b_col)
        lay.addWidget(g_col, 1)

        g_str = QGroupBox('Zone')
        gl = QGridLayout(g_str)
        self.b_assegna = QPushButton('Clic sulle stanze')
        self.b_traccia = QPushButton('Traccia a mano')
        self.b_dividi = QPushButton('Dividi zona')
        for b, m in ((self.b_assegna, MODO_ASSEGNA), (self.b_traccia, MODO_TRACCIA), (self.b_dividi, MODO_DIVIDI)):
            b.setCheckable(True)
            b.clicked.connect(lambda c, m=m: self.imposta_modo(m))
        self.b_unisci = QPushButton('Unisci zone')
        self.b_unisci.setToolTip('Unisce le zone selezionate (o, se nessuna è selezionata, tutte le zone vicine '
                                 'del colore scelto) comprendendo i muri interni')
        self.b_unisci.clicked.connect(self.unisci)
        self.b_cancella = QPushButton('Cancella zona')
        self.b_cancella.setToolTip('Tasto Canc')
        self.b_cancella.clicked.connect(self.cancella)
        self.b_annulla = QPushButton('↶ Annulla')
        self.b_annulla.setToolTip('Ctrl+Z')
        self.b_annulla.clicked.connect(self.annulla)
        self.b_ripeti = QPushButton('↷ Ripeti')
        self.b_ripeti.setToolTip('Ctrl+Y')
        self.b_ripeti.clicked.connect(self.ripeti)
        gl.addWidget(self.b_assegna, 0, 0)
        gl.addWidget(self.b_traccia, 0, 1)
        gl.addWidget(self.b_dividi, 1, 0)
        gl.addWidget(self.b_unisci, 1, 1)
        gl.addWidget(self.b_cancella, 2, 0, 1, 2)
        gl.addWidget(self.b_annulla, 3, 0)
        gl.addWidget(self.b_ripeti, 3, 1)
        self.l_selezione = QLabel()
        self.l_selezione.setWordWrap(True)
        gl.addWidget(self.l_selezione, 4, 0, 1, 2)
        lay.addWidget(g_str)
        self.aggiorna_colori()

    # =============================================================== colori
    def aggiorna_colori(self):
        """Ricostruisce l'elenco dei colori (dopo una modifica dell'elenco)."""
        if self.imp.colore(self.colore) is None and self.imp.colori:
            self.colore = self.imp.colori[0].id
        self.lista_colori.blockSignals(True)
        self.lista_colori.clear()
        for c in self.imp.colori:
            it = QListWidgetItem(icona_colore(c.hex, 22), c.nome)
            it.setData(Qt.UserRole, c.id)
            self.lista_colori.addItem(it)
        self.lista_colori.blockSignals(False)
        self._segna_colore_attivo()
        self._aggiorna_totali()
        if self.pl is not None:
            self.ridisegna()

    def _segna_colore_attivo(self):
        self.lista_colori.blockSignals(True)
        for i in range(self.lista_colori.count()):
            it = self.lista_colori.item(i)
            if it.data(Qt.UserRole) == self.colore:
                self.lista_colori.setCurrentItem(it)
        self.lista_colori.blockSignals(False)

    def _colore_cliccato(self, it):
        cid = it.data(Qt.UserRole)
        self.colore = cid
        if self.selezione and self.pl:
            self.pl.memorizza()
            n = 0
            for z in self.pl.zone:
                if z.id in self.selezione:
                    z.colore = cid
                    n += 1
            self._dopo_modifica()
            c = self.imp.colore(cid)
            self.l_selezione.setText(f'Colore "{c.nome}" dato a {plurale(n, "zona", "zone")}. Se era un errore: Annulla.')
        else:
            self._aggiorna_totali()
        self._segna_colore_attivo()

    def _scorciatoie(self):
        for seq, f in ((Qt.Key_Left, lambda: self.vai(-1)), (Qt.Key_Right, lambda: self.vai(+1)),
                       (Qt.Key_PageUp, lambda: self.vai(-1)), (Qt.Key_PageDown, lambda: self.vai(+1)),
                       (QKeySequence.Undo, self.annulla), (QKeySequence.Redo, self.ripeti),
                       ('Ctrl+Y', self.ripeti)):
            s = QShortcut(QKeySequence(seq), self)
            s.setContext(Qt.WidgetWithChildrenShortcut)
            s.activated.connect(f)

    # =============================================================== dati
    def imposta_progetto(self, progetto):
        self.progetto = progetto
        self._cache_pix.clear()
        self.aggiorna_elenco()
        chiave = progetto.ultima
        righe = self._righe()
        idx = 0
        for i, pl in enumerate(righe):
            if pl.chiave == chiave:
                idx = i
        if righe:
            self.elenco.setCurrentRow(idx)
            self.mostra(righe[idx])

    def _righe(self):
        return [pl for pl in self.progetto.planimetrie if pl.elaborata] if self.progetto else []

    def aggiorna_elenco(self):
        cur = self.pl.chiave if self.pl else None
        self.elenco.blockSignals(True)
        self.elenco.clear()
        for pl in self._righe():
            it = QListWidgetItem(icona_stato(pl.stato), pl.nome)
            it.setToolTip(pl.descrizione_stato())
            it.setData(Qt.UserRole, pl.chiave)
            self.elenco.addItem(it)
            if pl.chiave == cur:
                self.elenco.setCurrentItem(it)
        self.elenco.blockSignals(False)
        self._aggiorna_riepilogo()

    def _aggiorna_voce_elenco(self):
        if self.pl is None:
            return
        for i in range(self.elenco.count()):
            it = self.elenco.item(i)
            if it.data(Qt.UserRole) == self.pl.chiave:
                it.setIcon(icona_stato(self.pl.stato))
                it.setToolTip(self.pl.descrizione_stato())
        self._aggiorna_riepilogo()

    def _aggiorna_riepilogo(self):
        if not self.progetto:
            return
        c = self.progetto.conteggio()
        righe = []
        for k in ('Confermata', 'Pronta', 'Da controllare', 'Errore', 'Da elaborare'):
            if c.get(k):
                righe.append(f'<span style="color:{COLORI_STATO[k]}">●</span> {k}: {c[k]}')
        self.l_riepilogo.setText('<br>'.join(righe))

    def _riga_cambiata(self, r):
        righe = self._righe()
        if 0 <= r < len(righe):
            self.mostra(righe[r])

    def vai(self, passo):
        n = self.elenco.count()
        if not n:
            return
        r = max(0, min(n - 1, self.elenco.currentRow() + passo))
        if r != self.elenco.currentRow():
            self.elenco.setCurrentRow(r)

    def pixmap(self, pl):
        k = pl.chiave
        if k not in self._cache_pix:
            if len(self._cache_pix) > 4:
                self._cache_pix.pop(next(iter(self._cache_pix)))
            self._cache_pix[k] = self.carica_immagine(pl)
        return self._cache_pix[k]

    def mostra(self, pl):
        self.annulla_traccia()
        self.pl = pl
        self.selezione = []
        self.progetto.ultima = pl.chiave
        self.l_nome.setText(pl.nome)
        pm = self.pixmap(pl)
        if pm is None:
            self.vista.vuota('Impossibile mostrare questa pagina')
        else:
            self.vista.imposta_immagine(pm, pl.larghezza or pm.width() * 72 / P.DPI,
                                        pl.altezza or pm.height() * 72 / P.DPI)
        self.ridisegna(tutto=True)
        QTimer.singleShot(0, self.inquadra)
        self.modificato.emit()

    def inquadra(self):
        """Zoom sull'edificio (vani e zone), altrimenti pagina intera."""
        pl = self.pl
        pts = [q for z in pl.zone for q in z.punti] if pl else []
        if pl:
            pts += [q for p in pl.proposte if p.tipo in ('vano', 'scala') for q in p.punti]
        if len(pts) < 3:
            self.vista.adatta()
            return
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        r = QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
        m = max(r.width(), r.height()) * 0.06 + 10
        self.vista.zoom_a(r.adjusted(-m, -m, m, m))

    # =============================================================== disegno
    def coperte(self):
        """Indici delle proposte già coperte da una zona."""
        if not self.pl:
            return set()
        out = set()
        geoms = [G.a_geometria(z.punti) for z in self.pl.zone]
        for i, p in enumerate(self.pl.proposte):
            gp = G.a_geometria(p.punti)
            if gp.area and any(gp.intersection(gz).area > 0.5 * gp.area for gz in geoms):
                out.add(i)
        return out

    def colore_hex(self, cid):
        c = self.imp.colore(cid)
        return QColor(c.hex if c else '#888888')

    def ridisegna(self, tutto=False):
        pl = self.pl
        if pl is None:
            return
        if tutto:
            self.vista.disegna_proposte(pl.proposte, self.coperte())
            self.vista.disegna_scala(pl.scala)
        self.vista.disegna_zone(pl.zone, self.colore_hex, pl.pt_per_m, set(self.selezione))
        sel = self.zona_selezionata()
        self.vista.disegna_vertici(sel if len(self.selezione) == 1 else None)
        self._aggiorna_stato()
        self._aggiorna_scala_testo()
        self._aggiorna_totali()

    def _aggiorna_stato(self):
        pl = self.pl
        stato = pl.stato or 'Da elaborare'
        col = COLORI_STATO.get(stato, '#333')
        self.l_stato.setText(pl.descrizione_stato())
        self.l_stato.setStyleSheet(f'color: white; background: {col};')
        self.b_conferma.blockSignals(True)
        self.b_conferma.setChecked(pl.stato == CONFERMATA)
        self.b_conferma.setText('↺  Riapri' if pl.stato == CONFERMATA else '✓  Conferma planimetria')
        self.b_conferma.setToolTip('La planimetria è confermata: clic per riaprirla e modificarla'
                                   if pl.stato == CONFERMATA else 'Segna la planimetria come controllata')
        self.b_conferma.setEnabled(pl.stato != ERRORE)
        self.b_conferma.blockSignals(False)
        r = self.elenco.currentRow()
        self.b_prec.setEnabled(r > 0)
        self.b_succ.setEnabled(r < self.elenco.count() - 1)

    def _aggiorna_scala_testo(self):
        s = self.pl.scala if self.pl else None
        if s is None or not s.valida():
            self.l_scala.setText('<b style="color:#c62828">Scala non impostata.</b> '
                                 'Le superfici non si possono calcolare.')
        else:
            fonte = 'letta dal PDF' if s.fonte == 'pdf' else 'impostata a mano'
            comune = P.scala_comune(s.rapporto)
            avviso = '' if comune else ' <b style="color:#c46a00">(insolita)</b>'
            self.l_scala.setText(f'<b>1:{round(s.rapporto)}</b>{avviso} – {fonte}.<br>'
                                 'Trascina i punti rossi per correggerla.')
            self.s_metri.blockSignals(True)
            self.s_metri.setValue(s.metri)
            self.s_metri.blockSignals(False)

    def _aggiorna_totali(self):
        if not hasattr(self, 'lista_colori'):
            return
        tot = self.pl.totali() if self.pl else {}
        ppm = self.pl.pt_per_m if self.pl else 0
        n = {}
        for z in (self.pl.zone if self.pl else []):
            n[z.colore] = n.get(z.colore, 0) + 1
        for i in range(self.lista_colori.count()):
            it = self.lista_colori.item(i)
            c = self.imp.colore(it.data(Qt.UserRole))
            if c is None:
                continue
            if n.get(c.id):
                txt = f'{c.nome}\n   {formato_m2(tot.get(c.id, 0)) if ppm else "scala mancante"}  ({plurale(n[c.id], "zona", "zone")})'
            else:
                txt = c.nome
            it.setText(txt)
            f = it.font()
            f.setBold(c.id == self.colore)
            it.setFont(f)
        # colori non più in elenco ma usati da zone
        orfani = [k for k in tot if self.imp.colore(k) is None]
        somma = sum(tot.values())
        testo = f'Totale: {formato_m2(somma)}' if ppm else 'Totale: imposta la scala'
        if orfani:
            testo += '<br><span style="color:#c62828">Alcune zone hanno un colore tolto dall\'elenco</span>'
        self.l_totale.setText(testo)
        sel = [z for z in (self.pl.zone if self.pl else []) if z.id in self.selezione]
        if not sel:
            self.l_selezione.setText('Nessuna zona selezionata.')
        else:
            a = sum(z.area_m2(ppm) for z in sel) if ppm else 0
            self.l_selezione.setText(f'{plurale(len(sel), "zona selezionata", "zone selezionate")}: {formato_m2(a)}. '
                                     'Clic su un colore per cambiarlo.')
        self.b_cancella.setEnabled(bool(sel))
        self.b_annulla.setEnabled(bool(self.pl and self.pl.storia))
        self.b_ripeti.setEnabled(bool(self.pl and self.pl.futuro))
        self.b_unisci.setToolTip('Unisce le zone selezionate comprendendo i muri interni' if len(sel) >= 2 else
                                 'Nessuna selezione: unisce tutte le zone vicine del colore scelto, '
                                 'comprendendo i muri interni')

    # =============================================================== stato
    def _conferma(self, checked):
        pl = self.pl
        if pl is None:
            return
        if checked:
            if not pl.pt_per_m:
                QMessageBox.warning(self, 'Scala mancante',
                                    'Prima di confermare imposta la scala (due clic su una misura nota).')
                self.b_conferma.setChecked(False)
                return
            pl.stato, pl.motivi = CONFERMATA, []
        else:
            pl.stato = PRONTA
        self._dopo_modifica(tutto=False)
        self._aggiorna_voce_elenco()
        if checked:
            QTimer.singleShot(250, lambda: self.vai(+1))

    def _ricalcola_stato(self):
        """Dopo una correzione della scala, i motivi relativi alla scala decadono."""
        pl = self.pl
        if pl.stato == DA_CONTROLLARE:
            pl.motivi = [m for m in pl.motivi if 'scala' not in m.lower() and 'quota' not in m.lower()
                         and 'tacche' not in m.lower()]
            if pl.scala and pl.scala.valida() and P.scala_comune(pl.scala.rapporto) is None:
                pl.motivi.append('Scala insolita (1:%d): controlla i due punti' % round(pl.scala.rapporto))
            if not pl.motivi:
                pl.stato = PRONTA
            self._aggiorna_voce_elenco()

    def _dopo_modifica(self, tutto=False):
        self.ridisegna(tutto=tutto)
        self.modificato.emit()

    # =============================================================== modi
    def imposta_modo(self, modo):
        self.annulla_traccia()
        if modo == MODO_TRACCIA and self.selezione:
            self.selezione = []
            if self.pl:
                self.ridisegna()
        self.modo = modo
        self.b_scala.blockSignals(True)
        self.b_scala.setChecked(modo == MODO_SCALA)
        self.b_scala.blockSignals(False)
        self.l_aiuto.setText(AIUTI[modo])
        self.vista.setCursor(Qt.CrossCursor if modo != MODO_ASSEGNA else Qt.ArrowCursor)
        self._modo_cambiato()

    def _modo_cambiato(self):
        if not hasattr(self, 'b_assegna'):
            return
        for b, m in ((self.b_assegna, MODO_ASSEGNA), (self.b_traccia, MODO_TRACCIA), (self.b_dividi, MODO_DIVIDI)):
            b.blockSignals(True)
            b.setChecked(self.modo == m)
            b.blockSignals(False)
        if self.modo == MODO_DIVIDI and self.zona_selezionata() is None:
            self.l_aiuto.setText('Dividi: prima clicca la zona da dividere, poi traccia la linea di taglio.')

    def annulla_traccia(self):
        self.traccia = []
        self.vista.disegna_traccia([])

    # =============================================================== scala
    def _scala_spostata(self, k, pos):
        s = self.pl.scala
        if not getattr(self, '_scala_in_corso', False):
            self.pl.memorizza()
            self._scala_in_corso = True
        if k == 0:
            s.x1, s.y1 = pos.x(), pos.y()
        else:
            s.x2, s.y2 = pos.x(), pos.y()
        s.fonte = 'manuale'
        self._aggiorna_scala_testo()

    def _scala_rilasciata(self):
        self._scala_in_corso = False
        self._ricalcola_stato()
        self._dopo_modifica(tutto=True)

    def _metri_cambiati(self):
        s = self.pl.scala if self.pl else None
        if s is None or abs(s.metri - self.s_metri.value()) < 1e-9:
            return
        self.pl.memorizza()
        s.metri = self.s_metri.value()
        s.fonte = 'manuale'
        self._ricalcola_stato()
        self._dopo_modifica(tutto=True)

    def _fine_scala(self):
        (x1, y1), (x2, y2) = self.traccia[:2]
        self.annulla_traccia()
        if math.dist((x1, y1), (x2, y2)) < 2:
            return
        metri, ok = QInputDialog.getDouble(self, 'Scala', 'Quanti metri ci sono fra i due punti?',
                                           self.pl.scala.metri if self.pl.scala else 10.0, 0.1, 1000, 2)
        if not ok:
            self.imposta_modo(MODO_ASSEGNA)
            return
        self.pl.memorizza()
        self.pl.scala = P.Scala(x1, y1, x2, y2, metri, 'manuale')
        self._ricalcola_stato()
        self.imposta_modo(MODO_ASSEGNA)
        self._dopo_modifica(tutto=True)

    # =============================================================== eventi vista
    def zona_selezionata(self):
        if len(self.selezione) != 1 or not self.pl:
            return None
        for z in self.pl.zone:
            if z.id == self.selezione[0]:
                return z
        return None

    def _clic(self, p: QPointF, mod):
        if self.pl is None:
            return
        x, y = p.x(), p.y()
        if self.modo == MODO_SCALA:
            self.traccia.append((x, y))
            self.vista.disegna_traccia(self.traccia, colore=QColor('#e0002a'))
            if len(self.traccia) == 2:
                self._fine_scala()
            return
        self._clic_zone(x, y, mod)

    def zona_in(self, x, y):
        cand = [z for z in self.pl.zone if G.contiene(z.punti, x, y)]
        return min(cand, key=lambda z: G.area_anello(z.punti)) if cand else None

    def proposta_in(self, x, y):
        cop = self.coperte()
        cand = [p for i, p in enumerate(self.pl.proposte) if i not in cop and G.contiene(p.punti, x, y)]
        return min(cand, key=lambda p: G.area_anello(p.punti)) if cand else None

    def _vicino(self, a, b, px=9):
        return math.dist(a, b) <= self.vista.raggio_scena(px)

    def _clic_zone(self, x, y, mod):
        pl = self.pl
        if self.modo == MODO_TRACCIA:
            if len(self.traccia) >= 3 and self._vicino((x, y), self.traccia[0]):
                self._fine_traccia()
                return
            if self.traccia and self._vicino((x, y), self.traccia[-1], 2):
                return
            self.traccia.append((x, y))
            self.vista.disegna_traccia(self.traccia, colore=self.colore_hex(self.colore))
            return
        if self.modo == MODO_DIVIDI:
            if self.zona_selezionata() is None:
                z = self.zona_in(x, y)
                if z is not None:
                    self.selezione = [z.id]
                    self.ridisegna()
                    self.l_aiuto.setText(AIUTI[MODO_DIVIDI])
                return
            if self.traccia and self._vicino((x, y), self.traccia[-1], 2):
                return
            self.traccia.append((x, y))
            self.vista.disegna_traccia(self.traccia, colore=QColor('#d00000'))
            return
        # assegna / seleziona
        ctrl = bool(mod & (Qt.ControlModifier | Qt.ShiftModifier))
        zs = self.zona_selezionata()
        if zs is not None and not ctrl and G.distanza(zs.punti, x, y) <= self.vista.raggio_scena(10):
            return      # vicino al bordo della zona selezionata: lascia spazio al doppio clic
        z = self.zona_in(x, y)
        if z is not None:
            if ctrl:
                if z.id in self.selezione:
                    self.selezione.remove(z.id)
                else:
                    self.selezione.append(z.id)
            else:
                self.selezione = [z.id]
            self.ridisegna()
            return
        p = self.proposta_in(x, y)
        if p is not None:
            if not self.colore:
                return
            pl.memorizza()
            pl.zone.append(Zona(self.colore, list(p.punti), origine=p.tipo))
            self.selezione = []
            self._dopo_modifica(tutto=True)
            return
        if self.selezione:
            self.selezione = []
            self.ridisegna()

    def _doppio_clic(self, p):
        x, y = p.x(), p.y()
        if self.modo == MODO_TRACCIA:
            self._fine_traccia()
        elif self.modo == MODO_DIVIDI:
            self._fine_divisione()
        elif self.modo == MODO_ASSEGNA:
            z = self.zona_selezionata()
            if z is None:
                return
            # doppio clic vicino a un lato: nuovo vertice
            best, bi = None, None
            n = len(z.punti)
            for i in range(n):
                a, b = z.punti[i], z.punti[(i + 1) % n]
                d = G.LineString([a, b]).distance(G.Point(x, y))
                if best is None or d < best:
                    best, bi = d, i
            if best is not None and best <= self.vista.raggio_scena(10):
                seg = G.LineString([z.punti[bi], z.punti[(bi + 1) % n]])
                q = seg.interpolate(seg.project(G.Point(x, y)))
                self.pl.memorizza()
                z.punti.insert(bi + 1, (q.x, q.y))
                self._dopo_modifica()

    def _clic_destro(self, p):
        x, y = p.x(), p.y()
        if self.modo == MODO_TRACCIA:
            if len(self.traccia) >= 3:
                self._fine_traccia()
            return
        if self.modo == MODO_DIVIDI:
            self._fine_divisione()
            return
        z = self.zona_selezionata()
        if z is None:
            return
        i = min(range(len(z.punti)), key=lambda k: math.dist(z.punti[k], (x, y)))
        if self._vicino(z.punti[i], (x, y), 10):
            if len(z.punti) <= 3:
                QMessageBox.information(self, 'Zona', 'Una zona deve avere almeno 3 punti. '
                                        'Per toglierla usa "Cancella zona".')
                return
            self.pl.memorizza()
            del z.punti[i]
            self._dopo_modifica()

    # =============================================================== operazioni
    def _fine_traccia(self):
        pts = list(self.traccia)
        # il doppio clic aggiunge anche un punto: togli i doppioni finali
        while len(pts) >= 2 and self._vicino(pts[-1], pts[-2], 3):
            pts.pop()
        self.annulla_traccia()
        if len(pts) < 3 or G.area_anello(pts) < 1:
            return
        anelli = G.a_anelli(G.a_geometria(pts))
        if not anelli:
            return
        self.pl.memorizza()
        for a in anelli:
            self.pl.zone.append(Zona(self.colore, a, origine='mano'))
        self._dopo_modifica(tutto=True)

    def _fine_divisione(self):
        pts = list(self.traccia)
        while len(pts) >= 2 and self._vicino(pts[-1], pts[-2], 3):
            pts.pop()
        self.annulla_traccia()
        z = self.zona_selezionata()
        if z is None or len(pts) < 2:
            return
        parti = G.dividi(z.punti, pts)
        if len(parti) < 2:
            QMessageBox.information(self, 'Dividi', 'La linea deve attraversare la zona da parte a parte.')
            return
        self.pl.memorizza()
        i = self.pl.zone.index(z)
        nuove = [Zona(z.colore, a, origine='divisione') for a in parti]
        self.pl.zone[i:i + 1] = nuove
        self.selezione = []
        self.imposta_modo(MODO_ASSEGNA)
        self._dopo_modifica(tutto=True)

    def unisci(self):
        pl = self.pl
        if pl is None:
            return
        if not pl.pt_per_m:
            QMessageBox.information(self, 'Unisci', 'Prima imposta la scala: serve per sapere quanto sono spessi i muri.')
            return
        sel = [z for z in pl.zone if z.id in self.selezione]
        if len(sel) >= 2:
            colori = {z.colore for z in sel}
            colore = sel[0].colore if len(colori) == 1 else self.colore
            if len(colori) > 1:
                c = self.imp.colore(colore)
                r = QMessageBox.question(self, 'Unisci', 'Le zone selezionate hanno colori diversi.\n'
                                         f'La zona unita sarà "{c.nome if c else colore}". Continuare?')
                if r != QMessageBox.Yes:
                    return
            ris, _ = G.unisci_tutto([z.punti for z in sel], pl.pt_per_m)
            if len(ris) > 1:
                QMessageBox.information(self, 'Unisci', 'Alcune zone selezionate non sono vicine fra loro: '
                                        f'ne risultano {len(ris)} zone separate.')
            gruppi = [(sel, ris, colore)]
        else:
            stesse = [z for z in pl.zone if z.colore == self.colore]
            if len(stesse) < 2:
                QMessageBox.information(self, 'Unisci', 'Seleziona due o più zone (Ctrl+clic), oppure scegli '
                                        'un colore che abbia almeno due zone vicine.')
                return
            ris = G.unisci([z.punti for z in stesse], pl.pt_per_m, 0.55)
            if len(ris) == len(stesse):
                QMessageBox.information(self, 'Unisci', 'Non ci sono zone vicine di questo colore da unire.')
                return
            gruppi = [(stesse, ris, self.colore)]
        pl.memorizza()
        for vecchie, nuove, colore in gruppi:
            ids = {z.id for z in vecchie}
            altre = [z.punti for z in pl.zone if z.id not in ids]
            pos = min(pl.zone.index(z) for z in vecchie)
            pl.zone = [z for z in pl.zone if z.id not in ids]
            aggiunte = []
            for a in nuove:
                for b in (G.sottrai(a, altre) if altre else [a]):     # mai sovrapporsi ad altre zone
                    aggiunte.append(Zona(colore, b, origine='unione'))
            pl.zone[pos:pos] = aggiunte
            self.selezione = [z.id for z in aggiunte]
        self._dopo_modifica(tutto=True)

    def cancella(self):
        if not self.pl or not self.selezione:
            return
        self.pl.memorizza()
        self.pl.zone = [z for z in self.pl.zone if z.id not in self.selezione]
        self.selezione = []
        self._dopo_modifica(tutto=True)

    def annulla(self):
        if self.pl and self.pl.annulla():
            self.selezione = [i for i in self.selezione if any(z.id == i for z in self.pl.zone)]
            self._ricalcola_stato()
            self._dopo_modifica(tutto=True)

    def ripeti(self):
        if self.pl and self.pl.ripeti():
            self.selezione = [i for i in self.selezione if any(z.id == i for z in self.pl.zone)]
            self._dopo_modifica(tutto=True)

    def _movimento(self, p):
        if not self.traccia:
            return
        c = {MODO_SCALA: QColor('#e0002a'), MODO_DIVIDI: QColor('#d00000')}.get(self.modo, self.colore_hex(self.colore))
        self.vista.disegna_traccia(self.traccia, colore=c, cursore=(p.x(), p.y()))

    def _vertice_spostato(self, i, pos):
        z = self.zona_selezionata()
        if z is None or i >= len(z.punti):
            return
        if not getattr(self, '_vertice_in_corso', False):
            self.pl.memorizza()
            self._vertice_in_corso = True
        z.punti[i] = (pos.x(), pos.y())
        self.vista.aggiorna_forma_zona(z)
        if self.pl.pt_per_m:
            self.l_selezione.setText(f'Zona selezionata: {formato_m2(z.area_m2(self.pl.pt_per_m))}')

    def _vertice_rilasciato(self):
        if getattr(self, '_vertice_in_corso', False):
            self._vertice_in_corso = False
            QTimer.singleShot(0, lambda: self._dopo_modifica(tutto=True))

    def _tasto(self, k):
        if k == Qt.Key_Escape:
            if self.traccia:
                self.annulla_traccia()
            elif self.modo != MODO_ASSEGNA:
                self.imposta_modo(MODO_ASSEGNA)
            elif self.selezione:
                self.selezione = []
                self.ridisegna()
        elif k in (Qt.Key_Return, Qt.Key_Enter):
            if self.modo == MODO_TRACCIA:
                self._fine_traccia()
            elif self.modo == MODO_DIVIDI:
                self._fine_divisione()
        elif k == Qt.Key_Backspace and self.traccia:
            self.traccia.pop()
            self.vista.disegna_traccia(self.traccia, colore=self.colore_hex(self.colore))
        elif k == Qt.Key_Delete:
            self.cancella()
