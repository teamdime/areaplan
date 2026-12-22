"""Modi diversi di disegnare una planimetria: linee sottili e grigie, muri a due linee, porte
tutte aperte, finestre tratteggiate, portoni, scritte con le lettere attaccate, simbolo del nord.
I disegni sono generati qui, nessun dato personale."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))

from motore import vani as V  # noqa: E402

PPM = 39.37                 # 1:200 a 200 dpi


class Foglio:
    """Disegna in metri su un foglio grande 40 x 30 m."""

    def __init__(self, tono=0, spessore=2):
        self.img = np.full((int(30 * PPM), int(40 * PPM)), 255, np.uint8)
        self.tono, self.sp = tono, spessore

    def linea(self, x0, y0, x1, y1):
        p = [int(round(v * PPM)) for v in (x0, y0, x1, y1)]
        cv2.line(self.img, p[:2], p[2:], self.tono, self.sp)

    def tratteggio(self, x0, y0, x1, y1, pieno=0.35, vuoto=0.15):
        n = np.hypot(x1 - x0, y1 - y0)
        for t in np.arange(0, n, pieno + vuoto):
            a, b = t / n, min(n, t + pieno) / n
            self.linea(x0 + a * (x1 - x0), y0 + a * (y1 - y0), x0 + b * (x1 - x0), y0 + b * (y1 - y0))

    def rett(self, x0, y0, x1, y1):
        for a in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
            self.linea(*a)

    def cancella(self, x0, y0, x1, y1):
        q = [int(round(v * PPM)) for v in (x0, y0, x1, y1)]
        self.img[q[1]:q[3], q[0]:q[2]] = 255

    def varco(self, x0, y0, x1, y1):
        """Porta aperta: via il muro, restano le due spallette."""
        self.cancella(x0, y0, x1, y1)
        if x1 - x0 > y1 - y0:
            self.linea(x0, y0 + 0.05, x0, y1 - 0.05), self.linea(x1, y0 + 0.05, x1, y1 - 0.05)
        else:
            self.linea(x0 + 0.05, y0, x1 - 0.05, y0), self.linea(x0 + 0.05, y1, x1 - 0.05, y1)

    def vani(self):
        return V.trova_vani(self.img, PPM)[0]


def in_punto(vani, x, y):
    u, v = int(x * PPM), int(y * PPM)
    r = []
    for q in vani:
        h, w = q.maschera.shape
        if q.x <= u < q.x + w and q.y <= v < q.y + h and q.maschera[v - q.y, u - q.x]:
            r.append(q)
    return r


def m2(v):
    return v.pixel / PPM ** 2


def casa(f):
    """Muro esterno 10,6 x 8,6 m a due linee, tre stanze separate da muri a due linee."""
    f.rett(10, 8, 20.6, 16.6)
    f.rett(10.3, 8.3, 15.3, 16.3)           # stanza A 5 x 8
    f.rett(15.5, 8.3, 20.3, 12.3)           # stanza B 4,8 x 4
    f.rett(15.5, 12.5, 20.3, 16.3)          # stanza C 4,8 x 3,8
    return {'A': (12, 14, 40.0), 'B': (19.5, 11.5, 19.2), 'C': (19.5, 15.5, 18.24)}


def controlla(f, stanze, tolleranza=0.04):
    vani = f.vani()
    for nome, (x, y, attesa) in stanze.items():
        t = in_punto(vani, x, y)
        assert len(t) == 1, nome
        assert abs(m2(t[0]) / attesa - 1) < tolleranza, (nome, m2(t[0]), attesa)
    return vani


@pytest.mark.parametrize('tono,spessore', [(0, 2), (0, 3), (110, 1), (165, 1), (190, 2)])
def test_porte_tutte_aperte_con_linee_sottili_o_grigie(tono, spessore):
    """Con le porte aperte i muri formano isole circondate da un solo spazio: restano muri."""
    f = Foglio(tono, spessore)
    stanze = casa(f)
    f.varco(15.2, 9.5, 15.6, 10.4)
    f.varco(15.2, 13.5, 15.6, 14.4)
    f.varco(11.5, 7.9, 12.5, 8.4)
    # le linee occupano un po' di superficie: il confronto è con lo spazio libero vero
    chiusa = Foglio(tono, spessore)
    casa(chiusa)
    _, lab, st, _ = cv2.connectedComponentsWithStats((chiusa.img == 255).astype(np.uint8), connectivity=4)
    vero = {n: (x, y, st[lab[int(y * PPM), int(x * PPM)], 4] / PPM ** 2) for n, (x, y, _) in stanze.items()}
    controlla(f, vero, 0.015)


def test_finestre_tratteggiate_non_aprono_la_stanza():
    f = Foglio()
    stanze = casa(f)
    f.cancella(20.2, 9.3, 20.7, 11.3)
    f.tratteggio(20.3, 9.3, 20.3, 11.3)
    f.tratteggio(20.6, 9.3, 20.6, 11.3)
    controlla(f, stanze)


def test_stanza_con_un_lato_tutto_tratteggiato():
    f = Foglio()
    f.linea(10, 8, 18, 8), f.linea(10, 8, 10, 14), f.linea(10, 14, 18, 14)
    f.tratteggio(18, 8, 18, 14)
    controlla(f, {'portico': (14, 11, 48.0)})


@pytest.mark.parametrize('largo', [2.4, 3.2])
def test_portone_aperto_verso_l_esterno(largo):
    """Un garage col portone aperto è un vano, e finisce sul filo interno del muro."""
    f = Foglio()
    f.rett(10, 8, 16.6, 14.6)
    f.rett(10.3, 8.3, 16.3, 14.3)
    f.varco(13.3 - largo / 2, 7.9, 13.3 + largo / 2, 8.4)
    controlla(f, {'garage': (13, 12, 36.0)}, 0.05)


def test_passaggio_largo_fra_due_stanze_resta_aperto():
    f = Foglio()
    casa(f)
    f.varco(15.2, 8.9, 15.6, 11.7)
    vani = f.vani()
    a, b = in_punto(vani, 12, 14), in_punto(vani, 19.5, 11.5)
    assert len(a) == 1 and a == b


def test_simbolo_del_nord_con_ago_fuori_dal_cerchio():
    f = Foglio()
    stanze = casa(f)
    cx, cy = 30, 20
    for r in (2.0, 1.1):
        cv2.circle(f.img, (int(cx * PPM), int(cy * PPM)), int(r * PPM), 0, 2)
    f.linea(cx, cy - 2.4, cx, cy + 2.4)
    f.linea(cx, cy - 2.4, cx + 0.8, cy + 0.9)
    f.linea(cx + 0.8, cy + 0.9, cx, cy)
    vani = controlla(f, stanze)
    assert not [v for v in vani if (v.x + v.maschera.shape[1] / 2) / PPM > 26]


def test_stanze_piccole_accanto_al_simbolo_del_nord():
    f = Foglio()
    f.rett(26, 20, 29, 23), f.rett(29.2, 20, 32, 23)
    cv2.circle(f.img, (int(35 * PPM), int(21.5 * PPM)), int(1.6 * PPM), 0, 2)
    f.linea(35, 19.9, 35, 23.1), f.linea(33.4, 21.5, 36.6, 21.5)
    vani = controlla(f, {'a': (27.5, 21.5, 9.0), 'b': (30.6, 21.5, 8.4)}, 0.08)
    assert not in_punto(vani, 35.6, 21.0)


@pytest.mark.parametrize('angolo', [15, -22, 37])
def test_edificio_storto_dentro_la_cornice_del_foglio(angolo):
    """La cornice del foglio non deve far passare i muri obliqui per linee di richiamo."""
    f = Foglio(spessore=1)
    stanze = casa(f)
    f.varco(15.2, 9.5, 15.6, 10.4)
    c = (15.3 * PPM, 12.3 * PPM)
    M = cv2.getRotationMatrix2D(c, angolo, 1)
    f.img = cv2.warpAffine(f.img, M, f.img.shape[::-1], borderValue=255)
    f.rett(1, 1, 39, 29)
    ruotate = {k: (*(M @ (x * PPM, y * PPM, 1) / PPM), a) for k, (x, y, a) in stanze.items()}
    controlla(f, ruotate, 0.05)


def test_confini_del_lotto_che_dividono_il_foglio():
    """Se l'esterno è diviso in pezzi, l'intestazione resta esclusa e i terreni sono cortili."""
    f = Foglio()
    stanze = casa(f)
    f.rett(1, 5, 39, 29)                    # cornice del disegno
    f.rett(20, 1, 39, 4.5)                  # intestazione
    f.linea(1, 20, 39, 24), f.linea(25, 5, 24, 22.42)
    vani = controlla(f, stanze)
    assert not in_punto(vani, 30, 3)
    assert all(v.tipo == 'cortile' for v in in_punto(vani, 30, 10) + in_punto(vani, 5, 27))


def test_gradini_fitti_non_sembrano_un_simbolo():
    ink = np.zeros((400, 400), np.uint8)
    ink[60:340:7, 60:340] = 1
    assert not V._in_cerchio(ink, 60, 60, 340, 340)


@pytest.mark.parametrize('verticale', [False, True])
def test_scritta_con_lettere_attaccate_non_spezza_la_stanza(verticale):
    f = Foglio()
    stanze = casa(f)
    parola = np.zeros((40, 300), np.uint8)
    x = 4
    for c in 'SOGGIORNO':
        cv2.putText(parola, c, (x, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, 1, 3)
        x += cv2.getTextSize(c, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 3)[0][0] - 1
    parola = cv2.morphologyEx(parola, cv2.MORPH_CLOSE, np.ones((3, 5), np.uint8))
    ys, xs = np.nonzero(parola)
    parola = parola[ys.min():ys.max() + 1, xs.min():min(xs.max() + 1, int(4.6 * PPM))]
    if verticale:
        parola = np.rot90(parola)
    h, w = parola.shape
    y0, x0 = int(12.3 * PPM) - h // 2, int(12.8 * PPM) - w // 2
    f.img[y0:y0 + h, x0:x0 + w][parola > 0] = 0
    controlla(f, stanze)


def test_pezzo_di_muro_non_sembra_testo():
    muro = np.zeros((24, 120), np.uint8)
    cv2.rectangle(muro, (3, 3), (116, 20), 1, 2)
    assert not V._sembra_testo(muro)


def tratteggia(f, x0, y0, x1, y1, passo, interrotto=False):
    """Rettangolo riempito di righe a 45 gradi."""
    f.rett(x0, y0, x1, y1)
    for c in np.arange(x0 - (y1 - y0) + passo, x1, passo):
        a, b = max(x0, c), min(x1, c + y1 - y0)
        f.linea(a, y0 + a - c, b, y0 + b - c)
    if interrotto:                          # il contorno manca per un pixel
        f.img[int(y0 * PPM) + 40, int(x0 * PPM) - 2:int(x0 * PPM) + 3] = 255


@pytest.mark.parametrize('passo', [0.35, 0.6])
@pytest.mark.parametrize('interrotto', [False, True])
def test_area_tratteggiata_e_una_sola(passo, interrotto):
    """Un edificio riempito di righe è un'area sola, distinta dal terreno intorno."""
    f = Foglio()
    f.rett(1, 1, 39, 29), f.rett(4, 4, 34, 24)
    tratteggia(f, 10, 8, 20, 16, passo, interrotto)
    vani = f.vani()
    for x, y in ((11, 9), (15.1, 12.2), (19.3, 15.4)):
        v = in_punto(vani, x, y)
        assert len(v) == 1 and m2(v[0]) == pytest.approx(80, rel=0.04)
    terreno = in_punto(vani, 30, 20)
    assert len(terreno) == 1 and m2(terreno[0]) == pytest.approx(600 - 80, rel=0.04)


def test_box_affiancati_non_sono_un_tratteggio():
    f = Foglio()
    for k in range(8):
        f.rett(5 + 3 * k, 5, 8 + 3 * k, 10.5)
    vani = f.vani()
    assert len({id(in_punto(vani, 6.5 + 3 * k, 8)[0]) for k in range(8)}) == 8


def test_muro_sottile_a_due_linee_vicine_non_e_un_cortile():
    """Un locale isolato con il muro di due linee a due pixel è una stanza, un recinto a una
    linea sola no."""
    f = Foglio(spessore=1)
    f.rett(1, 1, 39, 29)
    f.rett(10, 10, 14, 13), f.rett(9.94, 9.94, 14.06, 13.06)
    f.rett(20, 10, 26, 18)
    vani = f.vani()
    assert in_punto(vani, 12, 11.5)[0].tipo == 'vano'
    assert in_punto(vani, 23, 14)[0].tipo == 'cortile'


def test_esterno_diviso_dalle_strade_non_viene_proposto():
    f = Foglio()
    stanze = casa(f)
    f.rett(1, 1, 39, 29)
    f.linea(1, 20, 39, 24), f.linea(30, 1, 28, 22.8)
    vani = controlla(f, stanze)
    assert not in_punto(vani, 5, 5) and not in_punto(vani, 20, 27) and not in_punto(vani, 35, 10)


def test_rosa_dei_venti_piccola_e_attaccata_a_una_linea():
    """Foglio ridotto da A3 ad A4: il cerchio è più piccolo; non deve reggere aree inventate."""
    f = Foglio()
    stanze = casa(f)
    c = (int(30 * PPM), int(8 * PPM))
    cv2.circle(f.img, c, 33, 0, 1)
    for a in range(0, 360, 10):
        v = np.array([np.cos(np.radians(a)), np.sin(np.radians(a))])
        cv2.line(f.img, *(tuple(int(q) for q in np.round(c + v * k)) for k in (28, 33)), 0, 1)
    vani = V.trova_vani(f.img, PPM, dpi=200 / 1.5)[0]
    assert not in_punto(vani, 30, 8)
    assert len(vani) == len(stanze)


def _rampa(f, x, y, lungo, largo, gradini, gradi=0):
    """Scala a una rampa, con l'angolo in alto a sinistra in (x, y), girata di «gradi»."""
    c, s = np.cos(np.radians(gradi)), np.sin(np.radians(gradi))

    def p(u, v):
        return x + u * c - v * s, y + u * s + v * c

    for a, b in (((0, 0), (lungo, 0)), ((0, largo), (lungo, largo))):
        f.linea(*p(*a), *p(*b))
    for k in range(gradini + 1):
        u = lungo * k / gradini
        f.linea(*p(u, 0), *p(u, largo))
    return p(lungo / 2, largo / 2)


@pytest.mark.parametrize('gradi', [0, 20, 45, 70])
def test_scala_esterna_anche_obliqua(gradi):
    f = Foglio()
    casa(f)
    x, y = _rampa(f, 27, 8, 3.6, 1.2, 12, gradi)
    t = in_punto(f.vani(), x + 0.05, y + 0.05)
    assert len(t) == 1 and t[0].tipo == 'scala'
    assert m2(t[0]) == pytest.approx(3.6 * 1.2, rel=0.12)


def test_gradini_letti_come_parola_non_vengono_cancellati():
    """L'OCR legge i gradini come «IIII»: il riquadro della parola sta sopra le linee."""
    f = Foglio()
    casa(f)
    x, y = _rampa(f, 27, 8, 3.6, 1.2, 12)
    riquadro = tuple(v * PPM for v in (28, 7.9, 29.5, 8.6))
    vani = V.trova_vani(f.img, PPM, scritte=[riquadro])[0]
    t = in_punto(vani, x + 0.05, y + 0.05)
    assert len(t) == 1 and t[0].tipo == 'scala'
    assert m2(t[0]) == pytest.approx(3.6 * 1.2, rel=0.12)


def test_parola_che_tocca_un_muro_viene_ancora_tolta():
    m = np.zeros((200, 400), np.uint8)
    cv2.line(m, (0, 100), (399, 100), 1, 2)
    cv2.putText(m, 'WC', (150, 98), cv2.FONT_HERSHEY_SIMPLEX, 0.8, 1, 2)
    (w, h), _ = cv2.getTextSize('WC', cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)
    out = V.togli_scritte(m, [(150, 98 - h, 150 + w, 99)])
    assert out[80:96, 150:150 + w].sum() == 0
    assert out[100, :].all()


def test_ultimo_locale_della_fila_con_muro_a_una_linea():
    """Cabine a una linea in fila accanto alla casa: anche l'ultima è una stanza. Il balcone,
    che ha in mezzo il muro della casa, resta un'area aperta."""
    f = Foglio()
    f.rett(1, 1, 39, 29)
    f.rett(10, 8, 20.6, 16.6), f.rett(10.3, 8.3, 20.3, 16.3)
    f.rett(10.3, 8.3, 12, 10), f.rett(12, 8.3, 13.7, 10)
    f.rett(13, 16.6, 16, 17.8)                                  # balcone
    for k in range(4):
        f.rett(25 + 1.2 * k, 10, 26.2 + 1.2 * k, 11.2)
    # muro esterno a due linee attorno alle prime tre soltanto
    f.linea(24.94, 9.94, 28.6, 9.94), f.linea(24.94, 9.94, 24.94, 11.26), f.linea(24.94, 11.26, 28.6, 11.26)
    vani = f.vani()
    assert in_punto(vani, 25.6, 10.6)[0].tipo == 'vano'
    assert in_punto(vani, 29.2, 10.6)[0].tipo == 'vano'
    assert in_punto(vani, 14.5, 17.2)[0].tipo == 'cortile'


# ------------------------------------------------------------ porte disegnate con l'anta
def _ruota(f, gradi):
    h, w = f.img.shape
    A = cv2.getRotationMatrix2D((20 * PPM, 15 * PPM), gradi, 1)
    f.img = np.where(cv2.warpAffine(f.img, A, (w, h), flags=cv2.INTER_LINEAR, borderValue=255) < 150, 0, 255).astype(np.uint8)
    return lambda x, y: tuple(A @ (x * PPM, y * PPM, 1) / PPM)


CABINA = 2.43                # 1,5 x 1,8 m senza lo spessore delle linee


def cabine(f, sbieco=0.0, tratto=None, n=8):
    """Due file di cabine 1,5 x 1,8 m sui due lati di un corridoio largo 1,2 m; ogni porta è un
    varco di 80 cm con in mezzo una lineetta (l'anta) che non tocca niente."""
    riga = f.linea if tratto is None else (lambda *a: f.tratteggio(*a, *tratto))
    x1 = 10 + 1.5 * n
    for a in ((10, 10, x1, 10), (x1, 10, x1, 14.8), (10, 14.8, x1, 14.8), (10, 10, 10, 14.8)):
        f.linea(*a)
    centri = []
    for y, fuori in ((11.8, 10), (13.0, 14.8)):
        for k in range(n):
            x = 10 + 1.5 * k
            if k:
                riga(x, fuori, x, y)
            f.linea(x, y, x + 0.35, y), f.linea(x + 1.15, y, x + 1.5, y)
            f.linea(x + 0.75 - sbieco, y - 0.3, x + 0.75 + sbieco, y + 0.3)
            centri.append((x + 0.4, (y + fuori) / 2))
    return centri


@pytest.mark.parametrize('gradi', [0, 7, 30])
@pytest.mark.parametrize('sbieco', [0.0, 0.08])
def test_cabine_con_l_anta_in_mezzo_al_varco_sono_intere(gradi, sbieco):
    """Una cabina non finisce sull'anta e non si unisce al corridoio."""
    f = Foglio()
    centri = cabine(f, sbieco)
    dove = _ruota(f, gradi)
    vani = f.vani()
    for c in centri:
        v = in_punto(vani, *dove(*c))
        assert len(v) == 1 and m2(v[0]) == pytest.approx(CABINA, rel=0.05), c
    corridoio = in_punto(vani, *dove(10.2, 12.4))
    assert len(corridoio) == 1 and m2(corridoio[0]) == pytest.approx(13.5, rel=0.05)


def test_cabine_divise_da_muri_a_trattini():
    """I divisori corti fatti di trattini sono muri, non lettere da cancellare."""
    f = Foglio()
    centri = cabine(f, tratto=(0.3, 0.1))
    vani = f.vani()
    for c in centri:
        v = in_punto(vani, *c)
        assert len(v) == 1 and m2(v[0]) == pytest.approx(CABINA, rel=0.05), c


def test_pilastrini_isolati_non_dividono_il_corridoio():
    f = Foglio()
    f.rett(5, 10, 25, 12)
    for x in (9, 13, 17, 21):               # pilastrini a forma di H vicini al muro
        f.linea(x, 11.6, x, 11.8), f.linea(x + 0.2, 11.6, x + 0.2, 11.8), f.linea(x, 11.7, x + 0.2, 11.7)
    vani = f.vani()
    assert len({id(in_punto(vani, x, 10.7)[0]) for x in (6, 11, 15, 19, 24)}) == 1


def test_lineetta_in_mezzo_alla_stanza_non_chiude_niente():
    """Senza un varco fra due pezzi di muro una lineetta non è una porta."""
    f = Foglio()
    f.rett(10, 10, 14, 13)
    f.linea(12, 11.2, 12, 11.8)
    v = in_punto(f.vani(), 11, 11)
    assert len(v) == 1 and m2(v[0]) == pytest.approx(12, rel=0.06)


def test_ultimo_pezzo_di_un_muro_interrotto_non_e_un_anta():
    """Un muro disegnato a tratti arriva contro un altro muro interrotto: resta un muro."""
    f = Foglio()
    f.rett(10, 10, 20, 16)
    f.linea(15, 10, 15, 15.25), f.linea(15, 15.37, 15, 15.93)
    f.cancella(14.6, 15.95, 15.4, 16.1)
    f.linea(14.6, 16, 14.92, 16), f.linea(15.08, 16, 15.4, 16)
    vani = f.vani()
    for x in (12, 18):
        v = in_punto(vani, x, 13)
        assert len(v) == 1 and m2(v[0]) == pytest.approx(30, rel=0.05), x


def test_porta_con_anta_e_testata_con_un_pixel_mancante():
    """Muro a due linee con la testata interrotta: la stanza non entra dentro il muro."""
    f = Foglio(spessore=1)
    stanze = casa(f)
    f.varco(15.2, 9.5, 15.6, 10.4)
    f.linea(15.05, 9.95, 15.75, 9.95)
    f.img[int(9.5 * PPM), int(15.42 * PPM)] = 255
    controlla(f, stanze)
