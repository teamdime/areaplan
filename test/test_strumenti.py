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


# ---------------------------------------------------------------- togliere le stanze non colorate
def _voce(r, x, y, testo):
    m = r.menu_in(x, y)
    return next((a for a in m.actions() if testo in a.text()), None) if m else None


def test_tasto_destro_toglie_una_stanza_e_resta_tolta(tmp_path, risposte):
    from motore import progetto as M
    w, r = _aperte(tmp_path)
    clic(r, *S.centro_pt('soggiorno'))
    tot, n = totale(r.pl), len(r.visibili())
    c = S.centro_pt('camera')
    _voce(r, *c, 'Togli questa stanza').trigger()
    assert len(r.visibili()) == n - 1 and r.indice_proposta_in(*c) is None
    assert len(r.vista.item_proposte) == n - 1               # non si vede più sul disegno
    assert len(r.pl.zone) == 1 and totale(r.pl) == tot        # le zone colorate non cambiano
    assert 'Rimetti' in r.l_selezione.text()
    # salvata, riaperta e perfino rielaborata: resta tolta
    pl = M.Planimetria.from_dict(r.pl.to_dict())
    assert pl.proposte_tolte() == r.pl.proposte_tolte() and len(pl.tolte) == 1
    r._ricalcola_proposte()
    assert r.indice_proposta_in(*c) is None
    # un clic con il colore la misura lo stesso
    clic(r, *c)
    assert len(r.pl.zone) == 2
    assert abs(r.pl.zone[1].area_m2(r.pl.pt_per_m) / S.area_attesa('camera') - 1) < 0.03


def test_annulla_e_rimetti_le_stanze_tolte(tmp_path, risposte):
    w, r = _aperte(tmp_path)
    c, n = S.centro_pt('camera'), len(r.visibili())
    _voce(r, *c, 'Togli questa stanza').trigger()
    r.annulla()
    assert len(r.visibili()) == n and not r.pl.tolte
    r.ripeti()
    assert len(r.visibili()) == n - 1
    r.l_selezione.linkActivated.emit('rimetti')
    assert len(r.visibili()) == n and r.l_selezione.text() == ''


def test_togli_tutte_lascia_le_zone_colorate(tmp_path, risposte):
    w, r = _aperte(tmp_path)
    clic(r, *S.centro_pt('soggiorno'))
    _voce(r, *S.centro_pt('camera'), 'Togli tutte').trigger()
    assert r.visibili() == [] and len(r.pl.zone) == 1
    r.selezione = [r.pl.zone[0].id]
    r.cancella()                                    # la zona cancellata torna stanza tratteggiata
    assert not r.pl.zone and len(r.visibili()) == 1


def test_seleziona_e_canc_toglie_le_stanze_non_colorate(tmp_path, risposte):
    w, r = _aperte(tmp_path)
    clic(r, *S.centro_pt('soggiorno'))
    n = len(r.visibili())
    r.imposta_modo('seleziona')
    assert not r.b_cancella.isEnabled()
    clic(r, *S.centro_pt('camera'))
    clic(r, *S.centro_pt('bagno'))
    assert len(r.sel_proposte) == 2 and r.b_cancella.isEnabled()
    assert '2 stanze non colorate' in r.l_selezione.text()
    clic(r, *S.centro_pt('bagno'))                  # secondo clic: fuori dalla selezione
    r._tasto(Qt.Key_Delete)
    assert len(r.visibili()) == n - 1 and len(r.pl.zone) == 1
    x, y = S.centro_pt('bagno')
    r._rettangolo(QRectF(x - 1, y - 1, 2, 2), Qt.NoModifier)
    assert r.sel_proposte == []                     # riquadro minuscolo: la stanza non è compresa
    r._rettangolo(QRectF(0, 0, 2000, 2000), Qt.NoModifier)
    assert len(r.selezione) == 1 and len(r.sel_proposte) == n - 1
    r._tasto(Qt.Key_Escape)
    assert r.sel_proposte == [] and len(r.pl.zone) == 1


def test_confermata_non_si_tolgono_stanze(tmp_path, risposte):
    from motore.progetto import CONFERMATA
    w, r = _aperte(tmp_path)
    r.pl.stato = CONFERMATA
    assert r.menu_in(*S.centro_pt('camera')) is None
    r.sel_proposte = [0]
    r.cancella()
    assert not r.pl.tolte


def test_il_tasto_destro_sul_vertice_toglie_ancora_il_punto(tmp_path, risposte, monkeypatch):
    w, r = _aperte(tmp_path)
    aperti = []
    monkeypatch.setattr(r, '_apri_menu', lambda x, y: aperti.append((x, y)))
    c = S.centro_pt('soggiorno')
    clic(r, *c)
    clic(r, *c)
    z = r.pl.zone[0]
    n = len(z.punti)
    assert n > 3
    r._clic_destro(QPointF(*z.punti[0]))
    assert len(r.pl.zone[0].punti) == n - 1 and not aperti
    r._clic_destro(QPointF(*c))
    assert aperti == [c]


# ---------------------------------------------------------------- colorare tutte le stanze insieme
def _con_area_aperta(r):
    """Aggiunge un terreno (area aperta) alle stanze trovate."""
    from motore.elabora import Proposta
    r.pl.proposte.append(Proposta([(20, 20), (80, 20), (80, 60), (20, 60)], 'cortile'))
    r.ridisegna(tutto=True)


def test_colora_tutte_le_stanze_con_un_clic_e_un_solo_annulla(tmp_path, risposte):
    w, r = _aperte(tmp_path)
    _con_area_aperta(r)
    clic(r, *S.centro_pt('soggiorno'))                       # già colorata: non cambia
    prima = r.pl.zone[0]
    r.colore = r.imp.colori[3].id
    n = len(r.visibili())
    aperte = [i for i in r.visibili() if r.pl.proposte[i].tipo == 'cortile']
    assert len(aperte) == 2                                  # il cortile del disegno e il terreno
    assert r.b_colora.isEnabled() and f'({n - 2})' in r.b_colora.text()
    r.b_colora.click()
    assert r.pl.zone[0] is prima and prima.colore == r.imp.colori[0].id
    assert len(r.pl.zone) == n - 1 and {z.colore for z in r.pl.zone[1:]} == {r.imp.colori[3].id}
    assert r.pl.area_sovrapposta_m2() < 0.05                 # niente è contato due volte
    # restano solo le aree aperte, e il messaggio lo dice
    assert r.visibili() == aperte
    assert '2 aree aperte' in r.l_selezione.text() and not r.b_colora.isEnabled()
    r.annulla()
    assert len(r.pl.zone) == 1 and len(r.visibili()) == n and r.b_colora.isEnabled()
    r.ripeti()
    assert len(r.pl.zone) == n - 1


def test_colora_tutte_da_le_stesse_misure_dei_clic(tmp_path, risposte):
    w, r = _aperte(tmp_path)
    for nome in ('soggiorno', 'camera', 'bagno'):
        clic(r, *S.centro_pt(nome))
    clic_m2 = sorted(round(z.area_m2(r.pl.pt_per_m), 3) for z in r.pl.zone)
    r.annulla(), r.annulla(), r.annulla()
    r.b_colora.click()
    tutte = [round(z.area_m2(r.pl.pt_per_m), 3) for z in r.pl.zone]
    assert all(a in tutte for a in clic_m2)


def test_colora_solo_le_stanze_selezionate_e_non_quelle_tolte(tmp_path, risposte):
    w, r = _aperte(tmp_path)
    _con_area_aperta(r)
    r.imposta_modo('seleziona')
    clic(r, *S.centro_pt('camera'))
    clic(r, 50, 40)                                          # l'area aperta, se scelta apposta, vale
    assert 'selezionate (2)' in r.b_colora.text()
    r.b_colora.click()
    assert sorted(z.origine for z in r.pl.zone) == ['cortile', 'vano'] and r.sel_proposte == []
    _voce(r, *S.centro_pt('bagno'), 'Togli questa stanza').trigger()
    r.b_colora.click()
    assert r.zona_in(*S.centro_pt('bagno')) is None and r.zona_in(*S.centro_pt('soggiorno'))


def test_confermata_non_si_colora(tmp_path, risposte):
    from motore.progetto import CONFERMATA
    w, r = _aperte(tmp_path)
    r.pl.stato = CONFERMATA
    r.ridisegna(tutto=True)
    assert not r.b_colora.isEnabled()
    r.colora_tutte()
    assert not r.pl.zone


def test_colora_tutte_tiene_le_destinazioni_lette(tmp_path, risposte):
    c = tmp_path / 'pdf'
    S.scrivi_pdf_vettoriale(c / 'cad.pdf')
    r = elaborata(tmp_path, c).revisione
    r.colore = r.imp.colori[0].id
    r.b_colora.click()
    assert r.zona_in(*S.centro_vett_pt('camera')).nome == 'Camera'
