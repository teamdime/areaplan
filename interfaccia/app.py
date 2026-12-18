"""Finestra principale di AreaPlan."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QApplication, QMainWindow, QStackedWidget, QFileDialog, QMessageBox,
                               QDialog, QVBoxLayout, QLabel, QProgressBar, QPushButton, QListWidget,
                               QHBoxLayout)

from motore import pdf as P
from motore.progetto import Progetto, Impostazioni
from . import registro
from .canvas import pil_a_pixmap
from .lavori import Miniature, Elaborazione
from .scelta import PaginaScelta, elenca_pdf
from .revisione import PaginaRevisione
from .stile import FOGLIO

TITOLO = 'AreaPlan'


class FinestraElaborazione(QDialog):
    def __init__(self, parent, totale):
        super().__init__(parent)
        self.setWindowTitle('Elaborazione delle planimetrie')
        self.setModal(True)
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        self.l = QLabel('Preparazione…')
        self.l.setWordWrap(True)
        lay.addWidget(self.l)
        self.barra = QProgressBar()
        self.barra.setRange(0, totale)
        lay.addWidget(self.barra)
        self.l_err = QLabel('Problemi:')
        self.l_err.hide()
        lay.addWidget(self.l_err)
        self.errori = QListWidget()
        self.errori.hide()
        lay.addWidget(self.errori)
        bl = QHBoxLayout()
        bl.addStretch(1)
        self.b = QPushButton('Interrompi')
        bl.addWidget(self.b)
        lay.addLayout(bl)
        self.finito = False

    def errore(self, nome, msg):
        self.l_err.show()
        self.errori.show()
        self.errori.addItem(f'{nome}: {msg}')

    def closeEvent(self, e):
        if not self.finito:
            e.ignore()
            self.b.click()
        else:
            super().closeEvent(e)


class Finestra(QMainWindow):
    def __init__(self, impostazioni=None):
        super().__init__()
        self.setWindowTitle(TITOLO)
        self.resize(1400, 900)
        self.imp = impostazioni or Impostazioni()
        self.progetto = None
        self.miniature = {}
        self._th_min = None
        self._th_elab = None
        self.pile = QStackedWidget()
        self.setCentralWidget(self.pile)
        self.scelta = PaginaScelta()
        self.revisione = PaginaRevisione(self.imp, self._immagine)
        self.pile.addWidget(self.scelta)
        self.pile.addWidget(self.revisione)
        self.scelta.apri_cartella.connect(self.scegli_cartella)
        self.scelta.elabora.connect(self.elabora)
        self.scelta.vai_revisione.connect(self.mostra_revisione)
        self.revisione.torna_scelta.connect(self.mostra_scelta)
        self.revisione.modificato.connect(self.salva_dopo)
        self.revisione.esporta.connect(self.esporta)
        self.revisione.gestisci_colori.connect(self.gestisci_colori)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(600)
        self._timer.timeout.connect(self.salva)
        self.statusBar().showMessage('I PDF originali non vengono mai modificati. Il lavoro si salva da solo.')

    # ------------------------------------------------------------ progetto
    def riprendi(self):
        c = self.imp.ultima_cartella
        if c and Path(c).is_dir():
            self.apri(c)

    def scegli_cartella(self):
        d = QFileDialog.getExistingDirectory(self, 'Scegli la cartella con le planimetrie',
                                             self.imp.ultima_cartella or str(Path.home()))
        if d:
            self.apri(d)

    def apri(self, cartella):
        self.salva()
        self._ferma_miniature()
        try:
            files = elenca_pdf(cartella)
        except OSError:
            QMessageBox.warning(self, TITOLO, 'Impossibile leggere la cartella.')
            return
        self.progetto = Progetto.apri(cartella)
        pagine = {}
        illeggibili = []
        for f in files:
            try:
                pagine[f] = P.numero_pagine(Path(cartella) / f)
            except Exception:
                illeggibili.append(f)
                pagine[f] = 1
        self.progetto.aggiorna_elenco(pagine)
        for f in illeggibili:
            pl = self.progetto.trova(f'{f}#0')
            if pl is not None and not pl.elaborata:
                self.progetto.segna_errore(pl, 'Il file non è un PDF leggibile o è protetto da password')
        self.imp.ultima_cartella = str(Path(cartella).resolve())
        self.imp.salva()
        self.miniature = {}
        self.scelta.imposta_progetto(self.progetto)
        self.setWindowTitle(f'{TITOLO} – {Path(cartella).name}')
        self.mostra_scelta()
        self.salva()
        self._th_min = Miniature(cartella, [f for f in files if f not in illeggibili])
        self._th_min.pronta.connect(self._miniatura)
        self._th_min.start()

    def _miniatura(self, f, i, img):
        pm = pil_a_pixmap(img)
        self.miniature[f'{f}#{i}'] = pm
        self.scelta.imposta_miniatura(f'{f}#{i}', pm)

    def _ferma_miniature(self):
        if self._th_min is not None:
            self._th_min.ferma()
            self._th_min.wait(5000)
            self._th_min = None

    def _immagine(self, pl):
        try:
            return pil_a_pixmap(P.immagine_pagina(self.progetto.percorso_pdf(pl), pl.pagina, dpi=P.DPI))
        except Exception:
            registro.errore('immagine pagina')
            return None

    def salva_dopo(self):
        self._timer.start()

    def salva(self):
        if self.progetto is None:
            return
        try:
            self.progetto.salva()
        except OSError:
            registro.errore('salvataggio')
            self.statusBar().showMessage('Attenzione: impossibile salvare il lavoro!', 10000)

    # ------------------------------------------------------------ pagine
    def mostra_scelta(self):
        if self.progetto:
            for pl in self.progetto.planimetrie:
                self.scelta.aggiorna_voce(pl)
            self.scelta.aggiorna_banner()
        self.pile.setCurrentWidget(self.scelta)

    def mostra_revisione(self):
        if not self.progetto or not any(pl.elaborata for pl in self.progetto.planimetrie):
            return
        self.revisione.imposta_progetto(self.progetto)
        self.pile.setCurrentWidget(self.revisione)
        self.revisione.vista.setFocus()

    # ------------------------------------------------------------ elaborazione
    def elabora(self, chiavi, automatico=False):
        p = self.progetto
        da_fare = []
        con_zone = []
        for k in chiavi:
            pl = p.trova(k)
            if pl is None:
                continue
            if pl.zone:
                con_zone.append(pl)
            da_fare.append(pl)
        if con_zone and not automatico:
            r = QMessageBox.question(
                self, TITOLO,
                f'{len(con_zone)} planimetrie selezionate hanno già delle zone.\n'
                'Rielaborarle aggiorna le proposte dei vani ma NON cancella le zone e la scala già sistemate.\n\n'
                'Vuoi continuare?')
            if r != QMessageBox.Yes:
                return
        lavori = [(pl.chiave, p.percorso_pdf(pl), pl.pagina, pl.nome) for pl in da_fare]
        dlg = FinestraElaborazione(self, len(lavori))
        th = Elaborazione(lavori)
        self._th_elab = th
        conteggio = {'ok': 0, 'controllo': 0, 'errore': 0}

        def avanz(k, tot, nome):
            dlg.barra.setValue(k)
            dlg.l.setText(f'Planimetria {min(k + 1, tot)} di {tot}:  {nome}' if nome else 'Completato.')

        def ris(chiave, r):
            pl = p.trova(chiave)
            vecchia_scala = pl.scala if pl.zone and pl.scala and pl.scala.fonte == 'manuale' else None
            p.applica_risultato(pl, r)
            if vecchia_scala is not None:
                pl.scala = vecchia_scala
            if pl.stato == 'Da controllare':
                conteggio['controllo'] += 1
            else:
                conteggio['ok'] += 1
            self.scelta.aggiorna_voce(pl)
            self.salva_dopo()

        def err(chiave, msg):
            pl = p.trova(chiave)
            p.segna_errore(pl, msg)
            conteggio['errore'] += 1
            dlg.errore(pl.nome, msg)
            self.scelta.aggiorna_voce(pl)
            self.salva_dopo()

        def fine(interrotto):
            dlg.finito = True
            self.salva()
            self.scelta.aggiorna_banner()
            testo = (f'{"Interrotto" if interrotto else "Fatto"}: {conteggio["ok"]} pronte, '
                     f'{conteggio["controllo"]} da controllare, {conteggio["errore"]} con errore.')
            dlg.l.setText(testo)
            dlg.b.setText('Vai alla revisione')
            dlg.b.clicked.disconnect()
            dlg.b.clicked.connect(dlg.accept)
            if automatico:
                dlg.accept()

        def interrompi():
            dlg.b.setEnabled(False)
            dlg.l.setText('Interruzione dopo la planimetria in corso…')
            th.ferma()

        th.avanzamento.connect(avanz)
        th.risultato.connect(ris)
        th.errore.connect(err)
        th.finito.connect(fine)
        dlg.b.clicked.connect(interrompi)
        th.start()
        if automatico:
            while th.isRunning():
                QApplication.processEvents()
                th.wait(20)
            QApplication.processEvents()
            dlg.finito = True
            dlg.close()
        else:
            dlg.exec()
            th.wait()
        self._th_elab = None
        self.mostra_revisione()

    # ------------------------------------------------------------ altro
    def esporta(self):
        if not self.progetto:
            return
        from .esportazione import FinestraEsporta
        self.salva()
        FinestraEsporta(self.progetto, self.imp, self).exec()

    def gestisci_colori(self):
        from .colori import FinestraColori
        usati = {}
        for pl in (self.progetto.planimetrie if self.progetto else []):
            for z in pl.zone:
                usati[z.colore] = usati.get(z.colore, 0) + 1
        if FinestraColori(self.imp, usati, self).exec():
            self.revisione.aggiorna_colori()

    def closeEvent(self, e):
        self._ferma_miniature()
        if self._th_elab is not None:
            self._th_elab.ferma()
            self._th_elab.wait()
        self.salva()
        try:
            self.imp.salva()
        except OSError:
            pass
        super().closeEvent(e)


def crea_app(argv=None):
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName(TITOLO)
    app.setStyle('Fusion')
    app.setStyleSheet(FOGLIO)
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent.parent))
    icona = base / 'risorse' / 'areaplan.png'
    if icona.exists():
        app.setWindowIcon(QIcon(str(icona)))
    return app


def chiudi_avvio():
    """Chiude la finestrella "Avvio in corso" dell'eseguibile (se c'è)."""
    import os
    if '_PYI_SPLASH_IPC' not in os.environ:
        return
    try:
        import pyi_splash
        pyi_splash.close()
    except Exception:
        pass


def main(argv=None):
    app = crea_app(argv)

    def eccezione(tipo, valore, tb):
        registro.errore('interfaccia', (tipo, valore, tb))
        QMessageBox.critical(None, TITOLO, 'Si è verificato un errore imprevisto.\n'
                             'Il lavoro fatto finora è salvato.\n'
                             f'Dettagli tecnici nel file:\n{registro.percorso()}')
    sys.excepthook = eccezione
    w = Finestra()
    w.showMaximized()
    chiudi_avvio()
    QTimer.singleShot(0, w.riprendi)
    return app.exec()
