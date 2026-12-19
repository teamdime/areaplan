"""Strumenti della revisione aggiunti con le note del papà: clic dentro qualsiasi stanza,
linee limite, squadra, selezione con il riquadro, destinazioni delle zone."""
import math
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))
sys.path.insert(0, str(RAD / 'test'))
pytest.importorskip('PySide6.QtWidgets')

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402

from strumenti import sintetico as S  # noqa: E402
from test_correzioni import risposte, elaborata, clic, totale  # noqa: E402,F401


def _aperte(tmp_path):
    c = tmp_path / 'pdf'
    S.scrivi_pdf(c / 'casa.pdf', porte_aperte=True)
    w = elaborata(tmp_path, c)
    r = w.revisione
    r.colore = r.imp.colori[0].id
    return w, r


def test_clic_dentro_una_stanza_non_proposta(tmp_path, risposte):
    w, r = _aperte(tmp_path)
    r.pl.proposte = []                  # nessuna stanza tratteggiata: si misura dal clic
    clic(r, *S.centro_pt('camera'))
    assert len(r.pl.zone) == 1
    a = r.pl.zone[0].area_m2(r.pl.pt_per_m)
    assert abs(a / S.area_attesa('camera') - 1) < 0.03, a


def test_clic_fuori_dall_edificio_spiega_cosa_fare(tmp_path, risposte):
    w, r = _aperte(tmp_path)
    clic(r, 20, 600)
    assert not r.pl.zone
    assert 'Limite' in r.l_selezione.text()


def test_limite_divide_la_stanza_e_si_annulla(tmp_path, risposte):
    w, r = _aperte(tmp_path)
    prima = [p.punti for p in r.pl.proposte]
    sx, sy = S.centro_pt('soggiorno')
    x0, _ = S.m2pt(0, 0)
    r.imposta_modo('limite')
    clic(r, x0 - 5, sy)
    clic(r, sx + 200, sy)
    r._fine_limite()
    assert len(r.pl.limiti) == 1 and [p.punti for p in r.pl.proposte] != prima
    r.imposta_modo('assegna')
    clic(r, sx, sy - 30)
    a = r.pl.zone[0].area_m2(r.pl.pt_per_m)
    assert 0.3 < a / S.area_attesa('soggiorno') < 0.7, a
    r.annulla()                          # toglie la zona
    r.annulla()                          # toglie il limite
    assert not r.pl.limiti and [p.punti for p in r.pl.proposte] == prima


def test_tasto_destro_toglie_il_limite(tmp_path, risposte):
    w, r = _aperte(tmp_path)
    sx, sy = S.centro_pt('soggiorno')
    r.imposta_modo('limite')
    clic(r, sx - 40, sy)
    clic(r, sx + 40, sy)
    r._fine_limite()
    r._clic_destro(QPointF(sx, sy))
    assert not r.pl.limiti


def test_squadra_angoli_retti(tmp_path, risposte):
    w, r = _aperte(tmp_path)
    r.b_squadra.setChecked(True)
    r.imposta_modo('traccia')
    for p in ((1, 1), (5.2, 1.15), (5.1, 4), (0.9, 4.2)):      # punti un po' storti
        clic(r, *S.m2pt(*p))
    r._fine_traccia()
    z = r.pl.zone[-1].punti
    for i in range(len(z)):
        a, b, c = z[i - 1], z[i], z[(i + 1) % len(z)]
        u = (a[0] - b[0], a[1] - b[1])
        v = (c[0] - b[0], c[1] - b[1])
        cos = (u[0] * v[0] + u[1] * v[1]) / (math.hypot(*u) * math.hypot(*v))
        assert abs(cos) < 0.01, z


def test_lunghezza_del_lato_mentre_si_traccia(tmp_path, risposte):
    w, r = _aperte(tmp_path)
    r.imposta_modo('traccia')
    clic(r, *S.m2pt(1, 1))
    r._movimento(QPointF(*S.m2pt(4, 1)))
    assert r.l_selezione.text() == 'Lato: 3,00 m'


def test_selezione_con_il_riquadro(tmp_path, risposte):
    w, r = _aperte(tmp_path)
    for n in ('soggiorno', 'camera', 'bagno'):
        clic(r, *S.centro_pt(n))
    assert len(r.pl.zone) == 3
    r.imposta_modo('seleziona')
    assert r.vista.modo_rettangolo
    r._rettangolo(QRectF(0, 0, 2000, 2000), Qt.NoModifier)
    assert len(r.selezione) == 3
    clic(r, *S.centro_pt('bagno'))       # un clic toglie la zona dalla selezione
    assert len(r.selezione) == 2
    r.cancella()
    assert len(r.pl.zone) == 1


def test_destinazione_dalle_scritte_e_modificabile(tmp_path, risposte):
    c = tmp_path / 'pdf'
    S.scrivi_pdf_vettoriale(c / 'cad.pdf')
    w = elaborata(tmp_path, c)
    r = w.revisione
    r.colore = r.imp.colori[0].id
    clic(r, *S.centro_vett_pt('camera'))
    z = r.pl.zone[0]
    assert z.nome == 'Camera'
    clic(r, *S.centro_vett_pt('camera'))           # selezionata: il nome si può cambiare
    assert r.e_nome.isVisibleTo(r) and r.e_nome.text() == 'Camera'
    r.e_nome.setText('Camera matrimoniale')
    r._nome_cambiato()
    assert z.nome == 'Camera matrimoniale'
    r.annulla()
    assert r.pl.zone[0].nome == 'Camera'
