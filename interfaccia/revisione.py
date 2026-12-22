"""Pagina 2: revisione delle planimetrie (stato, scala, zone)."""
from __future__ import annotations

import math
from html import escape

from PySide6.QtCore import Qt, Signal, QPointF, QTimer, QRectF, QEvent
from PySide6.QtGui import QColor, QCursor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QLabel, QListWidget,
                               QListWidgetItem, QSplitter, QFrame, QDoubleSpinBox, QInputDialog,
                               QMessageBox, QScrollArea, QProgressBar, QGraphicsDropShadowEffect,
                               QGraphicsView, QApplication, QLineEdit, QMenu)

from motore import geometria as G, pdf as P, elabora as E, ocr as O
from motore.progetto import Zona, nuovo_id, PRONTA, DA_CONTROLLARE, CONFERMATA, ERRORE
from .canvas import Vista
from . import stile as S
from .stile import COLORI_STATO
from .elementi import (DelegatoPlanimetria, DelegatoColore, separatore, R_NOME, R_STATO, R_DETTAGLIO,
                       R_HEX, R_M2, R_ATTIVO)
from .testi import formato_m2
from motore.formati import plurale

MODO_ASSEGNA, MODO_TRACCIA, MODO_DIVIDI, MODO_SCALA = 'assegna', 'traccia', 'dividi', 'scala'
MODO_LIMITE, MODO_SELEZIONA = 'limite', 'seleziona'

AIUTI = {
    MODO_ASSEGNA: 'Clic dentro una stanza per colorarla, anche se non è tratteggiata · clic su una zona per '
                  'selezionarla (Ctrl+clic: più zone) e trascinarne i punti blu · doppio clic su un lato: '
                  'nuovo punto · tasto destro su un punto: toglilo · tasto destro su una stanza: toglila dal disegno · '
                  'rotellina: zoom · trascina il foglio per spostarlo',
    MODO_SELEZIONA: 'Seleziona: clic sulle zone colorate o sulle stanze tratteggiate, oppure trascina un riquadro. '
                    'Poi: Cancella (tasto Canc) per toglierle; per le zone colorate anche Unisci o clic su un colore.',
    MODO_TRACCIA: 'Traccia a mano: clic sui vertici; per chiudere doppio clic, Invio o clic sul primo punto. '
                  'Squadra (o Maiusc): lati ad angolo retto. Backspace toglie l\'ultimo punto, Esc annulla.',
    MODO_LIMITE: 'Limite: traccia una linea dove la stanza è aperta (porta, arco, fine del corridoio); '
                 'doppio clic o Invio per finire. Poi clicca la stanza. Tasto destro su un limite: toglilo.',
    MODO_DIVIDI: 'Dividi: traccia una linea che attraversa la zona selezionata '
                 '(clic sui punti, doppio clic o Invio per finire). Esc annulla.',
    MODO_SCALA: 'Imposta la scala: clic sul primo e poi sul secondo estremo di una misura nota '
                '(di solito le tacche della quota "10 metri").',
}
AIUTO_CONFERMATA = ('Planimetria confermata: puoi guardarla e cliccare le zone per leggerne la superficie. '
                    'Per modificarla premi «Riapri».')
MSG_CONFERMATA = 'Planimetria confermata: per modificarla premi «Riapri».'
SOGLIA_M2 = 0.01        # sovrapposizioni più piccole di così non contano
COLORE_LIMITE = '#7a1fa2' 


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
        self.sel_proposte = []                      # indici delle stanze non colorate selezionate
        self.traccia = []                           # punti in corso (traccia/dividi/scala)
        self._cache_pix = {}
        self._cache_img = {}                        # scansione per l'analisi (clic e limiti)
        self._cache_muri = {}
        self._costruisci()
        self._scorciatoie()

    # =============================================================== layout
    def _costruisci(self):
        self.setObjectName('pagina')
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        lay.addWidget(split)

        # ---- sinistra: elenco delle planimetrie
        sx = QFrame()
        sx.setObjectName('scheda')
        sx.setMinimumWidth(250)
        sxl = QVBoxLayout(sx)
        sxl.setContentsMargins(0, 14, 0, 8)
        sxl.setSpacing(8)
        t = QLabel('PLANIMETRIE')
        t.setObjectName('sezione')
        t.setContentsMargins(16, 0, 16, 0)
        sxl.addWidget(t)
        self.l_riepilogo = QLabel()
        self.l_riepilogo.setContentsMargins(16, 0, 16, 0)
        sxl.addWidget(self.l_riepilogo)
        self.barra_conf = QProgressBar()
        self.barra_conf.setObjectName('avanzamento')
        self.barra_conf.setTextVisible(False)
        cont = QHBoxLayout()
        cont.setContentsMargins(16, 0, 16, 6)
        cont.addWidget(self.barra_conf)
        sxl.addLayout(cont)
        linea = QFrame()
        linea.setFixedHeight(1)
        linea.setStyleSheet(f'background: {S.LINEA};')
        sxl.addWidget(linea)
        self.elenco = QListWidget()
        self.elenco.setObjectName('piatto')
        self.elenco.setItemDelegate(DelegatoPlanimetria(self.elenco))
        self.elenco.setMouseTracking(True)
        self.elenco.setContentsMargins(6, 0, 6, 0)
        self.elenco.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.elenco.currentRowChanged.connect(self._riga_cambiata)
        sxl.addWidget(self.elenco, 1)
        split.addWidget(sx)

        # ---- centro: intestazione, stato, disegno, aiuto
        cen = QWidget()
        cen.setObjectName('trasparente')
        cl = QVBoxLayout(cen)
        cl.setContentsMargins(4, 0, 4, 0)
        cl.setSpacing(12)
        barra = QHBoxLayout()
        barra.setSpacing(12)
        self.b_prec = QPushButton()
        self.b_prec.setObjectName('icona')
        self.b_prec.setIcon(S.icona('sinistra'))
        self.b_prec.setToolTip('Planimetria precedente (freccia sinistra)')
        self.b_succ = QPushButton('Successiva ')
        self.b_succ.setIcon(S.icona('destra'))
        self.b_succ.setLayoutDirection(Qt.RightToLeft)
        self.b_succ.setToolTip('Planimetria successiva (freccia destra)')
        self.b_prec.clicked.connect(lambda: self.vai(-1))
        self.b_succ.clicked.connect(lambda: self.vai(+1))
        titoli = QVBoxLayout()
        titoli.setSpacing(0)
        self.l_nome = QLabel()
        self.l_nome.setObjectName('titolo')
        self.l_nome.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.l_sotto = QLabel()
        self.l_sotto.setObjectName('sottotitolo')
        titoli.addWidget(self.l_nome)
        titoli.addWidget(self.l_sotto)
        barra.addWidget(self.b_prec)
        barra.addLayout(titoli, 1)
        barra.addWidget(self.b_succ)
        cl.addLayout(barra)

        self.riquadro = QFrame()
        self.riquadro.setObjectName('riquadro_stato')
        rl = QHBoxLayout(self.riquadro)
        rl.setContentsMargins(16, 10, 10, 10)
        rl.setSpacing(12)
        self.ic_stato = QLabel()
        self.ic_stato.setFixedSize(24, 24)
        self.l_stato = QLabel()
        self.l_stato.setObjectName('stato')
        self.l_stato.setWordWrap(True)
        self.b_conferma = QPushButton('  Conferma planimetria')
        self.b_conferma.setObjectName('conferma')
        self.b_conferma.setCheckable(True)
        self.b_conferma.setMinimumWidth(230)
        self.b_conferma.clicked.connect(self._conferma)
        rl.addWidget(self.ic_stato, 0, Qt.AlignVCenter)
        rl.addWidget(self.l_stato, 1)
        rl.addWidget(self.b_conferma)
        cl.addWidget(self.riquadro)

        carta = QFrame()
        carta.setObjectName('scheda')
        kl = QVBoxLayout(carta)
        kl.setContentsMargins(1, 1, 1, 1)
        self.vista = Vista()
        self.vista.setStyleSheet('border: none; border-radius: 13px;')
        kl.addWidget(self.vista)
        cl.addWidget(carta, 1)
        self._strumenti_sul_disegno()

        aiuto = QFrame()
        aiuto.setObjectName('barra_aiuto')
        al = QHBoxLayout(aiuto)
        al.setContentsMargins(14, 8, 14, 8)
        al.setSpacing(16)
        self.l_aiuto = QLabel()
        self.l_aiuto.setObjectName('aiuto')
        self.l_aiuto.setWordWrap(True)
        al.addWidget(self.l_aiuto, 1)
        self.l_selezione = QLabel()
        self.l_selezione.setObjectName('aiuto')
        self.l_selezione.setStyleSheet(f'color: {S.BLU}; font-weight: 600;')
        self.l_selezione.setWordWrap(True)
        self.l_selezione.setMaximumWidth(330)
        self.l_selezione.linkActivated.connect(lambda _: self.rimetti_tolte())
        al.addWidget(self.l_selezione)
        self.e_nome = QLineEdit()
        self.e_nome.setPlaceholderText('Destinazione (es. Camera)')
        self.e_nome.setToolTip('Destinazione della zona selezionata: compare sul disegno, nell\'Excel e nel PDF')
        self.e_nome.setMaximumWidth(220)
        self.e_nome.setVisible(False)
        self.e_nome.editingFinished.connect(self._nome_cambiato)
        al.addWidget(self.e_nome)
        cl.addWidget(aiuto)
        split.addWidget(cen)

        # ---- destra: scala, colori e superfici (scorre se lo schermo è basso)
        dx = QWidget()
        dx.setObjectName('trasparente')
        dl = QVBoxLayout(dx)
        dl.setContentsMargins(0, 0, 4, 0)
        dl.setSpacing(16)

        g_scala = QFrame()
        g_scala.setObjectName('scheda')
        gl = QVBoxLayout(g_scala)
        gl.setContentsMargins(16, 14, 16, 16)
        gl.setSpacing(8)
        t = QLabel('SCALA')
        t.setObjectName('sezione')
        gl.addWidget(t)
        riga = QHBoxLayout()
        riga.setSpacing(10)
        self.l_rapporto = QLabel()
        self.l_rapporto.setObjectName('numero')
        self.l_fonte = QLabel()
        self.l_fonte.setObjectName('sottotitolo')
        riga.addWidget(self.l_rapporto)
        riga.addWidget(self.l_fonte, 1, Qt.AlignBottom)
        gl.addLayout(riga)
        self.l_scala = QLabel()
        self.l_scala.setObjectName('nota')
        self.l_scala.setWordWrap(True)
        gl.addWidget(self.l_scala)
        dist = QHBoxLayout()
        dl_ = QLabel('Distanza fra i due punti')
        dl_.setObjectName('nota')
        self.s_metri = QDoubleSpinBox()
        self.s_metri.setRange(0.1, 1000)
        self.s_metri.setDecimals(2)
        self.s_metri.setSuffix(' m')
        self.s_metri.setValue(10)
        self.s_metri.setMinimumWidth(110)
        self.s_metri.setAlignment(Qt.AlignRight)
        self.s_metri.editingFinished.connect(self._metri_cambiati)
        dist.addWidget(dl_, 1)
        dist.addWidget(self.s_metri)
        gl.addLayout(dist)
        self.b_scala = QPushButton('Imposta la scala con due clic')
        self.b_scala.setCheckable(True)
        self.b_scala.clicked.connect(lambda c: self.imposta_modo(MODO_SCALA if c else MODO_ASSEGNA))
        gl.addWidget(self.b_scala)
        dl.addWidget(g_scala)

        self.pannello_zone = QWidget()
        self.pannello_zone.setObjectName('trasparente')
        self.pannello_zone_layout = QVBoxLayout(self.pannello_zone)
        self.pannello_zone_layout.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(self.pannello_zone, 1)
        scorri = QScrollArea()
        scorri.setObjectName('trasparente')
        scorri.setWidget(dx)
        scorri.setWidgetResizable(True)
        scorri.setFrameShape(QFrame.NoFrame)
        scorri.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scorri.setMinimumWidth(340)
        split.addWidget(scorri)
        split.setSizes([280, 860, 360])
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
        self.vista.rettangolo_scena.connect(self._rettangolo)
        self._costruisci_zone()
        self.imposta_modo(MODO_ASSEGNA)

    def _strumenti_sul_disegno(self):
        """Barra degli strumenti in alto sul disegno e comandi dello zoom in basso a destra."""
        self.galleggiante = QFrame(self.vista)
        self.galleggiante.setObjectName('galleggiante')
        gl = QVBoxLayout(self.galleggiante)
        gl.setContentsMargins(6, 6, 6, 6)
        gl.setSpacing(4)
        self._riga1, self._riga2 = QHBoxLayout(), QHBoxLayout()
        for riga in (self._riga1, self._riga2):
            riga.setSpacing(4)
            gl.addLayout(riga)
        self.b_assegna = QPushButton('Clic sulle stanze')
        self.b_assegna.setToolTip('Clic dentro una stanza: la misura e la colora con il colore scelto')
        self.b_seleziona = QPushButton('Seleziona')
        self.b_seleziona.setToolTip('Scegli più zone con un clic o con un riquadro')
        self.b_traccia = QPushButton('Traccia a mano')
        self.b_traccia.setToolTip('Disegna una zona punto per punto')
        self.b_limite = QPushButton('Limite')
        self.b_limite.setToolTip('Linea che chiude una stanza aperta: poi la stanza si misura con un clic')
        self.b_dividi = QPushButton('Dividi')
        self.b_dividi.setToolTip('Dividi una zona con una linea di taglio')
        self.bottoni_modo = ((self.b_assegna, MODO_ASSEGNA), (self.b_seleziona, MODO_SELEZIONA),
                             (self.b_traccia, MODO_TRACCIA), (self.b_limite, MODO_LIMITE),
                             (self.b_dividi, MODO_DIVIDI))
        for b, m in self.bottoni_modo:
            b.setCheckable(True)
            b.clicked.connect(lambda c, m=m: self.imposta_modo(m))
        self.b_squadra = QPushButton('Squadra')
        self.b_squadra.setCheckable(True)
        self.b_squadra.setToolTip('Traccia con lati ad angolo retto (anche tenendo premuto Maiusc)')
        self.b_unisci = QPushButton('Unisci')
        self.b_unisci.clicked.connect(self.unisci)
        self.b_cancella = QPushButton('Cancella')
        self.b_cancella.setToolTip('Cancella le zone selezionate e toglie dal disegno le stanze selezionate (tasto Canc)')
        self.b_cancella.clicked.connect(self.cancella)
        self.b_annulla = QPushButton()
        self.b_annulla.setObjectName('icona')
        self.b_annulla.setIcon(S.icona('annulla'))
        self.b_annulla.setToolTip('Annulla (Ctrl+Z)')
        self.b_annulla.clicked.connect(self.annulla)
        self.b_ripeti = QPushButton()
        self.b_ripeti.setObjectName('icona')
        self.b_ripeti.setIcon(S.icona('ripeti'))
        self.b_ripeti.setToolTip('Ripeti (Ctrl+Y)')
        self.b_ripeti.clicked.connect(self.ripeti)
        # su schermi stretti la barra va su due righe (strumenti sopra, azioni sotto)
        self._w_modi = [self.b_assegna, self.b_seleziona, self.b_traccia, self.b_limite, self.b_dividi]
        self._sep_modi = separatore()
        self._w_azioni = [self.b_unisci, self.b_cancella, self.b_squadra, separatore(),
                          self.b_annulla, self.b_ripeti]
        self._due_righe = None
        self._disponi_barra(False)
        ombra = QGraphicsDropShadowEffect(self.galleggiante)
        ombra.setBlurRadius(18)
        ombra.setOffset(0, 3)
        ombra.setColor(QColor(20, 30, 50, 40))
        self.galleggiante.setGraphicsEffect(ombra)

        self.zoom = QFrame(self.vista)
        self.zoom.setObjectName('galleggiante')
        zl = QVBoxLayout(self.zoom)
        zl.setContentsMargins(4, 4, 4, 4)
        zl.setSpacing(2)
        for nome, aiuto, f in (('piu', 'Ingrandisci (rotellina)', lambda: self._zoom(1.25)),
                               ('meno', 'Riduci (rotellina)', lambda: self._zoom(0.8)),
                               ('inquadra', "Inquadra l'edificio", self.inquadra),
                               ('pagina', 'Pagina intera', lambda: self.vista.adatta())):
            b = QPushButton()
            b.setObjectName('icona')
            b.setIcon(S.icona(nome))
            b.setToolTip(aiuto)
            b.clicked.connect(f)
            zl.addWidget(b)
        self.vista.installEventFilter(self)
        self.vista.viewport().installEventFilter(self)

    def eventFilter(self, ogg, ev):
        if ev.type() in (QEvent.Resize, QEvent.Show) and (ogg is self.vista or ogg is self.vista.viewport()):
            QTimer.singleShot(0, self._posiziona_galleggianti)
        return super().eventFilter(ogg, ev)

    def _disponi_barra(self, due_righe):
        if due_righe == self._due_righe:
            return
        self._due_righe = due_righe
        for w in self._w_modi:
            self._riga1.addWidget(w)
        self._sep_modi.setVisible(not due_righe)
        if not due_righe:
            self._riga1.addWidget(self._sep_modi)
        for w in self._w_azioni:
            (self._riga2 if due_righe else self._riga1).addWidget(w)
        if due_righe:
            self._riga2.addStretch(1)

    def _posiziona_galleggianti(self):
        v = self.vista.viewport().geometry()
        g = self.galleggiante
        larga = sum(w.sizeHint().width() + 4 for w in self._w_modi + self._w_azioni) + 40
        self._disponi_barra(larga > v.width() - 16)
        g.layout().activate()
        g.resize(g.sizeHint())
        g.move(v.x() + max(8, (v.width() - g.width()) // 2), v.y() + 14)
        z = self.zoom
        z.resize(z.sizeHint())
        z.move(v.right() - z.width() - 14, v.bottom() - z.height() - 14)
        g.raise_()
        z.raise_()

    def _zoom(self, f):
        s = self.vista.scala_vista() * f
        if 0.05 < s < 60:
            self.vista.setTransformationAnchor(QGraphicsView.AnchorViewCenter)
            self.vista.scale(f, f)
            self.vista.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
            self.vista.aggiorna_etichette()

    def _costruisci_zone(self):
        lay = self.pannello_zone_layout
        g_col = QFrame()
        g_col.setObjectName('scheda')
        cl = QVBoxLayout(g_col)
        cl.setContentsMargins(14, 14, 14, 14)
        cl.setSpacing(6)
        testa = QHBoxLayout()
        t = QLabel('COLORI E SUPERFICI')
        t.setObjectName('sezione')
        testa.addWidget(t, 1)
        b_col = QPushButton('Modifica…')
        b_col.setObjectName('collegamento')
        b_col.setCursor(Qt.PointingHandCursor)
        b_col.setToolTip('Cambia nomi e colori dell\'elenco')
        b_col.clicked.connect(self.gestisci_colori)
        testa.addWidget(b_col)
        cl.addLayout(testa)
        self.l_colori_aiuto = QLabel('Scegli un colore, poi clicca le stanze o colorale tutte insieme.')
        self.l_colori_aiuto.setObjectName('nota')
        self.l_colori_aiuto.setWordWrap(True)
        cl.addWidget(self.l_colori_aiuto)
        self.lista_colori = QListWidget()
        self.lista_colori.setObjectName('piatto')
        self.lista_colori.setItemDelegate(DelegatoColore(self.lista_colori))
        self.lista_colori.setMouseTracking(True)
        self.lista_colori.setMinimumHeight(220)
        self.lista_colori.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.lista_colori.itemClicked.connect(self._colore_cliccato)
        cl.addWidget(self.lista_colori, 1)
        self.b_colora = QPushButton('Colora tutte le stanze')
        self.b_colora.setEnabled(False)
        self.b_colora.clicked.connect(self.colora_tutte)
        cl.addWidget(self.b_colora)
        linea = QFrame()
        linea.setFixedHeight(1)
        linea.setStyleSheet(f'background: {S.LINEA};')
        cl.addWidget(linea)
        tot = QHBoxLayout()
        lt = QLabel('Totale')
        lt.setStyleSheet('font-weight: 600;')
        self.l_totale = QLabel()
        self.l_totale.setObjectName('totale')
        self.l_totale.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.l_totale.setWordWrap(True)
        tot.addWidget(lt)
        tot.addWidget(self.l_totale, 1)
        cl.addLayout(tot)
        lay.addWidget(g_col, 1)

        g_tutte = QFrame()
        g_tutte.setObjectName('scheda')
        tl = QVBoxLayout(g_tutte)
        tl.setContentsMargins(14, 14, 14, 14)
        tl.setSpacing(6)
        t = QLabel('TUTTE LE PLANIMETRIE')
        t.setObjectName('sezione')
        t.setToolTip('Somma delle zone di tutte le planimetrie di questa cartella, anche non confermate')
        tl.addWidget(t)
        self.l_tutte = QLabel()
        self.l_tutte.setTextFormat(Qt.RichText)
        self.l_tutte.setWordWrap(True)
        tl.addWidget(self.l_tutte)
        lay.addWidget(g_tutte)
        self.aggiorna_colori()

    # =============================================================== colori
    def aggiorna_colori(self):
        """Ricostruisce l'elenco dei colori (dopo una modifica dell'elenco)."""
        if self.imp.colore(self.colore) is None and self.imp.colori:
            self.colore = self.imp.colori[0].id
        self.lista_colori.blockSignals(True)
        self.lista_colori.clear()
        for c in self.imp.colori:
            it = QListWidgetItem(c.nome)
            it.setData(Qt.UserRole, c.id)
            it.setData(R_NOME, c.nome)
            it.setData(R_HEX, c.hex)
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
            it.setData(R_ATTIVO, it.data(Qt.UserRole) == self.colore)
            if it.data(Qt.UserRole) == self.colore:
                self.lista_colori.setCurrentItem(it)
        self.lista_colori.blockSignals(False)
        self.lista_colori.viewport().update()

    def _colore_cliccato(self, it):
        cid = it.data(Qt.UserRole)
        self.colore = cid
        if self.selezione and self.pl and not self._modificabile():
            self._aggiorna_totali()
            self.l_selezione.setText(MSG_CONFERMATA)
        elif self.selezione and self.pl:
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
            it = QListWidgetItem(pl.nome)
            it.setToolTip(pl.descrizione_stato())
            it.setData(Qt.UserRole, pl.chiave)
            self._dati_voce(it, pl)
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
                self._dati_voce(it, self.pl)
                it.setToolTip(self.pl.descrizione_stato())
        self._aggiorna_riepilogo()

    @staticmethod
    def _dati_voce(it, pl):
        n = len(pl.zone)
        it.setData(R_NOME, pl.file)
        it.setData(R_STATO, pl.stato)
        it.setData(R_DETTAGLIO, (f'pag. {pl.pagina + 1} di {pl.pagine_totali} · ' if pl.pagine_totali > 1 else '')
                   + pl.stato + (f' · {plurale(n, "zona", "zone")}' if n else ''))

    def _aggiorna_riepilogo(self):
        if not self.progetto:
            return
        c = self.progetto.conteggio()
        tot = len(self.progetto.planimetrie)
        conf = c.get('Confermata', 0)
        altri = [f'<span style="color:{COLORI_STATO[k]}">●</span> {c[k]}'
                 for k in ('Da controllare', 'Errore') if c.get(k)]
        self.l_riepilogo.setText(f'{conf} di {tot} confermate'
                                 + (f'&nbsp;&nbsp;<span style="color:{S.TESTO_2}">' + ' &nbsp;'.join(altri) + '</span>'
                                    if altri else ''))
        self.l_riepilogo.setToolTip(' · '.join(f'{k}: {v}' for k, v in c.items()))
        self.barra_conf.setRange(0, max(1, tot))
        self.barra_conf.setValue(conf)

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
        if self._cache_pix.get(k) is None:
            if len(self._cache_pix) > 4:
                self._cache_pix.pop(next(iter(self._cache_pix)))
            pm = self.carica_immagine(pl)
            if pm is None:
                return None
            self._cache_pix[k] = pm
        return self._cache_pix[k]

    def mostra(self, pl):
        self.annulla_traccia()
        self.pl = pl
        self.selezione, self.sel_proposte = [], []
        self.progetto.ultima = pl.chiave
        self.l_nome.setText(pl.file)
        righe = self._righe()
        pos = next((i for i, x in enumerate(righe) if x.chiave == pl.chiave), 0)
        self.l_sotto.setText((f'pagina {pl.pagina + 1} di {pl.pagine_totali} · ' if pl.pagine_totali > 1 else '')
                             + f'planimetria {pos + 1} di {len(righe)}')
        pm = self.pixmap(pl)
        if pm is None:
            if not self.progetto.percorso_pdf(pl).is_file():
                self.vista.vuota('Il file PDF non si trova più nella cartella.\n'
                                 'Rimettilo al suo posto per vedere il disegno: le zone e le superfici sono salvate.')
            else:
                self.vista.vuota('Impossibile mostrare questa pagina')
        else:
            self.vista.imposta_immagine(pm, pl.larghezza or pm.width() * 72 / P.DPI,
                                        pl.altezza or pm.height() * 72 / P.DPI)
            if pl.motore != E.VERSIONE_MOTORE and pl.stato in (PRONTA, DA_CONTROLLARE):
                # elaborata con una versione precedente: stanze tratteggiate con i contorni nuovi.
                # Le zone già fatte e le planimetrie confermate restano come sono.
                try:
                    pl.riduzione = P.riduzione_foglio(self.progetto.percorso_pdf(pl), pl.pagina)
                    pl.ricalcola_stato()
                except (P.ErrorePDF, OSError):
                    pass
                self._ricalcola_proposte()
        self.ridisegna(tutto=True)
        QTimer.singleShot(0, self.inquadra)
        QTimer.singleShot(0, self._posiziona_galleggianti)
        self.modificato.emit()

    def inquadra(self):
        """Zoom sull'edificio (vani e zone), altrimenti pagina intera."""
        pl = self.pl
        pts = [q for z in pl.zone for q in z.punti] if pl else []
        if pl:
            tolte = pl.proposte_tolte()
            pts += [q for i, p in enumerate(pl.proposte) if p.tipo in ('vano', 'scala') and i not in tolte
                    for q in p.punti]
        if len(pts) < 3:
            self.vista.adatta()
            return
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        r = QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
        m = max(r.width(), r.height()) * 0.06 + 10
        # spazio in alto per la barra degli strumenti che sta sopra il disegno
        self.vista.zoom_a(r.adjusted(-m, -m - r.height() * 0.16, m, m))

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

    def visibili(self):
        """Indici delle stanze proposte che si vedono: né colorate né tolte dal disegno."""
        if not self.pl:
            return []
        via = self.coperte() | self.pl.proposte_tolte()
        return [i for i in range(len(self.pl.proposte)) if i not in via]

    def colore_hex(self, cid):
        c = self.imp.colore(cid)
        return QColor(c.hex if c else '#888888')

    def ridisegna(self, tutto=False):
        pl = self.pl
        if pl is None:
            return
        mod = self._modificabile(avvisa=False)
        if tutto:
            vis = set(self.visibili())
            self.sel_proposte = [i for i in self.sel_proposte if i in vis]
            self.vista.disegna_proposte(pl.proposte, set(range(len(pl.proposte))) - vis, set(self.sel_proposte))
            self.vista.disegna_scala(pl.scala, modificabile=mod, riduzione=pl.riduzione)
            self.vista.disegna_limiti(pl.limiti)
            self._aggiorna_colora(vis, mod)
        self.vista.disegna_zone(pl.zone, self.colore_hex, pl.pt_per_m, set(self.selezione))
        sel = self.zona_selezionata()
        self.vista.disegna_vertici(sel if len(self.selezione) == 1 and mod else None)
        self._aggiorna_stato()
        self._aggiorna_scala_testo()
        self._aggiorna_totali()

    def _aggiorna_stato(self):
        pl = self.pl
        stato = pl.stato or 'Da elaborare'
        sfondo, bordo, testo = S.RIQUADRO_STATO.get(stato, S.RIQUADRO_STATO['Da elaborare'])
        col = COLORI_STATO.get(stato, S.TESTO)
        self.riquadro.setStyleSheet(f'QFrame#riquadro_stato {{ background: {sfondo}; border: 1px solid {bordo}; '
                                    f'border-radius: 12px; }} QLabel {{ background: transparent; }}')
        motivi = '; '.join(pl.motivi) if pl.motivi else ''
        self.l_stato.setText(f'<b style="color:{col}">{stato}</b>'
                             + (f'<span style="color:{testo}"> — {motivi}</span>' if motivi else ''))
        nome_ic = {'Confermata': 'spunta', 'Errore': 'errore', 'Da controllare': 'avviso'}.get(stato, 'info')
        self.ic_stato.setPixmap(S.pixmap_svg(S.svg(nome_ic, col), 22))
        self.b_conferma.blockSignals(True)
        self.b_conferma.setChecked(pl.stato == CONFERMATA)
        self.b_conferma.setText('  Riapri' if pl.stato == CONFERMATA else '  Conferma planimetria')
        self.b_conferma.setIcon(S.icona('riapri', S.VERDE) if pl.stato == CONFERMATA
                                else S.icona('spunta', '#FFFFFF', spessore=2.6, colore_spento=S.SPENTO))
        self.b_conferma.setToolTip('La planimetria è confermata: clic per riaprirla e modificarla'
                                   if pl.stato == CONFERMATA else 'Segna la planimetria come controllata')
        self.b_conferma.setEnabled(pl.stato != ERRORE)
        self.b_conferma.blockSignals(False)
        mod = self._modificabile(avvisa=False)
        for w in (self.b_traccia, self.b_limite, self.b_dividi, self.b_unisci, self.b_scala, self.s_metri):
            w.setEnabled(mod)
        self._aggiorna_aiuto()
        r = self.elenco.currentRow()
        self.b_prec.setEnabled(r > 0)
        self.b_succ.setEnabled(r < self.elenco.count() - 1)

    def _aggiorna_scala_testo(self):
        s = self.pl.scala if self.pl else None
        if s is None or not s.valida():
            self.l_rapporto.setText(f'<span style="color:{S.ROSSO}">—</span>')
            self.l_fonte.setText('non impostata')
            self.l_scala.setText(f'<span style="color:{S.ROSSO}">Le superfici non si possono calcolare: '
                                 'premi «Imposta la scala con due clic».</span>')
        else:
            fonte = 'letta dal PDF' if s.fonte == 'pdf' else 'impostata a mano'
            comune = P.scala_comune(self.pl.scala_disegno)
            self.l_rapporto.setText(f'1:{round(self.pl.scala_disegno)}')
            if self.pl.riduzione > 1:
                fonte += ' · foglio ridotto'
            self.l_fonte.setText(fonte + ('' if comune else f' · <b style="color:{S.AMBRA}">insolita</b>'))
            self.l_scala.setText('Trascina i punti rossi sulle tacche per correggerla.'
                                 if self._modificabile(avvisa=False) else
                                 'Per correggerla premi «Riapri».')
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
            it.setData(R_NOME, c.nome)
            it.setData(R_HEX, c.hex)
            it.setData(R_ATTIVO, c.id == self.colore)
            if n.get(c.id):
                it.setData(R_M2, formato_m2(tot.get(c.id, 0)) if ppm else 'scala mancante')
                it.setData(R_DETTAGLIO, plurale(n[c.id], 'zona', 'zone'))
                it.setText(f'{c.nome}  {it.data(R_M2)}')
            else:
                it.setData(R_M2, '')
                it.setData(R_DETTAGLIO, '')
                it.setText(c.nome)
        self.lista_colori.viewport().update()
        # colori non più in elenco ma usati da zone
        orfani = [k for k in tot if self.imp.colore(k) is None]
        somma = sum(tot.values())
        testo = formato_m2(somma) if ppm else '<span style="font-size:15px">imposta la scala</span>'
        if orfani:
            testo += (f'<br><span style="color:{S.ROSSO}; font-size:13px; font-weight:400">'
                      'Alcune zone hanno un colore tolto dall\'elenco</span>')
        doppia = self.pl.area_sovrapposta_m2() if self.pl and ppm else 0.0
        if doppia >= SOGLIA_M2:
            testo += (f'<br><span style="color:{S.ROSSO}; font-size:13px; font-weight:400">'
                      f'Attenzione: {formato_m2(doppia)} coperti da più zone (contati due volte)</span>')
        self.l_totale.setText(testo)
        self._aggiorna_tutte()
        sel = [z for z in (self.pl.zone if self.pl else []) if z.id in self.selezione]
        self.e_nome.setVisible(len(sel) == 1)
        self.e_nome.setEnabled(self._modificabile(avvisa=False))
        if len(sel) == 1 and not self.e_nome.hasFocus():
            self.e_nome.setText(sel[0].nome)
        ns = len(self.sel_proposte)
        if not sel and not ns:
            nt = len(self.pl.tolte) if self.pl else 0
            self.l_selezione.setText(f'{plurale(nt, "stanza tolta", "stanze tolte")} dal disegno. '
                                     f'<a href="rimetti" style="color:{S.BLU}">Rimetti</a>'
                                     if nt and self._modificabile(avvisa=False) else '')
        elif ns:
            testo = plurale(ns, 'stanza non colorata', 'stanze non colorate')
            if sel:
                testo = plurale(len(sel), 'zona colorata', 'zone colorate') + ' e ' + testo
            self.l_selezione.setText(f'Selezione: {testo}. Premi Cancella per togliere '
                                     + ('tutto.' if sel else 'dal disegno.'))
        else:
            a = sum(z.area_m2(ppm) for z in sel) if ppm else 0
            self.l_selezione.setText(f'{plurale(len(sel), "zona selezionata", "zone selezionate")}: {formato_m2(a)}. '
                                     'Clic su un colore per cambiarlo.')
        mod = self._modificabile(avvisa=False)
        self.b_cancella.setEnabled(bool(sel or ns) and mod)
        self.b_annulla.setEnabled(bool(self.pl and self.pl.storia) and mod)
        self.b_ripeti.setEnabled(bool(self.pl and self.pl.futuro) and mod)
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
            doppia = pl.area_sovrapposta_m2()
            if doppia >= SOGLIA_M2:
                r = QMessageBox.question(
                    self, 'Zone sovrapposte',
                    f'{formato_m2(doppia)} sono coperti da più zone e nei totali vengono contati due volte.\n\n'
                    'Vuoi confermare lo stesso?', QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if r != QMessageBox.Yes:
                    self.b_conferma.setChecked(False)
                    return
            self.annulla_traccia()
            self.imposta_modo(MODO_ASSEGNA)
            pl.stato, pl.motivi = CONFERMATA, []
        else:
            pl.stato = PRONTA
            pl.ricalcola_stato()
        self._dopo_modifica(tutto=True)
        self._aggiorna_voce_elenco()
        if checked:
            QTimer.singleShot(250, lambda: self.vai(+1))

    def _ricalcola_stato(self):
        """Dopo una correzione della scala, i motivi relativi alla scala si aggiornano."""
        if self.pl is None:
            return
        self.pl.ricalcola_stato()
        self._aggiorna_voce_elenco()

    def _modificabile(self, avvisa=True):
        """Una planimetria confermata si guarda ma non si modifica: prima va riaperta."""
        if self.pl is None:
            return False
        if self.pl.stato != CONFERMATA:
            return True
        if avvisa:
            self.l_selezione.setText(MSG_CONFERMATA)
        return False

    def _aggiorna_aiuto(self):
        if self.pl is not None and self.pl.stato == CONFERMATA:
            self.l_aiuto.setText(AIUTO_CONFERMATA)
        elif self.modo == MODO_DIVIDI and self.zona_selezionata() is None:
            self.l_aiuto.setText('Dividi: prima clicca la zona da dividere, poi traccia la linea di taglio.')
        else:
            self.l_aiuto.setText(AIUTI[self.modo])

    def _aggiorna_tutte(self):
        """Totali per colore di tutte le planimetrie della cartella."""
        if not hasattr(self, 'l_tutte'):
            return
        p = self.progetto
        tot, con_zone, senza_scala = {}, 0, 0
        for pl in (p.planimetrie if p else []):
            if not pl.zone:
                continue
            if not pl.pt_per_m:
                senza_scala += 1
                continue
            con_zone += 1
            for k, v in pl.totali().items():
                tot[k] = tot.get(k, 0.0) + v
        grigio = S.TESTO_2
        if not tot:
            self.l_tutte.setText(f'<span style="color:{grigio}">Ancora nessuna zona colorata.</span>'
                                 + (f'<br><span style="color:{S.ROSSO}">{plurale(senza_scala, "planimetria", "planimetrie")}'
                                    ' con zone ma senza scala</span>' if senza_scala else ''))
            return
        ordine = [c.id for c in self.imp.colori] + sorted(k for k in tot if self.imp.colore(k) is None)
        righe = []
        for k in ordine:
            if tot.get(k, 0) <= 0:
                continue
            c = self.imp.colore(k)
            nome, hx = (c.nome, c.hex) if c else ('Colore tolto', '#888888')
            righe.append(f'<tr><td><span style="color:{hx}">■</span>&nbsp;{escape(nome)}</td>'
                         f'<td align="right">{formato_m2(tot[k])}</td></tr>')
        righe.append(f'<tr><td><b>Totale</b></td><td align="right"><b>{formato_m2(sum(tot.values()))}</b></td></tr>')
        nota = plurale(con_zone, 'planimetria con zone', 'planimetrie con zone')
        if senza_scala:
            nota += f'<br><span style="color:{S.ROSSO}">{senza_scala} senza scala: non contate</span>'
        self.l_tutte.setText(f'<table width="100%" cellspacing="0" cellpadding="2">{"".join(righe)}</table>'
                             f'<span style="color:{grigio}; font-size:13px">{nota}</span>')

    def _dopo_modifica(self, tutto=False):
        self.ridisegna(tutto=tutto)
        self.modificato.emit()

    # =============================================================== modi
    def imposta_modo(self, modo):
        self.annulla_traccia()
        if self.sel_proposte:
            self.sel_proposte = []
            if self.pl:
                self.ridisegna(tutto=True)
        if modo == MODO_TRACCIA and self.selezione:
            self.selezione = []
            if self.pl:
                self.ridisegna()
        if modo not in (MODO_ASSEGNA, MODO_SELEZIONA) and self.pl is not None and not self._modificabile():
            modo = MODO_ASSEGNA
        self.modo = modo
        self.b_scala.blockSignals(True)
        self.b_scala.setChecked(modo == MODO_SCALA)
        self.b_scala.blockSignals(False)
        self.vista.setCursor(Qt.CrossCursor if modo not in (MODO_ASSEGNA, MODO_SELEZIONA) else Qt.ArrowCursor)
        self.vista.modo_rettangolo = modo == MODO_SELEZIONA
        self._modo_cambiato()

    def _modo_cambiato(self):
        if not hasattr(self, 'b_assegna'):
            return
        for b, m in self.bottoni_modo:
            b.blockSignals(True)
            b.setChecked(self.modo == m)
            b.blockSignals(False)
        self._aggiorna_aiuto()

    def annulla_traccia(self):
        self.traccia = []
        self.vista.disegna_traccia([])

    # =============================================================== scala
    def _scala_spostata(self, k, pos):
        if not self._modificabile():
            return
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
        if not getattr(self, '_scala_in_corso', False):
            return
        self._scala_in_corso = False
        self._ricalcola_stato()
        self._dopo_modifica(tutto=True)

    def _metri_cambiati(self):
        s = self.pl.scala if self.pl else None
        if s is None or abs(s.metri - self.s_metri.value()) < 1e-9:
            return
        if not self._modificabile():
            self._aggiorna_scala_testo()
            return
        self.pl.memorizza()
        s.metri = self.s_metri.value()
        s.fonte = 'manuale'
        self._ricalcola_stato()
        self._dopo_modifica(tutto=True)

    def _fine_scala(self):
        (x1, y1), (x2, y2) = self.traccia[:2]
        self.annulla_traccia()
        if math.dist((x1, y1), (x2, y2)) < 2 or not self._modificabile():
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

    def indice_proposta_in(self, x, y):
        """Indice della stanza visibile (non colorata, non tolta) sotto il punto, o None."""
        cand = [i for i in self.visibili() if G.contiene(self.pl.proposte[i].punti, x, y)]
        return min(cand, key=lambda i: G.area_anello(self.pl.proposte[i].punti)) if cand else None

    def proposta_in(self, x, y):
        i = self.indice_proposta_in(x, y)
        return None if i is None else self.pl.proposte[i]

    def _vicino(self, a, b, px=9):
        return math.dist(a, b) <= self.vista.raggio_scena(px)

    def _clic_zone(self, x, y, mod):
        pl = self.pl
        if self.modo == MODO_TRACCIA:
            if len(self.traccia) >= 3 and self._vicino((x, y), self.traccia[0]):
                self._fine_traccia()
                return
            x, y = self._aggancia(x, y)
            if self.traccia and self._vicino((x, y), self.traccia[-1], 2):
                return
            self.traccia.append((x, y))
            self.vista.disegna_traccia(self.traccia, colore=self.colore_hex(self.colore))
            return
        if self.modo == MODO_LIMITE:
            if not self._modificabile():
                return
            x, y = self._aggancia(x, y)
            if self.traccia and self._vicino((x, y), self.traccia[-1], 2):
                return
            self.traccia.append((x, y))
            self.vista.disegna_traccia(self.traccia, colore=QColor(COLORE_LIMITE))
            return
        if self.modo == MODO_SELEZIONA:
            z = self.zona_in(x, y)
            i = self.indice_proposta_in(x, y) if z is None else None
            if z is not None:
                lista, cosa = self.selezione, z.id
            else:
                lista, cosa = self.sel_proposte, i
            if cosa is None:
                if not (mod & (Qt.ControlModifier | Qt.ShiftModifier)):
                    self.selezione, self.sel_proposte = [], []
            elif cosa in lista:
                lista.remove(cosa)
            else:
                lista.append(cosa)
            self.ridisegna(tutto=True)
            return
        if self.modo == MODO_DIVIDI:
            if self.zona_selezionata() is None:
                z = self.zona_in(x, y)
                if z is not None:
                    self.selezione = [z.id]
                    self.ridisegna()
                    self.l_aiuto.setText(AIUTI[MODO_DIVIDI])
                return
            x, y = self._aggancia(x, y)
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
        if self.selezione:
            self.selezione = []
            self.ridisegna()
        p = self.proposta_in(x, y)
        if p is not None:
            if not self.colore or not self._modificabile():
                return
            self._aggiungi_stanza([list(p.punti)], p.tipo, p.nome or pl.nome_per(p.punti))
            return
        # nessuna stanza proposta qui: si misura lo spazio chiuso attorno al clic
        if not self.colore or not self._modificabile(avvisa=False):
            return
        anelli, errore = self._vano_cliccato(x, y)
        if errore:
            self.l_selezione.setText(errore)
            return
        self._aggiungi_stanza(anelli, 'vano', pl.nome_per(anelli[0]) if anelli else '')

    def _parte_libera(self, anelli_stanza, altre):
        """(anelli da colorare, vero se una parte era già dentro altre zone): in una stanza in
        parte già colorata (es. dopo un'unione) si prende solo la parte libera."""
        soglia = self._soglia_pt2()
        anelli, tagliata = [], False
        for a in anelli_stanza:
            if altre and G.area_coperta(a, altre) >= soglia:
                anelli += G.togli_coperto(a, altre, soglia, self._spessore_pt())
                tagliata = True
            else:
                anelli.append(list(a))
        return anelli, tagliata

    def _da_colorare(self, visibili):
        """Indici delle stanze che «Colora tutte» colora: quelle selezionate, se ce ne sono,
        altrimenti tutte tranne le aree aperte (cortili, terreni), che falserebbero i totali."""
        if self.sel_proposte:
            return list(self.sel_proposte)
        return [i for i in visibili if self.pl.proposte[i].tipo != 'cortile']

    def _aggiorna_colora(self, visibili, modificabile):
        n = len(self._da_colorare(visibili))
        if self.sel_proposte:
            testo = f'Colora le stanze selezionate ({n})'
            aiuto = 'Dà il colore scelto alle stanze selezionate'
        else:
            testo = f'Colora tutte le stanze ({n})' if n else 'Colora tutte le stanze'
            aiuto = ('Dà il colore scelto a tutte le stanze non ancora colorate di questa planimetria. '
                     'Le aree aperte (azzurre) restano fuori: si colorano con un clic')
        self.b_colora.setText(testo)
        self.b_colora.setToolTip(aiuto)
        self.b_colora.setEnabled(bool(n and self.colore and modificabile))

    def colora_tutte(self):
        """Il colore scelto a tutte le stanze trovate (o a quelle selezionate), in un colpo solo:
        un solo Annulla le riporta come prima."""
        pl = self.pl
        if not pl or not self.colore or not self._modificabile():
            return
        solo_scelte = bool(self.sel_proposte)
        visibili = self.visibili()
        indici = self._da_colorare(visibili)
        # prima le piccole: una stanza dentro un'altra resta una zona a sé
        indici.sort(key=lambda i: G.area_anello(pl.proposte[i].punti))
        altre = [z.punti for z in pl.zone]
        nuove, n = [], 0
        for i in indici:
            q = pl.proposte[i]
            anelli, _ = self._parte_libera([list(q.punti)], altre)
            nome = q.nome or pl.nome_per(q.punti)
            nuove += [Zona(self.colore, a, origine=q.tipo, nome=nome) for a in anelli]
            altre += anelli
            n += bool(anelli)
        if not nuove:
            return
        self.imposta_modo(MODO_ASSEGNA)
        pl.memorizza()
        pl.zone += nuove
        self.selezione = []
        self._dopo_modifica(tutto=True)
        testo = f'{plurale(n, "stanza colorata", "stanze colorate")} con "{self.imp.colore(self.colore).nome}".'
        aperte = 0 if solo_scelte else len(visibili) - len(indici)
        if aperte:
            testo += (' Un\'area aperta (azzurra) è rimasta fuori.' if aperte == 1 else
                      f' {aperte} aree aperte (azzurre) sono rimaste fuori.')
        self.l_selezione.setText(testo + ' Se era un errore: Annulla.')

    def _aggiungi_stanza(self, anelli_stanza, origine, nome=''):
        """Nuove zone del colore scelto; la parte già dentro altre zone non si aggiunge."""
        pl = self.pl
        anelli, tagliata = self._parte_libera(anelli_stanza, [z.punti for z in pl.zone])
        if not anelli:
            self.l_selezione.setText('Questa stanza è già tutta dentro un\'altra zona.')
            return
        pl.memorizza()
        for a in anelli:
            pl.zone.append(Zona(self.colore, a, origine=origine, nome=nome))
        self.selezione = []
        self._dopo_modifica(tutto=True)
        if tagliata:
            self.l_selezione.setText('Una parte della stanza era già in un\'altra zona: '
                                     'è stata aggiunta solo la parte libera.')

    # ---- muri della pagina per il clic dentro le stanze (calcolati una volta e tenuti)
    def _immagine_analisi(self, pl):
        k = pl.chiave
        if k not in self._cache_img:
            if len(self._cache_img) > 2:
                self._cache_img.pop(next(iter(self._cache_img)))
            self._cache_img[k] = P.scansione(self.progetto.percorso_pdf(pl), pl.pagina)
        return self._cache_img[k]

    def _ppm_analisi(self, pl):
        return pl.pt_per_m * P.K if pl.pt_per_m else E.PPM_PROVVISORIO

    def _muri(self, pl):
        chiave = (pl.chiave, round(self._ppm_analisi(pl), 3), repr(pl.limiti), len(pl.scritte))
        if self._cache_muri.get('chiave') != chiave:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                img = self._immagine_analisi(pl)
                self._cache_muri = {'chiave': chiave,
                                    'muri': E.muri_pagina(img, self._ppm_analisi(pl), pl.limiti, pl.scritte,
                                                          pl.riduzione)}
            finally:
                QApplication.restoreOverrideCursor()
        return self._cache_muri['muri']

    def _vano_cliccato(self, x, y):
        try:
            muri = self._muri(self.pl)
        except Exception:
            return [], 'Non riesco a leggere il disegno di questa pagina: traccia la zona a mano.'
        return E.vano_da_punto(muri, self._ppm_analisi(self.pl), x, y)

    def _ricalcola_proposte(self):
        """Dopo un limite: le stanze tratteggiate tengono conto delle nuove linee."""
        pl = self.pl
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            img = self._immagine_analisi(pl)
            proposte, _ = E.proposte_da_scansione(img, self._ppm_analisi(pl), pl.limiti, pl.scritte, pl.riduzione)
            proposte = E.senza_cartellini(proposte, pl.etichette, pl.riduzione)
            for p in proposte:
                p.nome = O.nome_per_anelli(p.punti, pl.etichette)
            pl.proposte, pl.motore = proposte, E.VERSIONE_MOTORE
            self.sel_proposte = []
        except Exception:
            pass        # il disegno non si legge: restano le proposte di prima
        finally:
            QApplication.restoreOverrideCursor()

    # ---- squadra: lati paralleli o perpendicolari al lato precedente
    def _squadra(self):
        maiusc = bool(QApplication.keyboardModifiers() & Qt.ShiftModifier)
        return self.b_squadra.isChecked() != maiusc

    def _aggancia(self, x, y):
        if not self.traccia or not self._squadra():
            return x, y
        ax, ay = self.traccia[-1]
        if len(self.traccia) >= 2:
            bx, by = self.traccia[-2]
            ux, uy = ax - bx, ay - by
        else:
            ux, uy = 1.0, 0.0
        n = math.hypot(ux, uy) or 1.0
        ux, uy = ux / n, uy / n
        vx, vy = x - ax, y - ay
        lungo, traverso = vx * ux + vy * uy, -vx * uy + vy * ux
        if abs(lungo) >= abs(traverso):
            return ax + lungo * ux, ay + lungo * uy
        return ax - traverso * uy, ay + traverso * ux

    def _chiudi_in_squadra(self, pts):
        """Ultimo punto spostato perché anche l'ultimo lato sia ad angolo retto con il primo."""
        if len(pts) < 4 or not self._squadra():
            return pts
        (fx, fy), (sx, sy), (px, py), (lx, ly) = pts[0], pts[1], pts[-2], pts[-1]
        dx, dy = lx - px, ly - py                     # direzione dell'ultimo lato
        ex, ey = -(sy - fy), sx - fx                  # perpendicolare al primo lato, dal primo punto
        det = dx * ey - dy * ex
        if abs(det) < 1e-9:
            return pts
        t = ((fx - px) * ey - (fy - py) * ex) / det
        q = (px + t * dx, py + t * dy)
        if math.dist(q, (lx, ly)) <= self.vista.raggio_scena(30):
            pts = pts[:-1] + [q]
        return pts

    def _testo_lato(self, a, b):
        ppm = self.pl.pt_per_m if self.pl else 0
        if not ppm:
            return ''
        return f'Lato: {math.dist(a, b) / ppm:.2f} m'.replace('.', ',')

    def _rettangolo(self, r, mod):
        if self.pl is None or self.modo != MODO_SELEZIONA:
            return
        q = G.a_geometria([(r.left(), r.top()), (r.right(), r.top()), (r.right(), r.bottom()),
                           (r.left(), r.bottom())])
        dentro = [z.id for z in self.pl.zone if G.a_geometria(z.punti).intersects(q)]
        # una stanza non colorata è scelta se sta almeno per metà nel riquadro: così un cortile
        # grande attorno alla casa non finisce in ogni selezione
        stanze = []
        for i in self.visibili():
            g = G.a_geometria(self.pl.proposte[i].punti)
            if g.area and g.intersection(q).area >= 0.5 * g.area:
                stanze.append(i)
        if mod & (Qt.ControlModifier | Qt.ShiftModifier):
            self.selezione += [i for i in dentro if i not in self.selezione]
            self.sel_proposte += [i for i in stanze if i not in self.sel_proposte]
        else:
            self.selezione, self.sel_proposte = dentro, stanze
        self.ridisegna(tutto=True)

    def _nome_cambiato(self):
        z = self.zona_selezionata()
        t = self.e_nome.text().strip()
        if z is None or t == z.nome or not self._modificabile(avvisa=False):
            return
        self.pl.memorizza()
        z.nome = t
        self._dopo_modifica()

    # ---- limiti
    def _fine_limite(self):
        pts = list(self.traccia)
        while len(pts) >= 2 and self._vicino(pts[-1], pts[-2], 3):
            pts.pop()
        self.annulla_traccia()
        if len(pts) < 2 or not self._modificabile():
            return
        # le estremità si allungano di poco: chi si ferma appena prima del muro chiude lo stesso
        d = self.vista.raggio_scena(6)
        for i, j in ((0, 1), (-1, -2)):
            (x0, y0), (x1, y1) = pts[i], pts[j]
            n = math.hypot(x0 - x1, y0 - y1) or 1.0
            pts[i] = (x0 + (x0 - x1) / n * d, y0 + (y0 - y1) / n * d)
        self.pl.memorizza()
        self.pl.limiti.append(pts)
        self._ricalcola_proposte()
        self._dopo_modifica(tutto=True)
        self.l_selezione.setText('Limite aggiunto: ora clicca la stanza per misurarla.')

    def _togli_limite(self, x, y):
        pl = self.pl
        if not pl.limiti or not self._modificabile():
            return
        r = self.vista.raggio_scena(8)
        for i, linea in enumerate(pl.limiti):
            if len(linea) >= 2 and G.LineString(linea).distance(G.Point(x, y)) <= r:
                pl.memorizza()
                del pl.limiti[i]
                self._ricalcola_proposte()
                self._dopo_modifica(tutto=True)
                self.l_selezione.setText('Limite tolto.')
                return

    def _doppio_clic(self, p):
        x, y = p.x(), p.y()
        if self.modo == MODO_TRACCIA:
            self._fine_traccia()
        elif self.modo == MODO_LIMITE:
            self._fine_limite()
        elif self.modo == MODO_DIVIDI:
            self._fine_divisione()
        elif self.modo == MODO_ASSEGNA:
            z = self.zona_selezionata()
            if z is None or not self._modificabile(avvisa=False):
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
        if self.modo == MODO_LIMITE:
            if len(self.traccia) >= 2:
                self._fine_limite()
            elif not self.traccia:
                self._togli_limite(x, y)
            return
        if self.modo == MODO_SCALA:
            return
        z = self.zona_selezionata()
        if z is None or not self._modificabile(avvisa=False) or not self._vicino_a_un_vertice(z, x, y):
            self._apri_menu(x, y)
            return
        i = min(range(len(z.punti)), key=lambda k: math.dist(z.punti[k], (x, y)))
        if self._vicino(z.punti[i], (x, y), 10):
            if len(z.punti) <= 3:
                QMessageBox.information(self, 'Zona', 'Una zona deve avere almeno 3 punti. '
                                        'Per toglierla usa «Cancella».')
                return
            self.pl.memorizza()
            del z.punti[i]
            self._dopo_modifica()

    def _vicino_a_un_vertice(self, z, x, y):
        return any(self._vicino(q, (x, y), 10) for q in z.punti)

    # ---- menu del tasto destro
    def _apri_menu(self, x, y):
        m = self.menu_in(x, y)
        if m is not None:
            m.popup(QCursor.pos())

    def menu_in(self, x, y):
        """Il menu del tasto destro nel punto dato, o None se non c'è niente da fare lì."""
        pl = self.pl
        z = self.zona_in(x, y)
        i = self.indice_proposta_in(x, y) if z is None else None
        if z is None and i is None and not pl.tolte:
            return None
        if not self._modificabile():
            return None
        m = QMenu(self)
        m.setAttribute(Qt.WA_DeleteOnClose)
        if z is not None:
            m.addAction('Cancella questa zona colorata').triggered.connect(
                lambda *_, k=z.id: self._togli([k], []))
        if i is not None:
            m.addAction('Togli questa stanza dal disegno').triggered.connect(lambda *_: self._togli([], [i]))
        vis = self.visibili()
        if len(vis) > (i is not None):
            m.addAction(f'Togli tutte le stanze non colorate ({len(vis)})').triggered.connect(
                lambda *_: self._togli([], self.visibili()))
        if pl.tolte:
            m.addSeparator()
            m.addAction(f'Rimetti le stanze tolte ({len(pl.tolte)})').triggered.connect(
                lambda *_: self.rimetti_tolte())
        return m

    # =============================================================== operazioni
    def _fine_traccia(self):
        pts = list(self.traccia)
        # il doppio clic aggiunge anche un punto: togli i doppioni finali
        while len(pts) >= 2 and self._vicino(pts[-1], pts[-2], 3):
            pts.pop()
        pts = self._chiudi_in_squadra(pts)
        self.annulla_traccia()
        if len(pts) < 3 or G.area_anello(pts) < 1 or not self._modificabile():
            return
        anelli = G.a_anelli(G.a_geometria(pts))
        if not anelli:
            return
        pl = self.pl
        soglia = self._soglia_pt2()
        altre = [z.punti for z in pl.zone]
        coperta = sum(G.area_coperta(a, altre) for a in anelli) if altre else 0.0
        zone = list(pl.zone)
        if coperta >= soglia:
            scelta = self._chiedi_sovrapposizione(coperta)
            if scelta is None:
                return
            if scelta == 'nuova':
                anelli = [b for a in anelli for b in G.togli_coperto(a, altre, soglia, self._spessore_pt())]
                if not anelli:
                    QMessageBox.information(self, 'Traccia a mano', 'La zona tracciata è già tutta colorata.')
                    return
            else:
                zone = []
                for z in pl.zone:
                    if G.area_coperta(z.punti, anelli) < soglia:
                        zone.append(z)
                        continue
                    for k, parte in enumerate(G.togli_coperto(z.punti, anelli, soglia, self._spessore_pt())):
                        zone.append(Zona(z.colore, parte, z.id if k == 0 else nuovo_id(), z.origine, z.nome))
        pl.memorizza()
        pl.zone = zone + [Zona(self.colore, a, origine='mano', nome=pl.nome_per(a)) for a in anelli]
        self.selezione = [i for i in self.selezione if any(z.id == i for z in pl.zone)]
        self._dopo_modifica(tutto=True)

    def _soglia_pt2(self):
        """SOGLIA_M2 in punti² (qualche punto² se la scala manca)."""
        ppm = self.pl.pt_per_m if self.pl else 0
        return SOGLIA_M2 * ppm ** 2 if ppm else 4.0

    def _spessore_pt(self):
        """Strisce più sottili di così (5 cm, almeno un pixel e mezzo della scansione) sono resti
        dei bordi quasi coincidenti: non diventano zone."""
        ppm = self.pl.pt_per_m if self.pl else 0
        return max(0.05 * ppm, 1.5 * 72 / P.DPI)

    def _chiedi_sovrapposizione(self, coperta_pt2):
        ppm = self.pl.pt_per_m
        quanto = f'{formato_m2(coperta_pt2 / ppm ** 2)} già colorati' if ppm else 'una parte già colorata'
        box = QMessageBox(self)
        box.setWindowTitle('Zone sovrapposte')
        box.setIcon(QMessageBox.Question)
        box.setText(f'La zona tracciata copre {quanto} da altre zone.\n'
                    'Se restassero sovrapposte, quella superficie verrebbe contata due volte.')
        b_nuova = box.addButton('Togli dalla nuova la parte già colorata', QMessageBox.AcceptRole)
        b_sotto = box.addButton('Togli la parte dalle zone sotto', QMessageBox.AcceptRole)
        box.addButton('Annulla', QMessageBox.RejectRole)
        box.setDefaultButton(b_nuova)
        box.exec()
        c = box.clickedButton()
        box.deleteLater()
        return 'nuova' if c is b_nuova else 'sotto' if c is b_sotto else None

    def _fine_divisione(self):
        pts = list(self.traccia)
        while len(pts) >= 2 and self._vicino(pts[-1], pts[-2], 3):
            pts.pop()
        self.annulla_traccia()
        z = self.zona_selezionata()
        if z is None or len(pts) < 2 or not self._modificabile():
            return
        parti = G.dividi(z.punti, pts)
        if len(parti) < 2:
            QMessageBox.information(self, 'Dividi', 'La linea deve attraversare la zona da parte a parte.')
            return
        self.pl.memorizza()
        i = self.pl.zone.index(z)
        nuove = [Zona(z.colore, a, origine='divisione', nome=self.pl.nome_per(a) or z.nome) for a in parti]
        self.pl.zone[i:i + 1] = nuove
        self.selezione = []
        self.imposta_modo(MODO_ASSEGNA)
        self._dopo_modifica(tutto=True)

    def unisci(self):
        pl = self.pl
        if pl is None or not self._modificabile():
            return
        if not pl.pt_per_m:
            QMessageBox.information(self, 'Unisci', 'Prima imposta la scala: serve per sapere quanto sono spessi i muri.')
            return
        sel = [z for z in pl.zone if z.id in self.selezione]
        if len(sel) < 2 and self.sel_proposte:
            QMessageBox.information(self, 'Unisci', 'Le stanze non colorate non si uniscono: '
                                    'prima dai loro un colore con «Clic sulle stanze».')
            return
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
            nomi = []
            for z in vecchie:
                for n in (z.nome or '').split(' + '):
                    if n and n not in nomi:
                        nomi.append(n)
            for a in nuove:
                for b in (G.sottrai(a, altre) if altre else [a]):     # mai sovrapporsi ad altre zone
                    nome = ' + '.join(n for n in nomi if n in pl.nome_per(b).split(' + ')) or \
                        (' + '.join(nomi) if len(nuove) == 1 else pl.nome_per(b))
                    aggiunte.append(Zona(colore, b, origine='unione', nome=nome))
            pl.zone[pos:pos] = aggiunte
            self.selezione = [z.id for z in aggiunte]
        self._dopo_modifica(tutto=True)

    def cancella(self):
        self._togli(self.selezione, self.sel_proposte)

    def _togli(self, zone, stanze):
        """Cancella le zone colorate (per id) e toglie dal disegno le stanze proposte (per indice).
        Una zona cancellata torna stanza tratteggiata; una stanza tolta non si vede più finché
        non la si rimette, ma si può ancora colorare con un clic."""
        pl = self.pl
        if not pl or not (zone or stanze) or not self._modificabile():
            return
        pl.memorizza()
        via = set(zone)
        pl.tolte += [list(pl.proposte[i].punti) for i in stanze]
        pl.zone = [z for z in pl.zone if z.id not in via]
        self.selezione = [i for i in self.selezione if i not in via]
        self.sel_proposte = []
        self._dopo_modifica(tutto=True)

    def rimetti_tolte(self):
        if not self.pl or not self.pl.tolte or not self._modificabile():
            return
        self.pl.memorizza()
        self.pl.tolte = []
        self._dopo_modifica(tutto=True)

    def annulla(self):
        prima = repr(self.pl.limiti) if self.pl else ''
        if self.pl and self.pl.storia and self._modificabile() and self.pl.annulla():
            if repr(self.pl.limiti) != prima:
                self._ricalcola_proposte()
            self.selezione = [i for i in self.selezione if any(z.id == i for z in self.pl.zone)]
            self._ricalcola_stato()
            self._dopo_modifica(tutto=True)

    def ripeti(self):
        prima = repr(self.pl.limiti) if self.pl else ''
        if self.pl and self.pl.futuro and self._modificabile() and self.pl.ripeti():
            if repr(self.pl.limiti) != prima:
                self._ricalcola_proposte()
            self.selezione = [i for i in self.selezione if any(z.id == i for z in self.pl.zone)]
            self._ricalcola_stato()
            self._dopo_modifica(tutto=True)

    def _movimento(self, p):
        if not self.traccia:
            return
        c = {MODO_SCALA: QColor('#e0002a'), MODO_DIVIDI: QColor('#d00000'),
             MODO_LIMITE: QColor(COLORE_LIMITE)}.get(self.modo, self.colore_hex(self.colore))
        q = (p.x(), p.y()) if self.modo == MODO_SCALA else self._aggancia(p.x(), p.y())
        self.vista.disegna_traccia(self.traccia, colore=c, cursore=q)
        if self.modo in (MODO_TRACCIA, MODO_LIMITE, MODO_DIVIDI):
            self.l_selezione.setText(self._testo_lato(self.traccia[-1], q))

    def _vertice_spostato(self, i, pos):
        z = self.zona_selezionata()
        if z is None or i >= len(z.punti) or not self._modificabile(avvisa=False):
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
            elif self.modo == MODO_LIMITE:
                self._fine_limite()
            elif self.modo == MODO_DIVIDI:
                self._fine_divisione()
        elif k == Qt.Key_Backspace and self.traccia:
            self.traccia.pop()
            self.vista.disegna_traccia(self.traccia, colore=self.colore_hex(self.colore))
        elif k == Qt.Key_Delete:
            self.cancella()
