"""Prova dell'interfaccia senza finestre visibili, sulla planimetria sintetica."""
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))
sys.path.insert(0, str(RAD / 'test'))

QtWidgets = pytest.importorskip('PySide6.QtWidgets')
from PySide6.QtCore import QPointF, Qt  # noqa: E402

from strumenti import sintetico as S  # noqa: E402
from motore import geometria as G  # noqa: E402
from motore.progetto import Impostazioni, CONFERMATA  # noqa: E402


@pytest.fixture()
def finestra(tmp_path, monkeypatch):
    monkeypatch.setenv('AREAPLAN_DATI', str(tmp_path / 'dati'))
    from interfaccia.app import crea_app, Finestra
    crea_app([])
    cart = tmp_path / 'pdf'
    S.scrivi_pdf(cart / 'casa.pdf')
    S.scrivi_pdf(cart / 'due_pagine.pdf', pagine=2)
    (cart / 'rotto.pdf').write_bytes(b'%PDF-1.4 rotto')
    S.scrivi_pdf(cart / 'casa_MISURATA.pdf')          # risultato: va ignorato
    w = Finestra(Impostazioni(tmp_path / 'dati' / 'imp.json'))
    w.apri(str(cart))
    yield w
    w.close()


def clic(r, x, y, mod=Qt.NoModifier):
    r._clic(QPointF(x, y), mod)


def colore(r, hx):
    for i in range(r.lista_colori.count()):
        it = r.lista_colori.item(i)
        if r.imp.colore(it.data(Qt.UserRole)).hex == hx:
            r._colore_cliccato(it)
            return
    raise AssertionError(hx)


def test_flusso_completo(finestra, tmp_path):
    w = finestra
    chiavi = [pl.chiave for pl in w.progetto.planimetrie]
    assert chiavi == ['casa.pdf#0', 'due_pagine.pdf#0', 'due_pagine.pdf#1', 'rotto.pdf#0']
    assert w.progetto.trova('rotto.pdf#0').stato == 'Errore'
    w.elabora(w.scelta.selezionate(), automatico=True)
    assert all(pl.elaborata for pl in w.progetto.planimetrie)
    r = w.revisione
    assert r.pl.chiave == 'casa.pdf#0'
    ppm = r.pl.pt_per_m

    # clic sulle stanze: diventano zone del colore scelto
    colore(r, '#FFAD5B')
    clic(r, *S.centro_pt('soggiorno'))
    clic(r, *S.centro_pt('camera'))
    assert len(r.pl.zone) == 2
    assert r.pl.totali()['c1'] == pytest.approx(S.area_attesa('soggiorno') + S.area_attesa('camera'), rel=0.03)

    # unione con il muro interno (0,3 m x 3,7 m)
    clic(r, *S.centro_pt('soggiorno'))
    clic(r, *S.centro_pt('camera'), Qt.ControlModifier)
    assert len(r.selezione) == 2
    r.unisci()
    assert len(r.pl.zone) == 1
    unita = r.pl.zone[0].area_m2(ppm)
    assert unita > S.area_attesa('soggiorno') + S.area_attesa('camera') + 0.8

    # annulla / ripeti
    r.annulla()
    assert len(r.pl.zone) == 2
    r.ripeti()
    assert len(r.pl.zone) == 1 and r.pl.zone[0].area_m2(ppm) == pytest.approx(unita)

    # cambio colore della zona selezionata
    r.selezione = [r.pl.zone[0].id]
    colore(r, '#7B7BC0')
    assert r.pl.zone[0].colore == 'c3'

    # vertici: aggiungi con doppio clic su un lato, sposta, togli con il tasto destro
    z = r.pl.zone[0]
    r.selezione = [z.id]
    r.ridisegna()
    n = len(z.punti)
    a, b = z.punti[0], z.punti[1]
    r._doppio_clic(QPointF((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
    assert len(z.punti) == n + 1
    prima = z.area_m2(ppm)
    r._vertice_spostato(1, QPointF(z.punti[1][0], z.punti[1][1] - 10))
    r._vertice_rilasciato()
    assert z.area_m2(ppm) != pytest.approx(prima)
    r._clic_destro(QPointF(*z.punti[1]))
    assert len(z.punti) == n
    assert z.area_m2(ppm) == pytest.approx(prima, rel=1e-6)

    # dividi
    r.imposta_modo('dividi')
    clic(r, *S.m2pt(3, -1))
    clic(r, *S.m2pt(3, 9))
    r._fine_divisione()
    assert len(r.pl.zone) == 2
    assert sum(q.area_m2(ppm) for q in r.pl.zone) == pytest.approx(prima, rel=1e-4)

    # traccia a mano (chiusura con clic sul primo punto)
    r.selezione = []
    colore(r, '#FF0000')
    r.imposta_modo('traccia')
    for p in [(0, 9), (8, 9), (8, 13), (0, 13)]:
        clic(r, *S.m2pt(*p))
    clic(r, *S.m2pt(0, 9))
    rosse = [q for q in r.pl.zone if q.colore == 'c2']
    assert len(rosse) == 1 and rosse[0].area_m2(ppm) == pytest.approx(32, rel=1e-3)

    # cancella
    r.imposta_modo('assegna')
    r.selezione = [rosse[0].id]
    r.cancella()
    assert not [q for q in r.pl.zone if q.colore == 'c2']

    # scala interna e vano piccolo sono cliccabili
    colore(r, '#32CD32')
    clic(r, *S.centro_pt('scala'))
    clic(r, *S.centro_pt('cavedio'))
    verdi = [q.area_m2(ppm) for q in r.pl.zone if q.colore == 'c4']
    assert len(verdi) == 2 and min(verdi) < 1

    # trascinare un punto della scala cambia le superfici
    tot = sum(r.pl.totali().values())
    r._scala_spostata(1, QPointF(r.pl.scala.x2, r.pl.scala.y1 + (r.pl.scala.y2 - r.pl.scala.y1) * 2))
    r._scala_rilasciata()
    assert sum(r.pl.totali().values()) == pytest.approx(tot / 4, rel=1e-3)
    r.annulla()
    assert sum(r.pl.totali().values()) == pytest.approx(tot, rel=1e-6)

    # conferma e ripresa del lavoro dopo la chiusura
    r._conferma(True)
    assert r.pl.stato == CONFERMATA

    # esportazione dalla finestra (file unico, tutti i formati)
    from interfaccia.esportazione import FinestraEsporta
    d = FinestraEsporta(w.progetto, w.imp, w)
    d.e_cart.setText(str(tmp_path / 'uscita'))
    d.r_unico.setChecked(True)
    d.aggiorna()
    assert not d.avviso.isVisible() or 'non' not in d.avviso.text()
    creati, errori = d.esporta(conferma=False)
    assert not errori and sorted(p.suffix for p in creati) == ['.csv', '.pdf', '.xlsx']
    assert all(p.stat().st_size > 0 for p in creati)
    d.close()
    zone = len(r.pl.zone)
    w.close()
    from interfaccia.app import Finestra
    w2 = Finestra(Impostazioni(tmp_path / 'dati' / 'imp.json'))
    w2.riprendi()
    pl = w2.progetto.trova('casa.pdf#0')
    assert pl.stato == CONFERMATA and len(pl.zone) == zone
    w2.close()


def test_tema_chiaro_anche_con_windows_scuro(finestra):
    """Con il tema scuro di Windows i pulsanti restavano bianchi con il testo bianco."""
    from PySide6.QtGui import QPalette, QColor
    from PySide6.QtWidgets import QApplication, QPushButton
    from interfaccia import stile as ST
    app = QApplication.instance()
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    scuro = QPalette()
    for ruolo in (QPalette.Window, QPalette.Base, QPalette.Button):
        scuro.setColor(ruolo, QColor('#202020'))
    for ruolo in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        scuro.setColor(ruolo, QColor('#ffffff'))
    app.setPalette(scuro)
    ST.applica_tema(app)
    pal = app.palette()
    assert pal.color(QPalette.ButtonText).lightness() < 80
    assert pal.color(QPalette.Window).lightness() > 200
    assert pal.color(QPalette.Base).lightness() > 240
    # un pulsante disegnato davvero: il testo deve essere scuro sul fondo chiaro
    b = QPushButton('Seleziona tutto')
    b.resize(220, 44)
    img = b.grab().toImage()
    luce = sorted(img.pixelColor(x, y).lightness() for x in range(10, 210) for y in range(8, 36))
    assert luce[-1] > 230 and luce[0] < 90, (luce[0], luce[-1])
