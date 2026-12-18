import math
import sys
from pathlib import Path

import pytest

RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))
sys.path.insert(0, str(RAD / 'test'))

from motore import elabora as E, geometria as G, pdf as P  # noqa: E402
from strumenti import sintetico as S  # noqa: E402

CAMPIONI = RAD / 'campioni'


@pytest.fixture(scope='module')
def pdf_prova(tmp_path_factory):
    return S.scrivi_pdf(tmp_path_factory.mktemp('pdf') / 'prova.pdf')


@pytest.fixture(scope='module')
def risultato(pdf_prova):
    return E.analizza_pagina(pdf_prova, 0)


def proposta_in(r, nome):
    x, y = S.centro_pt(nome)
    for p in r.proposte:
        if G.contiene(p.punti, x, y):
            return p
    return None


# ------------------------------------------------------------ scala
def test_scala_letta_dal_pdf(risultato):
    s = risultato.scala
    assert s is not None and s.fonte == 'pdf'
    assert s.metri == 10
    assert abs(s.pt_per_m / S.PT_PER_M - 1) < 0.002
    assert P.scala_comune(s.rapporto) == 200
    assert risultato.stato == E.PRONTA, risultato.motivi


def test_scala_mancante_da_controllare(tmp_path):
    f = S.scrivi_pdf(tmp_path / 'senza_scala.pdf', con_scala=False)
    r = E.analizza_pagina(f, 0)
    assert r.scala is None
    assert r.stato == E.DA_CONTROLLARE
    assert any('due clic' in m for m in r.motivi)
    assert r.proposte, 'i vani vanno proposti anche senza scala'


def test_scala_manuale():
    s = P.Scala(0, 0, 0, 141.73, 10, 'manuale')
    assert abs(s.rapporto - 200) < 0.1


# ------------------------------------------------------------ vani
@pytest.mark.parametrize('nome', ['soggiorno', 'camera', 'bagno'])
def test_stanze_trovate(risultato, nome):
    p = proposta_in(risultato, nome)
    assert p is not None and p.tipo == 'vano'
    a = G.area_m2(p.punti, risultato.scala.pt_per_m)
    assert abs(a / S.area_attesa(nome) - 1) < 0.03, (nome, a)


def test_scala_interna_e_un_vano(risultato):
    p = proposta_in(risultato, 'scala')
    assert p is not None and p.tipo == 'scala'
    a = G.area_m2(p.punti, risultato.scala.pt_per_m)
    assert abs(a / S.area_attesa('scala') - 1) < 0.06, a


def test_vano_piccolo_non_scartato(risultato):
    p = proposta_in(risultato, 'cavedio')
    assert p is not None and p.tipo == 'piccolo'
    assert abs(G.area_m2(p.punti, risultato.scala.pt_per_m) - 0.49) < 0.06


def test_niente_intestazione_ne_esterno(risultato):
    s = risultato.scala.pt_per_m
    for p in risultato.proposte:
        assert G.area_m2(p.punti, s) < 100, 'esterno proposto come vano'
        x, y = G.punto_etichetta(p.punti)
        assert y > 380 / P.K, 'cella dell\'intestazione proposta come vano'


def test_cortile_segnalato(risultato):
    x, y = S.m2pt(4, 11)
    cort = [p for p in risultato.proposte if G.contiene(p.punti, x, y)]
    assert len(cort) == 1 and cort[0].tipo == 'cortile'


def test_file_non_pdf(tmp_path):
    f = tmp_path / 'rotto.pdf'
    f.write_bytes(b'non sono un pdf')
    with pytest.raises(P.ErrorePDF):
        E.analizza_pagina(f, 0)


def test_pdf_originale_non_modificato(pdf_prova):
    import hashlib
    prima = hashlib.sha256(Path(pdf_prova).read_bytes()).hexdigest()
    E.analizza_pagina(pdf_prova, 0)
    assert hashlib.sha256(Path(pdf_prova).read_bytes()).hexdigest() == prima


# ------------------------------------------------------------ geometria
def quadrato(x, y, l):
    return [(x, y), (x + l, y), (x + l, y + l), (x, y + l)]


def test_area_e_unione_con_muro():
    ppm = 10.0                                    # 10 punti = 1 m
    a, b = quadrato(0, 0, 40), [(43, 0), (83, 0), (83, 40), (43, 40)]   # muro 0.3 m
    assert G.area_m2(a, ppm) == pytest.approx(16)
    u = G.unisci([a, b], ppm, 0.55)
    assert len(u) == 1
    assert G.area_m2(u[0], ppm) == pytest.approx(16 + 16 + 0.3 * 4, rel=1e-3)
    lontani = G.unisci([a, quadrato(100, 0, 40)], ppm, 0.55)
    assert len(lontani) == 2


def test_dividi():
    parti = G.dividi(quadrato(0, 0, 10), [(5, -1), (5, 11)])
    assert len(parti) == 2
    assert sorted(round(G.area_anello(p), 6) for p in parti) == [50, 50]


def test_buco_a_serratura():
    g = G.Polygon(quadrato(0, 0, 10), [quadrato(3, 3, 2)])
    anelli = G.a_anelli(g)
    assert len(anelli) == 1
    assert G.area_anello(anelli[0]) == pytest.approx(96)
    assert G.a_geometria(anelli[0]).area == pytest.approx(96)


def test_maschera_area_esatta():
    import numpy as np
    m = np.zeros((50, 60), np.uint8)
    m[10:30, 5:45] = 1
    m[15:20, 20:25] = 0                               # buco grande, non riempito
    anelli = G.maschera_a_anelli(m, 0, 0, 1.0, semplifica_px=0)
    assert len(anelli) == 1
    assert G.area_anello(anelli[0]) == pytest.approx(m.sum(), abs=1.5)
    xs = [p[0] for p in anelli[0]]
    assert min(xs) == pytest.approx(5) and max(xs) == pytest.approx(45)


# ------------------------------------------------------------ campioni veri (solo in locale)
@pytest.mark.skipif(not (CAMPIONI / '16a-10-2142-4.pdf').exists(), reason='campioni non presenti')
def test_confronto_con_le_zone_del_papa():
    import confronto
    righe, ok = confronto.confronta(stampa=False)
    assert len(righe) == 14
    assert ok == 14, 'una zona è uscita dal 5%'
    assert min(iou for _, _, iou, _ in righe) >= 0.9


@pytest.mark.skipif(not (CAMPIONI / '51-287-10.pdf').exists(), reason='campioni non presenti')
def test_campione_51():
    r = E.analizza_pagina(CAMPIONI / '51-287-10.pdf', 0)
    assert P.scala_comune(r.scala.rapporto) == 200
    s = r.scala.pt_per_m
    aree = sorted(G.area_m2(p.punti, s) for p in r.proposte if p.tipo == 'vano')
    assert max(aree) == pytest.approx(200.5, abs=2)       # negozio
    assert all(a < 300 for a in aree)                     # niente esterno
    tipi = {p.tipo for p in r.proposte}
    assert 'scala' not in tipi                             # la rosa dei venti non è una scala


@pytest.mark.parametrize('rot', [90, 180, 270])
def test_pagina_ruotata(tmp_path, pdf_prova, rot):
    import pikepdf
    f = tmp_path / f'rot{rot}.pdf'
    with pikepdf.open(pdf_prova) as p:
        p.pages[0].obj.Rotate = rot
        p.save(f)
    r = E.analizza_pagina(f, 0)
    assert r.scala is not None and P.scala_comune(r.scala.rapporto) == 200
    W, H = r.larghezza, r.altezza
    s = r.scala.pt_per_m
    # il centro del soggiorno, ruotato come la pagina
    x, y = S.centro_pt('soggiorno')
    cx, cy = {90: (S.H_PT - y, x), 180: (S.W_PT - x, S.H_PT - y), 270: (y, S.W_PT - x)}[rot]
    sogg = [p for p in r.proposte if G.contiene(p.punti, cx, cy)]
    assert len(sogg) == 1
    assert abs(G.area_m2(sogg[0].punti, s) / S.area_attesa('soggiorno') - 1) < 0.03


@pytest.mark.parametrize('rot', [0, 90, 180, 270])
@pytest.mark.parametrize('ritaglio', [False, True])
def test_punti_della_scala_sulle_tacche(tmp_path, pdf_prova, rot, ritaglio):
    """Anche con la pagina ritagliata (CropBox) o ruotata i due punti della scala cadono sulle
    tacche, nella posizione in cui le mostra un lettore PDF (pdfium)."""
    import ctypes
    import pikepdf
    import pypdfium2 as pdfium
    import pypdfium2.raw as R
    f = tmp_path / f'r{rot}_{ritaglio}.pdf'
    with pikepdf.open(pdf_prova) as p:
        pg = p.pages[0].obj
        if ritaglio:
            pg.CropBox = [25, 40, S.W_PT - 15, S.H_PT - 30]
        if rot:
            pg.Rotate = rot
        p.save(f)
    sc, motivo = P.leggi_scala(f, 0)
    assert sc is not None, motivo
    # le tacche del PDF sintetico, nello spazio del PDF (origine in basso a sinistra)
    tacche = [(560.0, S.H_PT - 200.0), (560.0, S.H_PT - 200.0 - 10 * S.PT_PER_M)]
    doc = pdfium.PdfDocument(str(f))
    page = doc[0]
    w, h = page.get_size()
    attesi = []
    for x, y in tacche:
        dx, dy = ctypes.c_int(), ctypes.c_int()
        R.FPDF_PageToDevice(page.raw, 0, 0, round(w * 100), round(h * 100), 0, x, y,
                            ctypes.byref(dx), ctypes.byref(dy))
        attesi.append((dx.value / 100, dy.value / 100))
    page.close()
    doc.close()
    trovati = [(sc.x1, sc.y1), (sc.x2, sc.y2)]
    for a in attesi:
        assert min(math.dist(a, t) for t in trovati) < 0.05, (attesi, trovati)
    assert P.scala_comune(sc.rapporto) == 200
