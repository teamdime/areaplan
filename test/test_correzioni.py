"""Prove delle correzioni fatte dopo la revisione del codice (senza finestre, PDF sintetici)."""
import os
import shutil
import sys
import threading
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))
sys.path.insert(0, str(RAD / 'test'))

QtWidgets = pytest.importorskip('PySide6.QtWidgets')
QtTest = pytest.importorskip('PySide6.QtTest')
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QApplication, QMessageBox, QStyle, QStyleOptionViewItem,  # noqa: E402
                               QTextBrowser)

from strumenti import sintetico as S  # noqa: E402
from motore.formati import m2 as formato_m2  # noqa: E402
from motore.progetto import Impostazioni, CONFERMATA, PRONTA  # noqa: E402


class Risposte:
    """Risponde da sola alle finestre di messaggio, che in una prova automatica bloccherebbero
    tutto: annota il testo e preme il pulsante chiesto (testo o pulsante standard), altrimenti
    quello predefinito."""

    def __init__(self):
        self.testi = []
        self.coda = []
        self.timer = QTimer()
        self.timer.timeout.connect(self._guarda)
        self.timer.start(20)

    def _guarda(self):
        for w in QApplication.topLevelWidgets():
            if not (isinstance(w, QMessageBox) and w.isVisible()):
                continue
            self.testi.append(w.text())
            voluto = self.coda.pop(0) if self.coda else None
            scelto = None
            for b in w.buttons():
                if isinstance(voluto, str) and b.text().replace('&', '') == voluto:
                    scelto = b
                elif voluto is not None and not isinstance(voluto, str) and w.standardButton(b) == voluto:
                    scelto = b
            assert voluto is None or scelto is not None, (voluto, [b.text() for b in w.buttons()])
            (scelto or w.defaultButton() or w.escapeButton() or w.buttons()[0]).click()

    def con(self, parola):
        return [t for t in self.testi if parola in t]


@pytest.fixture()
def risposte(tmp_path, monkeypatch):
    monkeypatch.setenv('AREAPLAN_DATI', str(tmp_path / 'dati'))
    from interfaccia.app import crea_app
    crea_app([])
    r = Risposte()
    yield r
    r.timer.stop()


def cartella_pdf(base, nome='pdf', pagine=1):
    c = base / nome
    S.scrivi_pdf(c / 'casa.pdf', pagine=pagine)
    S.scrivi_pdf(c / 'altra.pdf')
    return c


def finestra(tmp_path, cartella, mostra=False):
    from interfaccia.app import Finestra
    w = Finestra(Impostazioni(tmp_path / 'dati' / 'imp.json'))
    w.resize(1400, 900)
    if mostra:
        w.show()
    w.apri(str(cartella))
    if w._th_min:
        w._th_min.wait(30000)
    QApplication.processEvents()
    return w


def elaborata(tmp_path, cartella, mostra=False):
    w = finestra(tmp_path, cartella, mostra)
    w.elabora(w.scelta.selezionate(), automatico=True)
    QApplication.processEvents()
    return w


def clic(r, x, y, mod=Qt.NoModifier):
    r._clic(QPointF(x, y), mod)


def traccia(r, punti_m):
    r.imposta_modo('traccia')
    for p in punti_m:
        clic(r, *S.m2pt(*p))
    r._fine_traccia()
    r.imposta_modo('assegna')


def rettangolo(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def totale(pl):
    return sum(pl.totali().values())


# ---------------------------------------------------------------- elaborazione
def test_esc_durante_l_elaborazione_interrompe_senza_chiudere(tmp_path, risposte, monkeypatch):
    from interfaccia import app as A, lavori
    # Esc si preme quando la prima analisi è già cominciata, anche su un computer lento
    cominciata = threading.Event()
    vera = lavori.E.analizza_pagina

    def analizza(*a, **k):
        cominciata.set()
        return vera(*a, **k)

    monkeypatch.setattr(lavori.E, 'analizza_pagina', analizza)
    c = cartella_pdf(tmp_path)
    for i in range(5):
        S.scrivi_pdf(c / f'p{i}.pdf')
    w = finestra(tmp_path, c)
    visto = {}

    def guarda():
        dlg = next((x for x in QApplication.topLevelWidgets()
                    if isinstance(x, A.FinestraElaborazione) and x.isVisible()), None)
        if dlg is None or not cominciata.is_set():
            QTimer.singleShot(5, guarda)
            return
        if not visto:
            visto['finito'] = dlg.finito
            QTest.keyClick(dlg, Qt.Key_Escape)
            visto['aperta'] = dlg.isVisible()
        if dlg.finito:
            visto['testo'] = dlg.l.text()
            QTest.keyClick(dlg, Qt.Key_Escape)        # finito: ora Esc chiude
            return
        QTimer.singleShot(20, guarda)

    QTimer.singleShot(0, guarda)
    w.elabora(w.scelta.selezionate())
    assert visto['finito'] is False and visto['aperta'] is True
    assert visto['testo'].startswith('Interrotto')
    fatte = [pl for pl in w.progetto.planimetrie if pl.elaborata]
    assert 1 <= len(fatte) < len(w.progetto.planimetrie)
    w.close()


def test_errore_su_una_planimetria_gia_misurata_non_cancella_lo_stato(tmp_path, risposte):
    c = cartella_pdf(tmp_path)
    w = elaborata(tmp_path, c)
    r = w.revisione
    pl = w.progetto.trova('casa.pdf#0')
    r.mostra(pl)
    r.colore = 'c1'
    clic(r, *S.centro_pt('soggiorno'))
    r._conferma(True)
    (c / 'casa.pdf').unlink()
    w.elabora(['casa.pdf#0'], automatico=True)
    assert pl.stato == CONFERMATA and len(pl.zone) == 1
    w.close()


# ---------------------------------------------------------------- vista
def test_pdf_sparito_dopo_il_passaggio_del_mouse(tmp_path, risposte):
    c = cartella_pdf(tmp_path)
    w = elaborata(tmp_path, c, mostra=True)
    r, v = w.revisione, w.revisione.vista
    assert r.pl.file == 'altra.pdf'
    v.adatta()
    QApplication.processEvents()
    QTest.mouseMove(v.viewport(), v.mapFromScene(QPointF(*S.centro_pt('soggiorno'))))
    QApplication.processEvents()
    assert v.evidenziata is not None
    (c / 'casa.pdf').unlink()
    r._cache_pix.clear()
    r.vai(+1)
    QTest.mouseMove(v.viewport(), QPoint(30, 30))
    r.vai(-1)
    r.vai(+1)
    testi = [it.text() for it in v.scena.items() if hasattr(it, 'text')]
    assert any('non si trova più' in t for t in testi), testi
    w.close()


def test_clic_sulla_casella_della_scheda(tmp_path, risposte):
    c = cartella_pdf(tmp_path)
    w = finestra(tmp_path, c, mostra=True)
    lista = w.scelta.lista
    it = lista.item(0)
    prima = it.checkState()
    rect = lista.visualItemRect(it)
    opt = QStyleOptionViewItem()
    opt.rect = rect
    lista.itemDelegate().initStyleOption(opt, lista.indexFromItem(it))
    casella = lista.style().subElementRect(QStyle.SE_ItemViewItemCheckIndicator, opt, lista)
    QTest.mouseClick(lista.viewport(), Qt.LeftButton, Qt.NoModifier, casella.center())
    QApplication.processEvents()
    assert it.checkState() != prima          # prima il clic qui non cambiava niente
    QTest.mouseClick(lista.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())
    QApplication.processEvents()
    assert it.checkState() == prima
    w.close()


def _mouse(v, tipo, pos, bottone, bottoni):
    e = QMouseEvent(tipo, QPointF(pos), QPointF(v.viewport().mapToGlobal(pos)), bottone, bottoni,
                    Qt.NoModifier)
    QApplication.sendEvent(v.viewport(), e)


def test_trascinare_sposta_il_foglio_senza_colorare(tmp_path, risposte):
    c = cartella_pdf(tmp_path)
    w = elaborata(tmp_path, c, mostra=True)
    r, v = w.revisione, w.revisione.vista
    QApplication.processEvents()
    v.scale(3, 3)
    QApplication.processEvents()
    clic_visti = []
    v.clic_scena.connect(lambda p, m: clic_visti.append(p))
    h0, v0 = v.horizontalScrollBar().value(), v.verticalScrollBar().value()
    p0 = v.mapFromScene(QPointF(*S.centro_pt('soggiorno')))
    p1 = p0 - QPoint(120, 90)
    _mouse(v, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    _mouse(v, QEvent.MouseMove, p0 - QPoint(3, 2), Qt.NoButton, Qt.LeftButton)
    _mouse(v, QEvent.MouseMove, p1, Qt.NoButton, Qt.LeftButton)
    _mouse(v, QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)
    assert not clic_visti and not r.pl.zone
    assert (v.horizontalScrollBar().value(), v.verticalScrollBar().value()) != (h0, v0)
    # un clic fermo resta un clic: colora la stanza
    r.colore = 'c1'
    q = v.mapFromScene(QPointF(*S.centro_pt('camera')))
    _mouse(v, QEvent.MouseButtonPress, q, Qt.LeftButton, Qt.LeftButton)
    _mouse(v, QEvent.MouseButtonRelease, q, Qt.LeftButton, Qt.NoButton)
    assert len(clic_visti) == 1 and len(r.pl.zone) == 1
    w.close()


# ---------------------------------------------------------------- planimetria confermata
def test_planimetria_confermata_non_si_modifica(tmp_path, risposte):
    c = cartella_pdf(tmp_path)
    w = elaborata(tmp_path, c)
    r = w.revisione
    pl = r.pl
    r.colore = 'c1'
    clic(r, *S.centro_pt('soggiorno'))
    r._conferma(True)
    QTest.qWait(300)                 # dopo la conferma passa alla successiva
    r.mostra(pl)
    zone = [z.to_dict() for z in pl.zone]
    scala = pl.scala.to_dict()
    clic(r, *S.centro_pt('camera'))
    assert 'Riapri' in r.l_selezione.text()
    r.selezione = [pl.zone[0].id]
    r.cancella()
    r.annulla()
    r.unisci()
    for i in range(r.lista_colori.count()):
        if r.lista_colori.item(i).data(Qt.UserRole) == 'c2':
            r._colore_cliccato(r.lista_colori.item(i))
    r.s_metri.setValue(20)
    r._metri_cambiati()
    r.imposta_modo('traccia')
    assert r.modo == 'assegna'
    assert not any(b.isEnabled() for b in (r.b_traccia, r.b_dividi, r.b_unisci, r.b_cancella, r.b_scala))
    assert [z.to_dict() for z in pl.zone] == zone and pl.scala.to_dict() == scala
    assert pl.stato == CONFERMATA
    # riaperta si modifica di nuovo
    r._conferma(False)
    assert pl.stato == PRONTA
    clic(r, *S.centro_pt('camera'))
    assert len(pl.zone) == 2
    w.close()


# ---------------------------------------------------------------- zone sovrapposte
def test_le_zone_non_si_sovrappongono(tmp_path, risposte):
    c = cartella_pdf(tmp_path)
    w = elaborata(tmp_path, c)
    r = w.revisione
    pl = r.pl
    ppm = pl.pt_per_m
    r.colore = 'c1'
    clic(r, *S.centro_pt('soggiorno'))
    sogg = totale(pl)
    # ricalcata a mano la stessa stanza: niente di nuovo da aggiungere
    risposte.coda.append('Togli dalla nuova la parte già colorata')
    traccia(r, rettangolo(0.3, 0.3, 6.0, 7.7))
    assert risposte.con('copre') and risposte.con('già tutta colorata')
    assert len(pl.zone) == 1 and totale(pl) == pytest.approx(sogg)
    # stanza con i suoi muri: si aggiungono solo i muri
    risposte.coda.append('Togli dalla nuova la parte già colorata')
    traccia(r, rettangolo(0, 0, 6.3, 8.0))
    assert totale(pl) == pytest.approx(6.3 * 8.0, rel=0.01)
    assert pl.area_sovrapposta_m2() < 0.01
    # la nuova zona vince: la parte sotto si toglie dalle zone che c'erano
    r.colore = 'c2'
    risposte.coda.append('Togli la parte dalle zone sotto')
    traccia(r, rettangolo(0.3, 0.3, 3.0, 7.7))
    assert totale(pl) == pytest.approx(6.3 * 8.0, rel=0.01)
    assert pl.totali()['c2'] == pytest.approx(2.7 * 7.4, rel=0.01)
    assert pl.area_sovrapposta_m2() < 0.01
    # Annulla nella domanda: non cambia niente
    prima = [z.to_dict() for z in pl.zone]
    risposte.coda.append('Annulla')
    traccia(r, rettangolo(1, 1, 5, 5))
    assert [z.to_dict() for z in pl.zone] == prima
    # clic su una stanza già in parte colorata: si aggiunge solo la parte libera
    r.colore = 'c3'
    traccia(r, rettangolo(6.3, 0.3, 8.0, 4.0))
    clic(r, *S.centro_pt('camera'))
    assert 'parte libera' in r.l_selezione.text()
    assert pl.totali()['c3'] == pytest.approx(5.4 * 3.7, rel=0.02)
    assert pl.area_sovrapposta_m2() < 0.01
    assert 'contati due volte' not in r.l_totale.text()
    assert ppm == pl.pt_per_m
    w.close()


def test_avviso_se_le_zone_si_sovrappongono(tmp_path, risposte):
    from motore.progetto import Zona
    c = cartella_pdf(tmp_path)
    w = elaborata(tmp_path, c)
    r = w.revisione
    pl = r.pl
    q = [p for p in pl.proposte if p.tipo == 'vano']
    pl.zone += [Zona('c1', q[0].punti), Zona('c1', q[0].punti)]       # come nei salvataggi vecchi
    r.ridisegna()
    assert 'contati due volte' in r.l_totale.text()
    risposte.coda.append(QMessageBox.No)
    r._conferma(True)
    assert pl.stato != CONFERMATA and risposte.con('contati due volte')
    w.close()


# ---------------------------------------------------------------- totali di tutte le planimetrie
def test_totali_di_tutte_le_planimetrie(tmp_path, risposte):
    c = cartella_pdf(tmp_path)
    w = elaborata(tmp_path, c)
    r = w.revisione
    r.colore = 'c1'
    clic(r, *S.centro_pt('soggiorno'))
    a = totale(r.pl)
    r.vai(+1)
    r.colore = 'c1'
    clic(r, *S.centro_pt('camera'))
    b = totale(r.pl)
    testo = r.l_tutte.text()
    assert formato_m2(a + b) in testo and '2 planimetrie con zone' in testo
    w.close()


# ---------------------------------------------------------------- esportazione
def test_cartella_di_esportazione_di_ogni_cartella_di_pdf(tmp_path, risposte):
    from interfaccia.esportazione import FinestraEsporta
    c1 = cartella_pdf(tmp_path, 'uno')
    w1 = elaborata(tmp_path, c1)
    r = w1.revisione
    r.colore = 'c1'
    clic(r, *S.centro_pt('soggiorno'))
    d = FinestraEsporta(w1.progetto, w1.imp, w1)
    assert Path(d.e_cart.text()) == c1.resolve() / 'Misure AreaPlan'
    scelta = tmp_path / 'misure scelte a mano'
    d.e_cart.setText(str(scelta))
    d.aggiorna()
    creati, errori = d.esporta(conferma=False)
    assert creati and not errori and all(Path(f).parent == scelta for f in creati)
    d.close()
    w1.salva()
    w1.close()
    # un'altra cartella di PDF propone la sua cartella, non quella scelta per la prima
    c2 = tmp_path / 'due'
    S.scrivi_pdf(c2 / 'villa.pdf', pagine=2)
    w2 = elaborata(tmp_path, c2)
    d2 = FinestraEsporta(w2.progetto, w2.imp, w2)
    assert Path(d2.e_cart.text()) == c2.resolve() / 'Misure AreaPlan'
    # vuota: niente file e pulsante spento
    d2._seleziona(lambda pl: True)
    d2.e_cart.setText('')
    d2.aggiorna()
    assert not d2.b_ok.isEnabled() and 'cartella' in d2.avviso.text()
    # relativa: vale dentro la cartella dei PDF
    d2.e_cart.setText('misure')
    assert d2.opzioni().cartella == str(c2.resolve() / 'misure')
    d2.close()
    w2.close()
    # riaperta la prima cartella, propone quella scelta a mano
    w3 = finestra(tmp_path, c1)
    d3 = FinestraEsporta(w3.progetto, w3.imp, w3)
    assert Path(d3.e_cart.text()) == scelta
    d3.close()
    w3.close()


def test_esportazione_non_tocca_i_pdf_di_altri(tmp_path, risposte):
    import pikepdf
    from interfaccia.esportazione import FinestraEsporta
    c = cartella_pdf(tmp_path)
    w = elaborata(tmp_path, c)
    r = w.revisione
    r.mostra(w.progetto.trova('casa.pdf#0'))
    r.colore = 'c1'
    clic(r, *S.centro_pt('soggiorno'))
    uscita = tmp_path / 'uscita'
    S.scrivi_pdf(uscita / 'casa_MISURATA.pdf')               # come quello fatto a mano dal papà
    with pikepdf.open(uscita / 'casa_MISURATA.pdf', allow_overwriting_input=True) as p:
        p.docinfo['/Creator'] = 'PDFlib'
        p.save(uscita / 'casa_MISURATA.pdf')
    prima = (uscita / 'casa_MISURATA.pdf').read_bytes()
    d = FinestraEsporta(w.progetto, w.imp, w)
    d.e_cart.setText(str(uscita))
    d._seleziona(lambda pl: pl.file == 'casa.pdf')
    d.aggiorna()
    assert 'non verrà toccato' in d.l_file.text()
    risposte.coda.append(QMessageBox.Yes)                    # crea gli altri file
    risposte.coda.append('OK')
    creati, errori = d.esporta()
    assert (uscita / 'casa_MISURATA.pdf').read_bytes() == prima
    assert risposte.con('non sono stati creati da AreaPlan')
    assert sorted(Path(f).name for f in creati) == ['casa_superfici.xlsx', 'casa_superfici_colori.csv']
    assert len(errori) == 1
    d.close()
    w.close()


# ---------------------------------------------------------------- lavoro ritrovato
def test_cartella_spostata_o_copiata(tmp_path, risposte):
    c = cartella_pdf(tmp_path, 'Pratica Rossi')
    w = elaborata(tmp_path, c)
    r = w.revisione
    pl = w.progetto.trova(r.pl.chiave)
    r.colore = 'c1'
    clic(r, *S.centro_pt('soggiorno'))
    r._conferma(True)
    w.salva()
    w.close()
    # spostata (o chiavetta con un'altra lettera): il lavoro si riprende da solo
    nuova = tmp_path / 'Archivio' / 'Pratica Rossi'
    nuova.parent.mkdir()
    shutil.move(str(c), str(nuova))
    w2 = finestra(tmp_path, nuova)
    assert risposte.con('Ho ritrovato il lavoro')
    ritrovata = w2.progetto.trova(pl.chiave)
    assert ritrovata.stato == CONFERMATA and len(ritrovata.zone) == 1
    assert w2.progetto.cartella == nuova.resolve()
    w2.close()
    # copiata: la vecchia esiste ancora, si chiede
    copia = tmp_path / 'Copia'
    shutil.copytree(nuova, copia)
    risposte.coda.append(QMessageBox.Yes)
    w3 = finestra(tmp_path, copia)
    assert risposte.con('già stati misurati')
    assert len(w3.progetto.trova(pl.chiave).zone) == 1
    w3.close()
    # se si risponde di no si parte da capo
    altra = tmp_path / 'Altra copia'
    shutil.copytree(nuova, altra)
    risposte.coda.append(QMessageBox.No)
    w4 = finestra(tmp_path, altra)
    assert not w4.progetto.trova(pl.chiave).elaborata
    w4.close()


# ---------------------------------------------------------------- colori ed errori
def test_colore_usato_in_un_altra_cartella_non_si_toglie(tmp_path, risposte):
    from interfaccia.colori import FinestraColori
    from motore.progetto import zone_per_colore_altrove
    c = cartella_pdf(tmp_path)
    w = elaborata(tmp_path, c)
    r = w.revisione
    r.colore = 'c8'
    clic(r, *S.centro_pt('soggiorno'))
    w.salva()
    w.close()
    c2 = tmp_path / 'vuota'
    S.scrivi_pdf(c2 / 'nuova.pdf', pagine=2)
    w2 = finestra(tmp_path, c2)
    altrove = zone_per_colore_altrove(escludi=w2.progetto.percorso)
    assert altrove['c8'] == [('pdf', 1)]
    d = FinestraColori(w2.imp, {}, w2, altrove=altrove)
    d.t.setCurrentCell(7, 1)
    d.togli()
    assert len(d.colori) == 8 and risposte.con('altre cartelle')
    d.t.setCurrentCell(6, 1)
    d.togli()
    assert len(d.colori) == 7
    d.close()
    w2.close()


def test_errore_imprevisto_salva_e_avvisa_una_volta(tmp_path, risposte):
    from interfaccia.app import gestore_errori
    c = cartella_pdf(tmp_path)
    w = finestra(tmp_path, c)
    salvati = []
    originale = w.salva
    w.salva = lambda: (salvati.append(1), originale())[1]
    gestore = gestore_errori(lambda: w)
    for _ in range(3):
        try:
            raise ZeroDivisionError('prova')
        except ZeroDivisionError:
            gestore(*sys.exc_info())
    assert len(salvati) == 3
    avvisi = risposte.con('errore imprevisto')
    assert len(avvisi) == 1 and 'è stato salvato' in avvisi[0]
    w.close()


def test_istruzioni_e_versione(tmp_path, risposte):
    from interfaccia.app import FinestraIstruzioni
    from interfaccia import info
    d = FinestraIstruzioni()
    testo = d.findChild(QTextBrowser).toPlainText()
    assert 'Riapri' in testo and 'Esporta' in testo
    assert info.VERSIONE in info.descrizione()
    d.close()
    t = (RAD / 'versione.txt').read_text(encoding='utf-8')
    assert f"StringStruct('FileVersion', '{info.VERSIONE}')" in t
    assert f"filevers=({', '.join(info.VERSIONE.split('.'))}, 0)" in t


def test_planimetria_elaborata_con_una_versione_vecchia_si_aggiorna_da_sola(tmp_path, risposte):
    """I contorni salvati da una versione precedente si rifanno aprendo la planimetria; le zone
    già fatte non cambiano, e una planimetria confermata resta com'è."""
    from motore import elabora as E, progetto as M
    c = cartella_pdf(tmp_path)
    w = finestra(tmp_path, c)
    w.elabora(w.scelta.selezionate(), automatico=True)
    pl = w.progetto.planimetrie[0]
    assert pl.motore == E.VERSIONE_MOTORE
    buone = [p.to_dict() for p in pl.proposte]
    pl.zone.append(M.Zona(w.revisione.colore, list(pl.proposte[0].punti)))
    zone = [z.to_dict() for z in pl.zone]
    pl.motore, pl.proposte = 0, pl.proposte[:1]
    w.revisione.mostra(pl)
    assert len(pl.proposte) == len(buone) and pl.motore == E.VERSIONE_MOTORE
    assert [z.to_dict() for z in pl.zone] == zone
    pl.stato, pl.motore, pl.proposte = M.CONFERMATA, 0, pl.proposte[:1]
    w.revisione.mostra(pl)
    assert len(pl.proposte) == 1
    d = M.Planimetria.from_dict(pl.to_dict())
    assert d.scritte == pl.scritte and d.motore == 0
    w.close()
