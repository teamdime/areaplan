"""Finestra principale di AreaPlan."""
from __future__ import annotations

import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QMainWindow, QStackedWidget, QFileDialog, QMessageBox,
                               QDialog, QVBoxLayout, QLabel, QProgressBar, QPushButton, QListWidget,
                               QHBoxLayout, QFrame, QWidget, QButtonGroup, QTextBrowser)

from motore import pdf as P
from motore.esporta import CREATORE
from motore.formati import plurale
from motore.progetto import (Progetto, Impostazioni, zone_per_colore_altrove,
                             PRONTA, DA_CONTROLLARE, CONFERMATA, ERRORE)
from . import registro
from . import info
from .canvas import pil_a_pixmap
from .lavori import Miniature, Elaborazione
from .scelta import PaginaScelta, elenca_pdf
from .revisione import PaginaRevisione
from . import stile as S

TITOLO = 'AreaPlan'


class FinestraElaborazione(QDialog):
    def __init__(self, parent, totale):
        super().__init__(parent)
        self.setWindowTitle('Elaborazione delle planimetrie')
        self.setModal(True)
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        t = QLabel('Elaborazione delle planimetrie')
        t.setObjectName('titolo')
        lay.addWidget(t)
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
        self.b.setMinimumWidth(180)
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

    def reject(self):
        # Esc: mentre si lavora vale come «Interrompi», la finestra resta aperta fino alla fine
        if not self.finito:
            self.b.click()
            return
        super().reject()


class FinestraIstruzioni(QDialog):
    """Le istruzioni di una pagina, dentro il programma."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Istruzioni di AreaPlan')
        self.resize(820, 760)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)
        t = QTextBrowser()
        t.setObjectName('istruzioni')
        t.setOpenLinks(False)
        try:
            t.setHtml((info.cartella_risorse() / 'istruzioni.html').read_text(encoding='utf-8'))
        except OSError:
            t.setPlainText('Le istruzioni non si trovano. Le trovi anche nel file «Istruzioni AreaPlan.pdf» '
                           'accanto al programma.')
        lay.addWidget(t, 1)
        bl = QHBoxLayout()
        v = QLabel(info.descrizione())
        v.setObjectName('sottotitolo')
        v.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bl.addWidget(v, 1)
        b = QPushButton('Chiudi')
        b.setObjectName('primario')
        b.setMinimumWidth(140)
        b.clicked.connect(self.accept)
        bl.addWidget(b)
        lay.addLayout(bl)


class BarraSuperiore(QFrame):
    """Marchio, i tre passaggi (Cartella, Revisione, Esporta), stato del salvataggio."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('barra')
        lay = QHBoxLayout(self)
        lay.setContentsMargins(24, 10, 24, 10)
        lay.setSpacing(10)
        m = QLabel()
        m.setPixmap(S.logo(32))
        lay.addWidget(m)
        t = QLabel(TITOLO)
        t.setObjectName('marchio')
        t.setToolTip(info.descrizione())
        m.setToolTip(info.descrizione())
        lay.addWidget(t)
        lay.addStretch(1)
        self.passi = []
        self.gruppo = QButtonGroup(self)
        self.gruppo.setExclusive(True)
        for i, nome in enumerate(('Cartella', 'Revisione', 'Esporta')):
            if i:
                tr = QFrame()
                tr.setObjectName('trattino')
                lay.addWidget(tr, 0, Qt.AlignVCenter)
            b = QPushButton(f'{i + 1}   {nome}')
            b.setObjectName('passo')
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.gruppo.addButton(b, i)
            self.passi.append(b)
            lay.addWidget(b)
        self.passi[2].setCheckable(False)       # l'esportazione è una finestra, non una pagina
        lay.addStretch(1)
        self.l_salvato = QLabel()
        self.l_salvato.setObjectName('salvato')
        lay.addWidget(self.l_salvato)
        self.b_istruzioni = QPushButton('  Istruzioni')
        self.b_istruzioni.setIcon(S.icona('aiuto'))
        self.b_istruzioni.setToolTip('Come si usa AreaPlan')
        lay.addWidget(self.b_istruzioni)
        self.b_esporta = QPushButton('  Esporta…')
        self.b_esporta.setObjectName('primario')
        self.b_esporta.setIcon(S.icona('scarica', '#FFFFFF', colore_spento='#FFFFFF'))
        lay.addWidget(self.b_esporta)
        self.salvato(True)

    def attiva(self, i):
        self.passi[i].setChecked(True)

    def salvato(self, ok, testo=None):
        col = S.VERDE if ok else S.ROSSO
        segno = '✓' if ok else '!'
        self.l_salvato.setText(f'<span style="color:{col}; font-weight:700">{segno}</span>&nbsp; '
                               f'{testo or ("Lavoro salvato" if ok else "Impossibile salvare!")}')


class Finestra(QMainWindow):
    def __init__(self, impostazioni=None):
        super().__init__()
        self.setWindowTitle(TITOLO)
        self.resize(1400, 900)
        self.imp = impostazioni or Impostazioni()
        self.progetto = None
        self.miniature = {}
        self._th_min = None
        self._th_vecchie = []       # miniature di una cartella chiusa che non hanno ancora finito
        self._th_elab = None
        self.pile = QStackedWidget()
        self.barra = BarraSuperiore()
        centro = QWidget()
        centro.setObjectName('pagina')
        cl = QVBoxLayout(centro)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self.barra)
        cl.addWidget(self.pile, 1)
        self.setCentralWidget(centro)
        self.barra.passi[0].clicked.connect(self.mostra_scelta)
        self.barra.passi[1].clicked.connect(self.mostra_revisione)
        self.barra.passi[2].clicked.connect(self.esporta)
        self.barra.b_esporta.clicked.connect(self.esporta)
        self.barra.b_istruzioni.clicked.connect(self.istruzioni)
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
        self.aggiorna_barra()

    # ------------------------------------------------------------ progetto
    def riprendi(self):
        c = self.imp.ultima_cartella
        if not c:
            return
        if Path(c).is_dir():
            self.apri(c)
        else:
            self.scelta.cartella_mancante(c)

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
        pagine = {}
        illeggibili = []
        for f in files:
            try:
                n, creatore = P.info_pdf(Path(cartella) / f)
            except Exception:
                illeggibili.append(f)
                pagine[f] = 1
                continue
            if creatore == CREATORE:
                continue        # PDF colorato esportato da AreaPlan: è un risultato, non una planimetria
            pagine[f] = n
        files = [f for f in files if f in pagine]
        self.progetto = Progetto.apri(cartella)
        if self.progetto.avviso:
            QMessageBox.warning(self, TITOLO, self.progetto.avviso)
        if self.progetto.nuovo:
            self._cerca_lavoro_spostato(files)
        self.progetto.aggiorna_elenco(pagine)
        for f in illeggibili:
            pl = self.progetto.trova(f'{f}#0')
            if pl is not None and not pl.elaborata:
                self.progetto.segna_errore(pl, 'Il file non è un PDF leggibile o è protetto da password')
        self.imp.ultima_cartella = str(Path(cartella).resolve())
        try:
            self.imp.salva()
        except OSError:
            registro.errore('impostazioni')
        self.miniature = {}
        self.scelta.imposta_progetto(self.progetto)
        self.setWindowTitle(f'{TITOLO} – {Path(cartella).name}')
        self.mostra_scelta()
        self.salva()
        self._th_min = Miniature(cartella, [f for f in files if f not in illeggibili])
        self._th_min.pronta.connect(self._miniatura)
        self._th_min.start()

    def _cerca_lavoro_spostato(self, files):
        """Cartella senza lavoro salvato: forse è la stessa di prima, spostata o rinominata."""
        try:
            trovato = Progetto.cerca_lavoro_spostato(self.progetto.cartella, files)
        except Exception:
            registro.errore('ricerca lavoro')
            return
        if not trovato:
            return
        vecchia = trovato['cartella'] or 'un\'altra cartella'
        quanto = (f'{plurale(trovato["planimetrie"], "planimetria elaborata", "planimetrie elaborate")}, '
                  f'{plurale(trovato["zone"], "zona", "zone")}')
        if trovato['esiste']:
            r = QMessageBox.question(
                self, TITOLO,
                f'Gli stessi PDF sono già stati misurati nella cartella:\n{vecchia}\n({quanto}).\n\n'
                'Vuoi riprendere qui quel lavoro?\n'
                'Il lavoro nell\'altra cartella resta com\'è.')
            if r != QMessageBox.Yes:
                return
            messaggio = None
        else:
            messaggio = (f'Ho ritrovato il lavoro fatto su questi PDF quando erano nella cartella:\n{vecchia}\n\n'
                         f'Quella cartella non c\'è più (spostata, rinominata o su una chiavetta con un\'altra '
                         f'lettera): il lavoro è stato ripreso qui ({quanto}).')
        try:
            self.progetto.riprendi_lavoro(trovato)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            registro.errore('ripresa lavoro')
            QMessageBox.warning(self, TITOLO, 'Il lavoro trovato non si può leggere: si parte da capo.')
            return
        if messaggio:
            QMessageBox.information(self, TITOLO, messaggio)

    def _miniatura(self, f, i, img):
        if self.sender() is not self._th_min:
            return              # miniatura di una cartella già chiusa
        pm = pil_a_pixmap(img)
        self.miniature[f'{f}#{i}'] = pm
        self.scelta.imposta_miniatura(f'{f}#{i}', pm)

    def _ferma_miniature(self, attendi=False):
        th, self._th_min = self._th_min, None
        if th is not None:
            th.ferma()
            try:
                th.pronta.disconnect(self._miniatura)
            except (RuntimeError, TypeError):
                pass
            self._th_vecchie.append(th)
        # un thread ancora al lavoro (pagina molto grande) non va distrutto: lo si tiene finché finisce
        for t in list(self._th_vecchie):
            if attendi:
                t.wait()
            if t.isFinished():
                self._th_vecchie.remove(t)

    def _immagine(self, pl):
        try:
            return pil_a_pixmap(P.immagine_pagina(self.progetto.percorso_pdf(pl), pl.pagina, dpi=P.DPI))
        except Exception:
            registro.errore('immagine pagina')
            return None

    def salva_dopo(self):
        self._timer.start()
        if self.progetto:
            con_zone = any(pl.zone for pl in self.progetto.planimetrie)
            self.barra.b_esporta.setEnabled(con_zone)
            self.barra.passi[2].setEnabled(con_zone)

    def salva(self):
        """Salva il progetto aperto. True se salvato, False se non si può, None se non c'è niente."""
        if self.progetto is None:
            return None
        try:
            self.progetto.salva()
        except OSError:
            registro.errore('salvataggio')
            self.barra.salvato(False)
            return False
        self.barra.salvato(True)
        return True

    # ------------------------------------------------------------ pagine
    def mostra_scelta(self):
        if self.progetto:
            for pl in self.progetto.planimetrie:
                self.scelta.aggiorna_voce(pl)
            self.scelta.aggiorna_banner()
        self.pile.setCurrentWidget(self.scelta)
        self.aggiorna_barra()

    def mostra_revisione(self):
        if not self.progetto or not any(pl.elaborata for pl in self.progetto.planimetrie):
            self.aggiorna_barra()
            return
        self.revisione.imposta_progetto(self.progetto)
        self.pile.setCurrentWidget(self.revisione)
        self.revisione.vista.setFocus()
        self.aggiorna_barra()

    def aggiorna_barra(self):
        elaborate = bool(self.progetto and any(pl.elaborata for pl in self.progetto.planimetrie))
        con_zone = bool(self.progetto and any(pl.zone for pl in self.progetto.planimetrie))
        b = self.barra
        b.passi[0].setEnabled(True)
        b.passi[1].setEnabled(elaborate)
        b.passi[2].setEnabled(con_zone)
        b.b_esporta.setEnabled(con_zone)
        b.attiva(1 if self.pile.currentWidget() is self.revisione else 0)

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
                f'{plurale(len(con_zone), "planimetria selezionata ha", "planimetrie selezionate hanno")} '
                'già delle zone.\n'
                'Rielaborarle aggiorna le proposte dei vani ma NON cancella le zone né la scala sistemata a mano. '
                'Una planimetria confermata resta confermata se la scala non cambia.\n\n'
                'Vuoi continuare?')
            if r != QMessageBox.Yes:
                return
        lavori = [(pl.chiave, p.percorso_pdf(pl), pl.pagina, pl.nome, list(pl.limiti)) for pl in da_fare]
        dlg = FinestraElaborazione(self, len(lavori))
        th = Elaborazione(lavori)
        self._th_elab = th
        conteggio = {PRONTA: 0, DA_CONTROLLARE: 0, CONFERMATA: 0, ERRORE: 0}

        def avanz(k, tot, nome):
            dlg.barra.setValue(k)
            dlg.l.setText(f'Planimetria {min(k + 1, tot)} di {tot}:  {nome}' if nome else 'Completato.')

        def ris(chiave, r):
            pl = p.trova(chiave)
            p.applica_risultato(pl, r)
            conteggio[pl.stato] = conteggio.get(pl.stato, 0) + 1
            self.scelta.aggiorna_voce(pl)
            self.salva_dopo()

        def err(chiave, msg):
            pl = p.trova(chiave)
            conteggio[ERRORE] += 1
            dlg.errore(pl.nome, msg)
            if pl.zone and pl.elaborata:
                return          # già misurata: un errore (file aperto altrove, spostato…) non cancella il suo stato
            p.segna_errore(pl, msg)
            self.scelta.aggiorna_voce(pl)
            self.salva_dopo()

        def fine(interrotto):
            dlg.finito = True
            self.salva()
            self.scelta.aggiorna_banner()
            parti = [f'{conteggio[PRONTA]} pront{"a" if conteggio[PRONTA] == 1 else "e"}',
                     f'{conteggio[DA_CONTROLLARE]} da controllare']
            if conteggio[CONFERMATA]:
                parti.append(f'{conteggio[CONFERMATA]} confermat{"a" if conteggio[CONFERMATA] == 1 else "e"}')
            parti.append(f'{conteggio[ERRORE]} con errore')
            testo = f'{"Interrotto" if interrotto else "Fatto"}: ' + ', '.join(parti) + '.'

            dlg.l.setText(testo)
            dlg.b.setText('Vai alla revisione')
            dlg.b.setObjectName('primario')
            dlg.b.setIcon(S.icona('freccia', '#FFFFFF'))
            dlg.b.setLayoutDirection(Qt.RightToLeft)
            dlg.b.style().unpolish(dlg.b)
            dlg.b.style().polish(dlg.b)
            dlg.b.setEnabled(True)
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
        dlg.deleteLater()
        self._th_elab = None
        self.mostra_revisione()

    # ------------------------------------------------------------ altro
    def esporta(self):
        if not self.progetto:
            return
        from .esportazione import FinestraEsporta
        self.salva()
        dlg = FinestraEsporta(self.progetto, self.imp, self)
        dlg.exec()
        dlg.deleteLater()
        self.salva()            # la cartella scelta per l'esportazione si ricorda con il lavoro
        self.aggiorna_barra()

    def gestisci_colori(self):
        from .colori import FinestraColori
        usati = {}
        for pl in (self.progetto.planimetrie if self.progetto else []):
            for z in pl.zone:
                usati[z.colore] = usati.get(z.colore, 0) + 1
        try:
            altrove = zone_per_colore_altrove(escludi=self.progetto.percorso if self.progetto else None)
        except Exception:
            registro.errore('colori altrove')
            altrove = {}
        dlg = FinestraColori(self.imp, usati, self, altrove=altrove)
        if dlg.exec():
            self.revisione.aggiorna_colori()
        dlg.deleteLater()

    def istruzioni(self):
        dlg = FinestraIstruzioni(self)
        dlg.exec()
        dlg.deleteLater()

    def closeEvent(self, e):
        self._ferma_miniature(attendi=True)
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
    S.applica_tema(app)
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


def gestore_errori(finestra=None):
    """Errore imprevisto: lo annota nel registro, salva il lavoro e lo dice (una finestra alla
    volta, al massimo ogni 10 secondi, perché lo stesso errore può ripetersi a ogni movimento)."""
    stato = {'aperta': False, 'ultima': -1e9}

    def eccezione(tipo, valore, tb):
        registro.errore('interfaccia', (tipo, valore, tb))
        w = finestra() if callable(finestra) else finestra
        salvato = None
        if w is not None:
            try:
                salvato = w.salva()
            except Exception:
                salvato = False
        if stato['aperta'] or time.monotonic() - stato['ultima'] < 10:
            return
        if salvato is True:
            lavoro = 'Il lavoro fatto finora è stato salvato.'
        elif salvato is False:
            lavoro = 'ATTENZIONE: non è stato possibile salvare il lavoro.'
        else:
            lavoro = ''
        testo = ('Si è verificato un errore imprevisto.\n' + (lavoro + '\n' if lavoro else '')
                 + 'Se il programma si comporta in modo strano, chiudilo e riaprilo: riparte da dove eri rimasto.'
                 + f'\n\nDettagli tecnici (senza dati delle planimetrie) nel file:\n{registro.percorso()}')
        stato['aperta'] = True
        try:
            QMessageBox.critical(w, TITOLO, testo)
        finally:
            stato['aperta'] = False
            stato['ultima'] = time.monotonic()
    return eccezione


def main(argv=None):
    app = crea_app(argv)
    finestre = []
    sys.excepthook = gestore_errori(lambda: finestre[0] if finestre else None)
    w = Finestra()
    finestre.append(w)
    w.showMaximized()
    chiudi_avvio()
    QTimer.singleShot(0, w.riprendi)
    return app.exec()
