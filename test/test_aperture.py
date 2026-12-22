"""Porte aperte, PDF vettoriali (anche ruotati), simbolo del nord, clic sulla stanza, limiti.
Tutto su planimetrie sintetiche: nessun dato personale."""
import sys
from pathlib import Path

import numpy as np
import pytest

RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))

from motore import aperture as A, elabora as E, geometria as G, pdf as P  # noqa: E402
from strumenti import sintetico as S  # noqa: E402


def _in(r, x, y):
    return [p for p in r.proposte if G.contiene(p.punti, x, y)]


def _area(r, p):
    return G.area_m2(p.punti, r.scala.pt_per_m)


# ------------------------------------------------------------ porte aperte (scansione)
@pytest.fixture(scope='module')
def aperte(tmp_path_factory):
    f = S.scrivi_pdf(tmp_path_factory.mktemp('ap') / 'aperte.pdf',
                     porte_aperte=True, nord=True, etichette=True)
    return f, E.analizza_pagina(f, 0)


@pytest.mark.parametrize('nome', ['soggiorno', 'camera', 'bagno'])
def test_porta_aperta_separa_le_stanze(aperte, nome):
    _, r = aperte
    x, y = S.centro_pt(nome)
    trovate = _in(r, x, y)
    assert len(trovate) == 1, nome
    assert abs(_area(r, trovate[0]) / S.area_attesa(nome) - 1) < 0.03, (nome, _area(r, trovate[0]))


def test_ingresso_aperto_non_unisce_la_stanza_all_esterno(aperte):
    _, r = aperte
    x, y = S.centro_pt('soggiorno')
    assert _area(r, _in(r, x, y)[0]) < 1.1 * S.area_attesa('soggiorno')


def test_simbolo_del_nord_non_misurato(aperte):
    _, r = aperte
    x, y = S.m2pt(14.5, 11)
    assert not _in(r, x, y)


# ------------------------------------------------------------ PDF vettoriale, anche ruotato
@pytest.fixture(scope='module', params=[0.0, 30.0, -15.0])
def vettoriale(request, tmp_path_factory):
    a = request.param
    f = S.scrivi_pdf_vettoriale(tmp_path_factory.mktemp('v') / 'vett.pdf', angolo=a)
    return a, E.analizza_pagina(f, 0)


def test_vettoriale_scala(vettoriale):
    _, r = vettoriale
    assert r.scala is not None and P.scala_comune(r.scala.rapporto) == 200


@pytest.mark.parametrize('nome', ['camera', 'bagno', 'soggiorno', 'cabina1', 'cabina2', 'cabina3'])
def test_vettoriale_stanze(vettoriale, nome):
    a, r = vettoriale
    trovate = _in(r, *S.centro_vett_pt(nome, a))
    assert len(trovate) == 1, nome
    # le misure del sintetico sono all'asse delle linee; il programma misura dentro
    # l'inchiostro (circa 2,5 cm per lato a 1:200)
    x0, y0, x1, y1 = S.VETT[nome]
    attesa = (x1 - x0 - 0.05) * (y1 - y0 - 0.05)
    assert abs(_area(r, trovate[0]) / attesa - 1) < 0.03, (nome, _area(r, trovate[0]), attesa)


def test_vettoriale_corridoio_intero(vettoriale):
    """Il corridoio non si spezza davanti a ogni porta delle cabine."""
    a, r = vettoriale
    trovate = _in(r, *S.centro_vett_pt('disimpegno', a))
    assert len(trovate) == 1
    assert _area(r, trovate[0]) > S.area_vett('disimpegno')
    for nome in ('cabina1', 'cabina2', 'cabina3', 'camera'):
        assert trovate[0] is not _in(r, *S.centro_vett_pt(nome, a))[0]


def test_vettoriale_senza_testo_resta_uguale(tmp_path):
    """Le scritte vere del PDF non devono contare come muri."""
    con = E.analizza_pagina(S.scrivi_pdf_vettoriale(tmp_path / 'a.pdf'), 0)
    senza = E.analizza_pagina(S.scrivi_pdf_vettoriale(tmp_path / 'b.pdf', testo=False), 0)
    for nome in ('camera', 'bagno', 'soggiorno'):
        x, y = S.centro_vett_pt(nome)
        assert abs(_area(con, _in(con, x, y)[0]) - _area(senza, _in(senza, x, y)[0])) < 0.1


# ------------------------------------------------------------ niente chiusure inutili
def test_stanza_chiusa_non_viene_divisa():
    ppm = 40
    libero = np.zeros((400, 400), np.uint8)
    libero[20:380, 20:380] = 1                      # stanza 9 m × 9 m chiusa
    libero[100:110, 60:300] = 0                     # una linea dentro (es. un arredo)
    assert not (A.chiudi_porte(1 - libero, ppm, [0.0, np.pi / 2]) & libero).any()


def test_due_stanze_unite_da_porta_vengono_separate():
    ppm = 40
    libero = np.zeros((300, 500), np.uint8)
    libero[20:280, 20:240] = 1
    libero[20:280, 250:480] = 1
    libero[130:166, 240:250] = 1                    # porta di 0,9 m senza linea
    linee = A.chiudi_porte(1 - libero, ppm, [0.0, np.pi / 2]) & libero
    ys, xs = np.nonzero(linee)
    assert len(xs) and xs.min() == 240 and xs.max() == 249 and ys.min() == 130 and ys.max() == 165


def test_corridoio_largo_quanto_la_porta_non_si_divide():
    ppm = 40
    libero = np.zeros((200, 800), np.uint8)
    libero[50:98, 20:780] = 1                       # corridoio 1,2 m × 19 m
    assert not (A.chiudi_porte(1 - libero, ppm, [0.0, np.pi / 2]) & libero).any()


# ------------------------------------------------------------ clic sulla stanza e limiti
@pytest.fixture(scope='module')
def muri_aperte(aperte):
    f, r = aperte
    img = P.scansione(f, 0)
    ppm = r.scala.pt_per_m * P.K
    return img, ppm


@pytest.mark.parametrize('nome', ['soggiorno', 'camera', 'bagno'])
def test_clic_dentro_la_stanza(muri_aperte, nome):
    img, ppm = muri_aperte
    muri = E.muri_pagina(img, ppm)
    x, y = S.centro_pt(nome)
    anelli, errore = E.vano_da_punto(muri, ppm, x, y)
    assert not errore
    a = sum(G.area_m2(an, ppm / P.K) for an in anelli[:1])
    assert abs(a / S.area_attesa(nome) - 1) < 0.03, (nome, a)


def test_clic_fuori_dall_edificio(muri_aperte):
    img, ppm = muri_aperte
    _, errore = E.vano_da_punto(E.muri_pagina(img, ppm), ppm, 20, 600)
    assert errore


def test_linea_limite_divide_la_stanza(muri_aperte):
    img, ppm = muri_aperte
    x0, y0 = S.m2pt(0, 0)
    sx, sy = S.centro_pt('soggiorno')
    # linea orizzontale che attraversa tutto il soggiorno passando per il centro
    limite = [(x0 - 20, sy), (sx + 400, sy)]
    muri = E.muri_pagina(img, ppm, [limite])
    anelli, errore = E.vano_da_punto(muri, ppm, sx, sy - 20)
    assert not errore
    a = G.area_m2(anelli[0], ppm / P.K)
    assert 0.3 < a / S.area_attesa('soggiorno') < 0.7
