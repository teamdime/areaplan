"""Finestra di esportazione con anteprima."""
from __future__ import annotations

import tempfile
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QGroupBox, QListWidget,
                               QListWidgetItem, QPushButton, QCheckBox, QRadioButton, QLineEdit, QLabel,
                               QFileDialog, QMessageBox, QSplitter, QWidget, QTableWidget, QTableWidgetItem,
                               QHeaderView, QButtonGroup, QScrollArea)

from motore import esporta as X, pdf as P
from motore.progetto import CONFERMATA
from . import registro
from .canvas import pil_a_pixmap
from . import stile as S
from .stile import icona_stato, icona_colore
from .testi import formato_m2
from motore.formati import plurale


class FinestraEsporta(QDialog):
    def __init__(self, progetto, impostazioni, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Esporta le misure')
        schermo = self.screen().availableGeometry() if self.screen() else None
        self.resize(min(1250, schermo.width() - 40) if schermo else 1250,
                    min(860, schermo.height() - 60) if schermo else 860)
        self.p, self.imp = progetto, impostazioni
        self.creati = []
        pref = dict(impostazioni.export or {})
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(14)
        t = QLabel('Esporta le misure')
        t.setObjectName('titolo_grande')
        st = QLabel('I file vanno in una cartella a parte: i PDF originali restano come sono.')
        st.setObjectName('sottotitolo')
        lay.addWidget(t)
        lay.addWidget(st)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        lay.addWidget(split, 1)

        # ---------------- sinistra: scelte
        sx = QWidget()
        sl = QVBoxLayout(sx)
        sl.setContentsMargins(0, 0, 6, 0)
        sl.setSpacing(14)
        g1 = QGroupBox('1 · QUALI PLANIMETRIE')
        g1l = QVBoxLayout(g1)
        self.lista = QListWidget()
        for pl in progetto.planimetrie:
            if not pl.elaborata:
                continue
            n = len(pl.zone)
            it = QListWidgetItem(icona_stato(pl.stato), f'{pl.nome}  ·  {pl.stato}, {plurale(n, "zona", "zone")}')
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if n else Qt.Unchecked)
            it.setData(Qt.UserRole, pl.chiave)
            self.lista.addItem(it)
        self.lista.itemChanged.connect(self.aggiorna_dopo)
        self.lista.setMinimumHeight(150)
        g1l.addWidget(self.lista)
        bl = QHBoxLayout()
        for testo, crit in (('Tutte con zone', lambda pl: bool(pl.zone)),
                            ('Solo confermate', lambda pl: pl.stato == CONFERMATA and bool(pl.zone)),
                            ('Nessuna', lambda pl: False)):
            b = QPushButton(testo)
            b.clicked.connect(lambda _=False, c=crit: self._seleziona(c))
            bl.addWidget(b)
        g1l.addLayout(bl)
        sl.addWidget(g1, 1)

        g2 = QGroupBox('2 · FORMATI')
        g2l = QVBoxLayout(g2)
        g2l.setSpacing(8)
        self.c_excel = QCheckBox('Excel  —  dettaglio delle zone e totali per colore')
        self.c_csv = QCheckBox('CSV  —  come le misure precedenti (separatore ;)')
        self.c_pdf = QCheckBox('PDF colorato  —  zone modificabili, con i m²')
        self.c_riep = QCheckBox('aggiungi al PDF una pagina di riepilogo')
        for c in (self.c_excel, self.c_pdf, self.c_csv):
            c.setObjectName('formato')
        self.c_riep.setContentsMargins(28, 0, 0, 0)
        self.c_riep.setStyleSheet('margin-left: 28px;')
        for c, k, d in ((self.c_excel, 'excel', True), (self.c_csv, 'csv', True), (self.c_pdf, 'pdf', True),
                        (self.c_riep, 'riepilogo_pdf', True)):
            c.setChecked(pref.get(k, d))
            c.toggled.connect(self.aggiorna_dopo)
            g2l.addWidget(c)
        self.c_pdf.toggled.connect(self.c_riep.setEnabled)
        sl.addWidget(g2)

        g3 = QGroupBox('3 · FILE')
        g3l = QGridLayout(g3)
        self.r_uno = QRadioButton('Un file per ogni PDF (es. nome_MISURATA.pdf)')
        self.r_unico = QRadioButton('Un file unico con tutto, chiamato:')
        grp = QButtonGroup(self)
        grp.addButton(self.r_uno)
        grp.addButton(self.r_unico)
        (self.r_unico if pref.get('unico') else self.r_uno).setChecked(True)
        self.e_nome = QLineEdit(pref.get('nome_unico', 'AreaPlan_superfici'))
        self.r_uno.toggled.connect(self.aggiorna_dopo)
        self.e_nome.textChanged.connect(self.aggiorna_dopo)
        g3l.addWidget(self.r_uno, 0, 0, 1, 2)
        g3l.addWidget(self.r_unico, 1, 0)
        g3l.addWidget(self.e_nome, 1, 1)
        sl.addWidget(g3)

        g4 = QGroupBox('4 · CARTELLA DOVE SALVARE')
        g4l = QHBoxLayout(g4)
        # ogni cartella di PDF ricorda la sua cartella delle misure (proposta: «Misure AreaPlan» lì dentro).
        # Le versioni precedenti ne ricordavano una sola per tutti: si riprende solo se è dentro questa.
        cart = progetto.cartella_esportazione()
        vecchia = pref.get('cartella')
        if not progetto.cartella_export and vecchia:
            try:
                Path(vecchia).resolve().relative_to(progetto.cartella)
                cart = Path(vecchia)
            except (ValueError, OSError):
                pass
        self.e_cart = QLineEdit(str(cart))
        self.e_cart.setPlaceholderText('Scegli la cartella con «Sfoglia…»')
        self.e_cart.textChanged.connect(self.aggiorna_dopo)
        b = QPushButton('Sfoglia…')
        b.clicked.connect(self._sfoglia)
        g4l.addWidget(self.e_cart, 1)
        g4l.addWidget(b)
        sl.addWidget(g4)
        sx.setObjectName('trasparente')
        scorri = QScrollArea()
        scorri.setObjectName('trasparente')
        scorri.setWidget(sx)
        scorri.setWidgetResizable(True)
        scorri.setFrameShape(QScrollArea.NoFrame)
        scorri.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scorri.setMinimumWidth(470)
        split.addWidget(scorri)

        # ---------------- destra: anteprima
        dx = QWidget()
        dl = QVBoxLayout(dx)
        dl.setContentsMargins(6, 0, 0, 0)
        dl.setSpacing(14)
        self.avviso = QLabel()
        self.avviso.setWordWrap(True)
        self.avviso.setObjectName('avviso')
        dl.addWidget(self.avviso)
        ga = QGroupBox('ANTEPRIMA')
        gal = QVBoxLayout(ga)
        self.l_file = QLabel()
        self.l_file.setWordWrap(True)
        self.l_file.setTextInteractionFlags(Qt.TextSelectableByMouse)
        gal.addWidget(self.l_file)
        self.tab = QTableWidget(0, 2)
        self.tab.setHorizontalHeaderLabels(['Colore', 'Superficie'])
        self.tab.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tab.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.tab.horizontalHeaderItem(1).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.tab.verticalHeader().setVisible(False)
        self.tab.setShowGrid(False)
        self.tab.setFocusPolicy(Qt.NoFocus)
        self.tab.setSelectionMode(QTableWidget.NoSelection)
        self.tab.verticalHeader().setDefaultSectionSize(34)
        self.tab.setMaximumHeight(240)
        gal.addWidget(self.tab)
        self.img = QLabel('…')
        self.img.setAlignment(Qt.AlignCenter)
        self.img.setStyleSheet('background: #FAFBFC;')
        scroll = QScrollArea()
        scroll.setStyleSheet('QScrollArea { border: 1px solid #E3E6EB; border-radius: 10px; background: #FAFBFC; }')
        scroll.setWidget(self.img)
        scroll.setWidgetResizable(True)
        gal.addWidget(scroll, 1)
        dl.addWidget(ga, 1)
        split.addWidget(dx)
        split.setSizes([560, 690])

        bb = QHBoxLayout()
        bb.addStretch(1)
        b_ann = QPushButton('Chiudi')
        b_ann.setMinimumWidth(120)
        b_ann.clicked.connect(self.reject)
        self.b_ok = QPushButton('Esporta')
        self.b_ok.setObjectName('primario')
        self.b_ok.setMinimumWidth(200)
        self.b_ok.setMinimumHeight(46)
        self.b_ok.setIcon(S.icona('scarica', '#FFFFFF', colore_spento='#FFFFFF'))
        self.b_ok.clicked.connect(self.esporta)
        bb.addWidget(b_ann)
        bb.addWidget(self.b_ok)
        lay.addLayout(bb)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self.aggiorna)
        self._tmp = tempfile.TemporaryDirectory(prefix='areaplan-anteprima-')
        self.aggiorna()

    # ------------------------------------------------------------------
    def _seleziona(self, crit):
        self.lista.blockSignals(True)
        for i in range(self.lista.count()):
            it = self.lista.item(i)
            pl = self.p.trova(it.data(Qt.UserRole))
            it.setCheckState(Qt.Checked if crit(pl) else Qt.Unchecked)
        self.lista.blockSignals(False)
        self.aggiorna_dopo()

    def _sfoglia(self):
        d = QFileDialog.getExistingDirectory(self, 'Cartella dove salvare', self.e_cart.text())
        if d:
            self.e_cart.setText(d)

    def scelte(self):
        out = []
        for i in range(self.lista.count()):
            it = self.lista.item(i)
            if it.checkState() == Qt.Checked:
                out.append(self.p.trova(it.data(Qt.UserRole)))
        return out

    def cartella(self):
        """Cartella scritta dall'utente; se è relativa vale dentro la cartella dei PDF."""
        t = self.e_cart.text().strip().strip('"').strip()
        if not t:
            return ''
        p = Path(t).expanduser()
        if not p.is_absolute():
            p = self.p.cartella / p
        return str(p)

    def opzioni(self):
        nome = ''.join(c for c in self.e_nome.text().strip() if c not in '\\/:*?"<>|').strip(' .') \
            or 'AreaPlan_superfici'
        return X.Opzioni(excel=self.c_excel.isChecked(), csv=self.c_csv.isChecked(), pdf=self.c_pdf.isChecked(),
                         unico=self.r_unico.isChecked(), cartella=self.cartella(), nome_unico=nome,
                         riepilogo_pdf=self.c_riep.isChecked())

    def aggiorna_dopo(self, *_):
        self._timer.start()

    def aggiorna(self):
        pls = self.scelte()
        opz = self.opzioni()
        nc = X.non_confermate(pls)
        senza_scala = [pl for pl in pls if not pl.pt_per_m]
        avvisi = []
        if nc:
            avvisi.append(f'<b>Attenzione:</b> {plurale(len(nc), "planimetria scelta non è confermata", "planimetrie scelte non sono confermate")}: '
                          + ', '.join(pl.nome for pl in nc[:4]) + ('…' if len(nc) > 4 else ''))
        if senza_scala:
            avvisi.append(f'<b>{plurale(len(senza_scala), "planimetria", "planimetrie")} senza scala:</b> le superfici risulteranno 0.')
        doppie = [pl for pl in pls if pl.area_sovrapposta_m2() >= 0.01]
        if doppie:
            avvisi.append(f'<b>Zone sovrapposte</b> in {plurale(len(doppie), "planimetria", "planimetrie")} '
                          '(una parte della superficie verrebbe contata due volte): '
                          + ', '.join(escape(pl.nome) for pl in doppie[:4]) + ('…' if len(doppie) > 4 else ''))
        if pls and not opz.cartella:
            avvisi.append('<b>Scegli la cartella dove salvare i file</b> con «Sfoglia…».')
        self.avviso.setText('<br>'.join(avvisi))
        self.avviso.setVisible(bool(avvisi))
        piano = X.piano(pls, opz) if pls else []
        protetti = set(X.pdf_protetti(piano))
        da_creare = [x for x in piano if Path(x[1]) not in protetti]
        if not pls:
            self.l_file.setText('Nessuna planimetria scelta.')
        elif not opz.cartella:
            self.l_file.setText('Manca la cartella dove salvare.')
        elif not piano:
            self.l_file.setText('Nessun formato scelto.')
        else:
            def voce(f):
                f = Path(f)
                if f in protetti:
                    return (f'• <s>{escape(f.name)}</s> <span style="color:{S.ROSSO}"><i>(c\'è già un PDF con questo '
                            'nome che non è stato creato da AreaPlan: non verrà toccato)</i></span>')
                return '• ' + escape(f.name) + (' <i>(sostituisce quello esistente)</i>' if f.exists() else '')
            n = len(da_creare)
            testa = ('Nessun file da creare' if not n else 'Verrà creato 1 file' if n == 1
                     else f'Verranno creati {n} file')
            self.l_file.setText(f'{testa} in <b>{escape(opz.cartella)}</b>:<br>'
                                + '<br>'.join(voce(f) for _, f, _ in piano[:12])
                                + ('<br>…' if len(piano) > 12 else ''))
        self.b_ok.setEnabled(bool(da_creare))
        self.b_ok.setText(f'  Esporta {plurale(len(da_creare), "file", "file")}' if da_creare else '  Esporta')
        # totali per colore
        rr = X.righe(pls, self.imp)
        col = X.ordine_colori(self.imp, rr)
        self.tab.setRowCount(len(col) + 1)
        for r, (cid, nome, hx) in enumerate(col):
            self.tab.setItem(r, 0, QTableWidgetItem(icona_colore(hx), nome))
            a = QTableWidgetItem(formato_m2(sum(x.area for x in rr if x.colore_id == cid)))
            a.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.tab.setItem(r, 1, a)
        t0 = QTableWidgetItem('Totale')
        f = t0.font()
        f.setBold(True)
        t0.setFont(f)
        t1 = QTableWidgetItem(formato_m2(sum(x.area for x in rr)))
        t1.setFont(f)
        t1.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.tab.setItem(len(col), 0, t0)
        self.tab.setItem(len(col), 1, t1)
        # immagine della prima planimetria colorata
        prima = next((pl for pl in pls if pl.zone), None)
        if prima is None:
            self.img.setPixmap(QPixmap())
            self.img.setText('Nessuna zona da mostrare')
            return
        try:
            f = Path(self._tmp.name) / 'anteprima.pdf'
            X.esporta_pdf(f, [(prima.file, [prima])], self.imp, self.p.cartella, riepilogo=False,
                          solo_pagine_misurate=True)
            dpi = max(30, min(110, 72 * max(300, self.img.width() - 30) / max(1.0, prima.larghezza or 595)))
            img = P.immagine_pagina(f, 0, dpi=dpi, annotazioni=True)
            self.img.setPixmap(pil_a_pixmap(img))
            self.img.setToolTip(f'Anteprima del PDF colorato: {prima.nome}')
        except Exception:
            registro.errore('anteprima')
            self.img.setText('Anteprima non disponibile')

    # ------------------------------------------------------------------
    def esporta(self, conferma=True):
        pls = self.scelte()
        opz = self.opzioni()
        if not pls:
            return
        nc = X.non_confermate(pls)
        if nc and conferma:
            r = QMessageBox.question(self, 'Planimetrie non confermate',
                                     f'{plurale(len(nc), "planimetria scelta non è ancora confermata", "planimetrie scelte non sono ancora confermate")}.\n'
                                     'Vuoi esportarle lo stesso?')
            if r != QMessageBox.Yes:
                return
        if not opz.cartella:
            if conferma:
                QMessageBox.information(self, 'Esportazione', 'Scegli prima la cartella dove salvare i file.')
            return [], [('', 'non è stata scelta la cartella dove salvare')]
        piano = X.piano(pls, opz)
        protetti = set(X.pdf_protetti(piano))
        if protetti and conferma:
            nomi = '\n'.join(f'•  {f.name}' for f in sorted(protetti)[:6]) + ('\n•  …' if len(protetti) > 6 else '')
            r = QMessageBox.question(
                self, 'PDF già presenti',
                f'Nella cartella ci sono già questi PDF, che non sono stati creati da AreaPlan '
                f'(per esempio PDF originali o misurati a mano):\n{nomi}\n\n'
                'Non verranno toccati. Per crearli scegli un\'altra cartella o un altro nome.\n\n'
                'Vuoi creare gli altri file?')
            if r != QMessageBox.Yes:
                return
        esistenti = [f for _, f, _ in piano if Path(f).exists() and Path(f) not in protetti]
        if esistenti and conferma:
            r = QMessageBox.question(self, 'File già presenti',
                                     f'{plurale(len(esistenti), "file creato", "file creati")} prima da AreaPlan '
                                     f'{"esiste" if len(esistenti) == 1 else "esistono"} già e '
                                     f'{"verrà sostituito" if len(esistenti) == 1 else "verranno sostituiti"}.\n'
                                     'Continuare?')
            if r != QMessageBox.Yes:
                return
        # scelte ricordate per tutti; la cartella invece si ricorda con il lavoro di questa cartella di PDF
        self.imp.export = {'excel': opz.excel, 'csv': opz.csv, 'pdf': opz.pdf, 'unico': opz.unico,
                           'nome_unico': opz.nome_unico, 'riepilogo_pdf': opz.riepilogo_pdf}
        try:
            self.imp.salva()
        except OSError:
            pass
        self.p.imposta_cartella_esportazione(opz.cartella)
        creati, errori = X.esegui(pls, opz, self.imp, self.p.cartella)
        self.creati = creati
        if not conferma:
            return creati, errori
        testo = f'{"Creato 1 file" if len(creati) == 1 else f"Creati {len(creati)} file"} in:\n{opz.cartella}'
        if errori:
            testo += '\n\nNon è stato possibile creare:\n' + '\n'.join(
                f'• {Path(f).name}: {m}' if f else f'• {m}' for f, m in errori)
        box = QMessageBox(QMessageBox.Warning if errori else QMessageBox.Information, 'Esportazione', testo,
                          parent=self)
        b_apri = box.addButton('Apri la cartella', QMessageBox.ActionRole)
        box.addButton('OK', QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is b_apri:
            QDesktopServices.openUrl(QUrl.fromLocalFile(opz.cartella))
        return creati, errori
