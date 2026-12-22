"""I contorni devono essere dritti, con pochi vertici, sulla faccia interna dei muri."""
import math
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
import shapely

RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))
from motore import contorni as K, elabora as E, geometria as G, ocr as O, pdf as P, vani as V  # noqa: E402

PPM = 39.37          # 1:200 a 200 dpi
LINEA = 3 / PPM      # spessore delle linee disegnate (3 pixel)


class Foglio:
    """Disegno in metri, ruotato di `angolo` attorno al centro del foglio, linee da 2-3 pixel."""

    def __init__(self, angolo=0.0, ppm=PPM, lato=1100):
        self.img = np.full((lato, lato), 255, np.uint8)
        self.a, self.ppm, self.c = math.radians(angolo), ppm, lato / 2

    def p(self, x, y):
        x, y = (x - 5) * self.ppm, (y - 5) * self.ppm
        return (x * math.cos(self.a) - y * math.sin(self.a) + self.c,
                x * math.sin(self.a) + y * math.cos(self.a) + self.c)

    def linea(self, *punti, chiusa=False, spessore=2):
        q = np.round([self.p(*v) for v in punti]).astype(np.int32)
        cv2.polylines(self.img, [q], chiusa, 0, spessore)

    def pieno(self, *punti):
        cv2.fillPoly(self.img, [np.round([self.p(*v) for v in punti]).astype(np.int32)], 0)

    def rett(self, x0, y0, x1, y1, pieno=False):
        q = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        self.pieno(*q) if pieno else self.linea(*q, chiusa=True)

    def stanze(self, scritte=()):
        r, _ = E.proposte_da_scansione(self.img, self.ppm, scritte=scritte)
        return r

    def stanza(self, x, y, scritte=()):
        q = [v / P.K for v in self.p(x, y)]
        s = [r for r in self.stanze(scritte) if G.contiene(r.punti, *q)]
        assert len(s) == 1, 'il punto deve stare in una sola stanza'
        return s[0]

    def m2(self, r):
        return G.area_m2(r.punti, self.ppm / P.K)

    def libera(self, x, y):
        """Superficie vera (pixel bianchi) dello spazio chiuso attorno al punto."""
        _, lab, st, _ = cv2.connectedComponentsWithStats((self.img > 128).astype(np.uint8), connectivity=4)
        px, py = map(int, self.p(x, y))
        return st[lab[py, px], 4] / self.ppm ** 2

    def inchiostro_coperto(self, r, margine=1):
        """Pixel di muro coperti dalla zona, oltre la faccia della linea."""
        # pixel col centro dentro il poligono, calcolato senza arrotondare i vertici: un vertice a
        # metà fra due pixel darebbe risultati diversi da un computer all'altro
        g = shapely.Polygon(np.array(r.punti) * P.K).buffer(-1e-3)
        m = np.zeros_like(self.img)
        x0, y0, x1, y1 = (int(v) for v in g.bounds)
        yy, xx = np.mgrid[max(0, y0 - 2):y1 + 3, max(0, x0 - 2):x1 + 3]
        m[yy, xx] = shapely.contains_xy(g, xx + 0.5, yy + 0.5)
        m = cv2.erode(m, np.ones((2 * margine + 1,) * 2, np.uint8))
        return int((m & (self.img < 128)).sum())


ANGOLI = [0, 3, 17, 30, 45, -12, 61]


@pytest.mark.parametrize('angolo', ANGOLI)
def test_stanza_rettangolare_ha_quattro_vertici(angolo):
    f = Foglio(angolo)
    f.rett(1, 2, 8, 7)
    r = f.stanza(4, 4)
    assert len(r.punti) == 4
    assert f.m2(r) == pytest.approx(f.libera(4, 4), rel=0.005)
    assert f.inchiostro_coperto(r) <= 10


@pytest.mark.parametrize('angolo', ANGOLI)
def test_le_tacche_non_cambiano_il_contorno(angolo):
    f = Foglio(angolo)
    f.rett(1, 2, 8, 7)
    f.linea((8, 4), (7.6, 4))           # tacca di una porta
    f.linea((3, 2), (3, 2.4))
    f.linea((4, 5), (4.3, 5.3))         # croce
    f.linea((4.3, 5), (4, 5.3))
    assert len(f.stanza(5, 4).punti) == 4


@pytest.mark.parametrize('angolo', ANGOLI)
@pytest.mark.parametrize('pieno', [True, False])
def test_porta_aperta_chiude_il_muro_dritto(angolo, pieno):
    """Muro di 20 cm con una porta di 90 cm: due stanze con quattro vertici, separate
    dappertutto dallo spessore del muro."""
    f = Foglio(angolo)
    f.rett(1, 2, 9, 7)
    f.rett(5, 2, 5.2, 4, pieno)
    f.rett(5, 4.9, 5.2, 7, pieno)
    a, b = f.stanza(3, 4), f.stanza(7, 4)
    assert (len(a.punti), len(b.punti)) == (4, 4)
    assert f.m2(a) == pytest.approx((4 - LINEA) * (5 - LINEA), rel=0.015)
    assert f.m2(b) == pytest.approx((3.8 - LINEA) * (5 - LINEA), rel=0.015)
    d = G.a_geometria(a.punti).distance(G.a_geometria(b.punti)) * P.K / PPM
    assert 0.15 < d < 0.30


@pytest.mark.parametrize('angolo', ANGOLI)
def test_tramezzo_a_una_linea_non_lascia_spazio_vuoto(angolo):
    f = Foglio(angolo)
    f.rett(1, 2, 9, 7)
    f.linea((5, 2), (5, 4))
    f.linea((5, 4.9), (5, 7))
    a, b = f.stanza(3, 4), f.stanza(7, 4)
    assert (len(a.punti), len(b.punti)) == (4, 4)
    vuoto = 8 * 5 - f.m2(a) - f.m2(b)
    # solo lo spessore delle linee: 26 m di perimetro (metà) e 5 m di tramezzo
    assert vuoto < (26 / 2 + 5) * LINEA * 1.25


def test_linea_di_richiamo_non_divide():
    f = Foglio()
    f.rett(1, 2, 8, 7)
    f.linea((0.2, 0.5), (3.5, 4.5))     # freccia che entra dalla parete
    f.linea((3.5, 4.5), (3.3, 4.4))
    f.linea((3.5, 4.5), (3.45, 4.3))
    r = f.stanza(5, 5)
    assert f.m2(r) == pytest.approx((7 - LINEA) * (5 - LINEA), rel=0.015)
    assert len(r.punti) <= 6


def test_scritta_attaccata_al_muro():
    """Una parola che tocca la parete non diventa un muro: né righe a caso né rientranze."""
    f = Foglio()
    f.rett(1, 2, 8, 7)
    x, y = f.p(1, 4)
    cv2.putText(f.img, 'Camera', (int(x) - 1, int(y)), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 0, 2)
    (w, h), _ = cv2.getTextSize('Camera', cv2.FONT_HERSHEY_SIMPLEX, 0.9, 2)
    r = f.stanza(5, 6, scritte=[(x - 1, y - h, x + w, y + 2)])
    assert len(r.punti) == 4
    assert f.m2(r) == pytest.approx((7 - LINEA) * (5 - LINEA), rel=0.015)


def test_interruzione_del_muro_non_fa_entrare_la_stanza_nel_muro():
    f = Foglio()
    f.rett(1, 2, 9, 7)                  # muro esterno a doppia linea, 30 cm
    f.rett(1.3, 2.3, 8.7, 6.7)
    x, y = map(int, f.p(5, 2.3))
    f.img[y - 3:y + 4, x:x + 4] = 255   # la linea interna si interrompe per 4 pixel
    r = f.stanza(5, 4)
    assert len(r.punti) == 4
    assert f.m2(r) == pytest.approx((7.4 - LINEA) * (4.4 - LINEA), rel=0.015)


def test_piccole_sporgenze_vere_restano():
    f = Foglio()
    f.rett(1, 2, 8, 7)
    f.rett(4, 2, 4.4, 2.4, True)        # pilastro di 40 cm contro la parete
    r = f.stanza(5, 5)
    assert len(r.punti) == 8
    assert f.m2(r) == pytest.approx((7 - LINEA) * (5 - LINEA) - 0.17, rel=0.015)


def test_curva_con_pochi_vertici():
    f = Foglio()
    a = np.linspace(-math.pi / 2, math.pi / 2, 60)
    f.linea((2, 2), *[(6 + 2.5 * math.cos(t), 4.5 + 2.5 * math.sin(t)) for t in a], (2, 7), chiusa=True)
    r = f.stanza(4, 4)
    assert len(r.punti) <= 14
    assert f.m2(r) == pytest.approx(f.libera(4, 4), rel=0.02)


def test_clic_uguale_alla_proposta():
    f = Foglio(17)
    f.rett(1, 2, 9, 7)
    f.rett(5, 2, 5.2, 4, True)
    f.rett(5, 4.9, 5.2, 7, True)
    q = [v / P.K for v in f.p(3, 4)]
    anelli, errore = E.vano_da_punto(E.muri_pagina(f.img, PPM), PPM, *q)
    assert not errore and len(anelli) == 1
    assert G.iou(anelli[0], f.stanza(3, 4).punti) > 0.99


def test_lettere_finte_non_cancellano_i_muri():
    def parola(t, w, h, conf=90, giro=0):
        return O.parola_sicura(O._Parola(t, 0, 0, w, h, (giro, 1), conf))
    assert parola('Camera', 60, 14)
    assert parola('Bagno', 14, 50, giro=1)
    assert not parola('HI', 20, 14)
    assert not parola('IIIII', 60, 14)            # gradini
    assert not parola('Camera', 60, 14, conf=40)
    assert not parola('Camera', 14, 60)           # riquadro che non ha la forma della parola


def test_direzioni_dell_edificio():
    f = Foglio(17)
    f.rett(1, 2, 8, 7)
    d = sorted(math.degrees(v) for v in K.direzioni_principali([(f.img > 128).astype(np.uint8)[150:950, 150:950]], PPM))
    assert any(abs(v - 17) < 0.5 for v in d) and any(abs(v - 107) < 0.5 for v in d)


CAMPIONI = [('51-287-10.pdf', 12), ('16a-10-2142-4.pdf', 8)]


@pytest.mark.parametrize('nome,massimo', CAMPIONI)
def test_planimetrie_vere(nome, massimo):
    f = RAD / 'campioni' / nome
    if not f.exists():
        pytest.skip('planimetrie campione non presenti')
    r = E.analizza_pagina(f, 0, leggi_scritte=False)
    medi = sum(len(p.punti) for p in r.proposte) / len(r.proposte)
    assert medi <= massimo
    gs = [G.a_geometria(p.punti) for p in r.proposte]
    assert all(g.is_valid and isinstance(g, (shapely.Polygon, shapely.MultiPolygon)) for g in gs)
    # le zone non si coprono a vicenda
    assert G.area_sovrapposta([p.punti for p in r.proposte]) / sum(g.area for g in gs) < 0.002
