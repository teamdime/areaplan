"""Riconoscimento dei vani sulla scansione (componenti connesse dello spazio libero).

Ogni vano trovato ha un tipo:
  'vano'     stanza normale
  'scala'    scala interna (tanti gradini raggruppati in un unico vano)
  'piccolo'  vano sotto 1 m² (ripostigli, cavedi, ma anche pilastri vuoti)
  'cortile'  probabile area esterna o cortile: separata dall'esterno da una sola linea sottile
Intestazione (cartiglio) ed esterno del disegno vengono scartati.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import cv2

from . import aperture as A
from . import contorni as K

# soglie (in metri reali, salvo dove indicato in pixel a 200 dpi, cioè su carta)
MIN_M2 = 0.25          # sotto questa superficie non è un vano
SOGLIA_PICCOLO = 1.0   # sotto questa è segnalato come 'piccolo'
MIN_LARGH = 0.5        # un vano deve essere largo almeno così (scarta le intercapedini dei muri)
TESTO_MAX_PX = 46      # componenti d'inchiostro più piccole: lettere, numeri, pilastri isolati
TESTO_MIN_PX = 3
GRADINO_MAX_M = 1.6    # un "gradino" (frammento) non è più lungo di così
GRADINO_MAX_M2 = 1.5
SCALA_MIN_FRAMMENTI = 6
SCALA_MIN_M2 = 1.5
CHIUSURA_SCALA_PX = 5  # chiusura per assorbire le linee dei gradini (1-3 px su carta)
RIEMPI_PILASTRI_M2 = 3.0
ANELLO_CORTILE_PX = 4  # oltre una linea sottile si trova direttamente l'esterno
SOGLIA_CORTILE = 0.25


@dataclass
class VanoPixel:
    maschera: np.ndarray   # ritaglio binario
    x: int
    y: int
    tipo: str = 'vano'

    @property
    def pixel(self):
        return int(self.maschera.sum())


def separa_testo(ink):
    """Toglie dall'inchiostro le componenti piccole (testo, numeri, pilastri isolati)."""
    n, l, st, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    w, h = st[:, 2], st[:, 3]
    piccole = (np.maximum(w, h) <= TESTO_MAX_PX) & (np.minimum(w, h) >= TESTO_MIN_PX)
    piccole[0] = False
    testo = piccole[l].astype(np.uint8)
    return ink & (1 - testo), testo


def _larghezza_px(m):
    d = cv2.distanceTransform(np.pad(m, 1), cv2.DIST_L2, 5)
    return 2 * float(d.max())


PARTE_LARGA_MIN = 0.35         # di un vano, almeno questa parte è larga più di MIN_LARGH


def _parte_larga(m, r):
    """Frazione della maschera coperta da dischi di raggio r che ci stanno dentro."""
    q = np.pad(m, 1)
    largo = (cv2.distanceTransform(q, cv2.DIST_L2, 5) >= r).astype(np.uint8)
    if not largo.any():
        return 0.0
    d = cv2.distanceTransform(1 - largo, cv2.DIST_L2, 5)
    return float(((d <= r + 0.5) & (q > 0)).sum() / q.sum())


def _riempi_buchi_piccoli(m, max_px):
    m = np.pad(m, 1)
    cs, hi = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if hi is not None:
        for c, q in zip(cs, hi[0]):
            if q[3] >= 0 and cv2.contourArea(c) < max_px:
                cv2.drawContours(m, [c], -1, 1, -1)
    return m[1:-1, 1:-1]


def muri_e_confini(img, ppm, limiti=(), porte=True, scritte=()):
    """Maschera dei muri usata per trovare i vani: inchiostro senza testo, più le linee
    tracciate dall'utente (limiti, in pixel) e le chiusure dei varchi delle porte.
    scritte: riquadri (x0, y0, x1, y1, in pixel) delle parole lette con l'OCR."""
    ink = (img < 128).astype(np.uint8)
    muri, _ = separa_testo(ink)
    muri = togli_blocchi_di_testo(togli_scritte(muri, scritte))
    for linea in limiti:
        pts = np.round(np.asarray(linea, np.float64)).astype(np.int32)
        if len(pts) >= 2:
            cv2.polylines(muri, [pts], False, 1, 2, lineType=cv2.LINE_8)
    direzioni = K.direzioni_principali([(1 - muri).astype(np.uint8)], ppm)
    muri = salda(muri, ppm, direzioni)
    if porte:
        muri = A.chiudi_porte(muri, ppm, direzioni)
    return muri


SCRITTA_MAX_ALTEZZA_MM = 7     # una parola più alta di così non è una scritta di stanza


def _tratti_lunghi(m, lunghezza, angoli=24):
    """Pixel di m che stanno su un tratto dritto lungo almeno `lunghezza` pixel: i muri, non
    le lettere."""
    r = int(np.ceil(lunghezza / 2))
    q = np.pad(m, r + 1)
    out = np.zeros_like(q)
    for a in np.arange(angoli) * np.pi / angoli:
        k = np.zeros((2 * r + 1,) * 2, np.uint8)
        dx, dy = np.cos(a) * r, np.sin(a) * r
        cv2.line(k, (int(round(r - dx)), int(round(r - dy))), (int(round(r + dx)), int(round(r + dy))), 1, 1)
        out |= cv2.morphologyEx(q, cv2.MORPH_OPEN, k)
    return out[r + 1:-r - 1, r + 1:-r - 1]


def togli_scritte(muri, scritte, margine=2, dpi=200):
    """Toglie dai muri le parole lette con l'OCR (come il programma precedente), anche quando
    toccano un muro: dentro il riquadro della parola restano solo i tratti dritti più lunghi
    delle lettere."""
    H, W = muri.shape
    alt_max = SCRITTA_MAX_ALTEZZA_MM * dpi / 25.4
    out = muri.copy()
    for x0, y0, x1, y1 in scritte:
        alta = min(x1 - x0, y1 - y0)
        if alta > alt_max or alta < 4:
            continue
        a, b = max(0, int(x0) - margine), min(W, int(np.ceil(x1)) + margine)
        c, d = max(0, int(y0) - margine), min(H, int(np.ceil(y1)) + margine)
        if a >= b or c >= d or not out[c:d, a:b].any():
            continue
        # si guarda anche attorno: un muro che attraversa il riquadro continua fuori
        l = 1.6 * alta + 2 * margine
        g = int(np.ceil(l))
        a2, b2, c2, d2 = max(0, a - g), min(W, b + g), max(0, c - g), min(H, d + g)
        lunghi = _tratti_lunghi(muri[c2:d2, a2:b2], l)[c - c2:d - c2, a - a2:b - a2]
        out[c:d, a:b] &= cv2.dilate(lunghi, np.ones((3, 3), np.uint8))
    return out


BLOCCO_TESTO_MAX_MM = 5       # altezza massima di una scritta con le lettere attaccate fra loro


def togli_blocchi_di_testo(muri, dpi=200):
    """Toglie le scritte con le lettere attaccate fra loro (una macchia sola, isolata): sono
    strisce basse fatte quasi solo di tratti corti, mentre un tramezzo è fatto di linee lunghe."""
    n, lab, st, _ = cv2.connectedComponentsWithStats(muri, connectivity=8)
    mm = dpi / 25.4
    out = muri.copy()
    for k in range(1, n):
        x, y, w, h, a = st[k]
        if max(w, h) <= TESTO_MAX_PX or max(w, h) > 60 * mm or a > 0.85 * w * h:
            continue
        m = (lab[y:y + h, x:x + w] == k).astype(np.uint8)
        ys, xs = np.nonzero(m)
        _, (p, q), _ = cv2.minAreaRect(np.column_stack([xs, ys]).astype(np.float32))
        alta = min(p, q) + 1
        if not 6 <= alta <= BLOCCO_TESTO_MAX_MM * mm or max(p, q) < 2.2 * alta:
            continue
        if _tratti_lunghi(m, 2 * alta).sum() < 0.4 * a:
            out[y:y + h, x:x + w] &= 1 - m
    return out


PONTE_M = 0.12                # interruzioni del muro più corte di così sono difetti del disegno
PONTE_MIN_PX, PONTE_MAX_PX = 4, 8


def _linea(lunghezza, angolo):
    l = int(lunghezza) | 1
    k = np.zeros((l, l), np.uint8)
    c = (l - 1) / 2
    dx, dy = np.cos(angolo) * c, np.sin(angolo) * c
    cv2.line(k, (int(round(c - dx)), int(round(c - dy))), (int(round(c + dx)), int(round(c + dy))), 1, 1)
    return k


def salda(muri, ppm, direzioni):
    """Chiude le piccole interruzioni delle linee: un buco di pochi pixel non deve far entrare
    la stanza dentro il muro. (Il programma precedente ispessiva tutti i muri; qui si uniscono
    solo due pezzi della stessa linea, così gradini, angoli e facce restano al loro posto.)"""
    l = int(round(min(PONTE_MAX_PX, max(PONTE_MIN_PX, PONTE_M * ppm)))) + 1
    m = 2 * l + 4
    q = np.pad(muri, m)
    out = q.copy()
    for a in direzioni:
        tratti = cv2.morphologyEx(q, cv2.MORPH_OPEN, _linea(1.5 * l, a))
        out |= cv2.morphologyEx(tratti, cv2.MORPH_CLOSE, _linea(l, a))
    return out[m:-m, m:-m]


OCCHIELLO_MAX_PX = 20         # il bianco chiuso dentro una lettera o un numero (4, 6, a, B...)


def unisci_occhielli(lab, st, sottile):
    """Il bianco dentro le lettere che toccano un muro è circondato dalla stanza quasi da ogni
    lato: fa parte della stanza (le celle dentro i muri invece la vedono da un lato solo)."""
    H, W = lab.shape
    piccoli = np.nonzero((np.maximum(st[:, 2], st[:, 3]) <= OCCHIELLO_MAX_PX) & (st[:, 4] >= 3))[0]
    r = sottile + 1
    cambi = []
    for i in piccoli:
        if i == 0:
            continue
        x, y, w, h, _ = st[i]
        x0, y0, x1, y1 = max(0, x - r), max(0, y - r), min(W, x + w + r), min(H, y + h + r)
        z = lab[y0:y1, x0:x1]
        m = (z == i).astype(np.uint8)
        fuori = cv2.dilate(m, np.ones((2 * r + 1,) * 2, np.uint8)) & (1 - cv2.dilate(m, np.ones((2 * r - 1,) * 2, np.uint8)))
        v = z[fuori > 0]
        v = v[v != i]
        if not len(v):
            continue
        k = np.bincount(v)
        k[0] = 0
        g = int(k.argmax())
        if k[g] >= 0.6 * len(v) and st[g, 4] > 20 * st[i, 4]:
            cambi.append((i, g))
    for i, g in cambi:
        x, y, w, h, _ = st[i]
        z = lab[y:y + h, x:x + w]
        z[z == i] = g
        st[i, 4] = 0
    return lab


def simboli_circolari(ink, dpi=200):
    """Riquadri (x0, y0, x1, y1) dei simboli rotondi, come la rosa dei venti (Nord): un
    cerchio di 8-45 mm sulla carta. I vani che stanno dentro non sono stanze."""
    mm = dpi / 25.4
    n, l, st, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if not (8 * mm <= max(w, h) <= 45 * mm) or min(w, h) < 0.8 * max(w, h):
            continue
        m = (l[y:y + h, x:x + w] == i).astype(np.uint8)
        cs, _ = cv2.findContours(np.pad(m, 1), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if not cs:
            continue
        c = max(cs, key=cv2.contourArea)
        _, r = cv2.minEnclosingCircle(c)
        if r > 0 and cv2.contourArea(c) / (np.pi * r * r) >= 0.8:
            out.append((int(x), int(y), int(x + w), int(y + h)))
    return out


def _dentro_simbolo(x, y, w, h, simboli, margine=2):
    return any(x >= a - margine and y >= b - margine and x + w <= c + margine and y + h <= d + margine
               for a, b, c, d in simboli)


def trova_vani(img, ppm, limiti=(), porte=True, scritte=()):
    """img: scansione in grigi; ppm: pixel per metro; limiti: linee tracciate dall'utente
    (liste di punti in pixel) che fanno da muro. Restituisce (vani, info)."""
    H, W = img.shape
    simboli = simboli_circolari((img < 128).astype(np.uint8))
    muri = muri_e_confini(img, ppm, limiti, porte, scritte)
    libero = (1 - muri).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(libero, connectivity=4)
    sottile = K.spessore_sottile((img < 128).astype(np.uint8))
    lab = unisci_occhielli(lab, st, sottile)
    m2 = st[:, 4] / ppm ** 2
    bordo = (st[:, 0] == 0) | (st[:, 1] == 0) | (st[:, 0] + st[:, 2] >= W) | (st[:, 1] + st[:, 3] >= H)
    bordo[0] = True     # etichetta 0 = muri

    # ---- esterno: tocca almeno 3 lati del riquadro del disegno
    ys, xs = np.nonzero(muri)
    info = {'esterno': None, 'intestazione': 0}
    esterno = -1
    if len(xs):
        bx0, bx1, by0, by1 = xs.min(), xs.max(), ys.min(), ys.max()
        tol_x, tol_y = 0.03 * (bx1 - bx0), 0.03 * (by1 - by0)
        candidati = []
        for i in range(1, n):
            if bordo[i]:
                continue
            x, y, w, h, a = st[i]
            lati = int(x - bx0 <= tol_x) + int(bx1 - (x + w) <= tol_x) + int(y - by0 <= tol_y) + int(by1 - (y + h) <= tol_y)
            if lati >= 3 and w > 0.4 * (bx1 - bx0) and h > 0.4 * (by1 - by0):
                # l'esterno contiene l'edificio; una stanza sola (un box, una cantina) no
                dentro = (st[:, 0] > x) & (st[:, 1] > y) & (st[:, 0] + st[:, 2] < x + w) & (st[:, 1] + st[:, 3] < y + h)
                dentro[0] = False
                if st[dentro, 4].sum() >= 0.03 * a or a > 0.35 * W * H:
                    candidati.append((a, i))
        if candidati:
            esterno = max(candidati)[1]
            x, y, w, h, _ = st[esterno]
            info['esterno'] = (int(x), int(y), int(x + w), int(y + h))

    def fuori_disegno(i):
        if esterno < 0:
            return False
        ex0, ey0, ex1, ey1 = info['esterno']
        x, y, w, h, _ = st[i]
        ix = max(0, min(x + w, ex1) - max(x, ex0))
        iy = max(0, min(y + h, ey1) - max(y, ey0))
        return ix * iy < 0.5 * w * h

    larghezze = {}
    lunghezze = st[:, [2, 3]].max(1) / ppm

    def largh(i):
        if i not in larghezze:
            x, y, w, h, _ = st[i]
            larghezze[i] = _larghezza_px((lab[y:y + h, x:x + w] == i).astype(np.uint8)) / ppm
        return larghezze[i]

    # ---- scale interne: frammenti piccoli (gradini) raggruppati
    usati = np.zeros(n, bool)
    vani = []
    frammenti = [i for i in range(1, n)
                 if not bordo[i] and i != esterno and m2[i] < GRADINO_MAX_M2
                 and lunghezze[i] <= GRADINO_MAX_M and m2[i] * ppm ** 2 >= 2 and largh(i) < MIN_LARGH]
    if frammenti:
        fm = np.isin(lab, frammenti).astype(np.uint8)
        ker = cv2.getStructuringElement(cv2.MORPH_RECT, (CHIUSURA_SCALA_PX, CHIUSURA_SCALA_PX))
        chiuso = cv2.morphologyEx(fm, cv2.MORPH_CLOSE, ker)
        ng, lg, sg, _ = cv2.connectedComponentsWithStats(chiuso, connectivity=8)
        for g in range(1, ng):
            x, y, w, h, a = sg[g]
            sotto = lg[y:y + h, x:x + w] == g
            ids = np.unique(lab[y:y + h, x:x + w][sotto & (fm[y:y + h, x:x + w] > 0)])
            ids = [i for i in ids if i in set(frammenti)]
            if len(ids) < SCALA_MIN_FRAMMENTI:
                continue
            m = _riempi_buchi_piccoli(sotto.astype(np.uint8), 0.5 * w * h)
            area = m.sum() / ppm ** 2
            if area < SCALA_MIN_M2 or m.sum() < 0.45 * w * h or min(w, h) / ppm < 0.8:
                continue
            if _dentro_simbolo(x, y, w, h, simboli):
                continue
            if esterno >= 0 and _frazione_attorno(m, x, y, lab, esterno) > 0.4:
                continue        # rosa dei venti, scale esterne, retini fuori dall'edificio
            # i gradini coprono il vano: le linee interne sono ormai dentro la maschera
            vani.append(VanoPixel(m, int(x), int(y), 'scala'))
            usati[ids] = True

    # ---- vani normali e piccoli
    for i in range(1, n):
        if bordo[i] or i == esterno or usati[i] or m2[i] < MIN_M2:
            continue
        if fuori_disegno(i):
            info['intestazione'] += 1
            continue
        if largh(i) < MIN_LARGH:
            continue
        x, y, w, h, _ = st[i]
        if _dentro_simbolo(x, y, w, h, simboli):
            info['simboli'] = info.get('simboli', 0) + 1
            continue
        m = (lab[y:y + h, x:x + w] == i).astype(np.uint8)
        m = _riempi_buchi_piccoli(m, RIEMPI_PILASTRI_M2 * ppm ** 2)
        if _parte_larga(m, MIN_LARGH / 2 * ppm) < PARTE_LARGA_MIN:
            continue            # interno di un muro che si allarga solo in un angolo
        tipo = 'piccolo' if m2[i] < SOGLIA_PICCOLO else 'vano'
        vani.append(VanoPixel(m, int(x), int(y), tipo))

    # una scala unita a un vano già trovato (pezzo di scala largo) viene fusa nella scala
    scale = [v for v in vani if v.tipo == 'scala']
    if scale:
        tenuti = []
        for v in vani:
            if v.tipo in ('vano', 'piccolo') and v.pixel / ppm ** 2 < GRADINO_MAX_M2:
                fusa = False
                for s in scale:
                    if _dentro(v, s, 3) >= 0.7:
                        _fondi(s, v, CHIUSURA_SCALA_PX)
                        fusa = True
                        break
                if fusa:
                    continue
            tenuti.append(v)
        vani = tenuti

    # ---- cortili: confinano con l'esterno attraverso una sola linea sottile
    if esterno >= 0:
        ker = np.ones((2 * ANELLO_CORTILE_PX + 1,) * 2, np.uint8)
        r = ANELLO_CORTILE_PX
        for v in vani:
            if v.tipo != 'vano':
                continue
            h, w = v.maschera.shape
            x0, y0 = max(0, v.x - r), max(0, v.y - r)
            x1, y1 = min(W, v.x + w + r), min(H, v.y + h + r)
            m = np.zeros((y1 - y0, x1 - x0), np.uint8)
            m[v.y - y0:v.y - y0 + h, v.x - x0:v.x - x0 + w] = v.maschera
            anello = cv2.dilate(m, ker) & (1 - m)
            ext = (lab[y0:y1, x0:x1] == esterno) & (anello > 0)
            # frazione del contorno che vede l'esterno oltre una linea sottile
            cont = cv2.dilate(ext.astype(np.uint8), ker) & m
            bordo_v = m & (1 - cv2.erode(m, np.ones((3, 3), np.uint8)))
            if bordo_v.sum() and (cont & bordo_v).sum() / bordo_v.sum() > SOGLIA_CORTILE:
                v.tipo = 'cortile'
    info['ppm'] = ppm
    info['sottile'] = sottile
    return vani, info


def _frazione_attorno(m, x, y, lab, etichetta, r=ANELLO_CORTILE_PX + 2):
    """Frazione dell'anello attorno alla maschera m (in x,y) che appartiene a `etichetta`."""
    H, W = lab.shape
    h, w = m.shape
    x0, y0, x1, y1 = max(0, x - r), max(0, y - r), min(W, x + w + r), min(H, y + h + r)
    g = np.zeros((y1 - y0, x1 - x0), np.uint8)
    g[y - y0:y - y0 + h, x - x0:x - x0 + w] = m
    anello = cv2.dilate(g, np.ones((2 * r + 1,) * 2, np.uint8)) & (1 - g)
    tot = anello.sum()
    return float(((lab[y0:y1, x0:x1] == etichetta) & (anello > 0)).sum() / tot) if tot else 0.0


def _dentro(a, b, margine):
    """Frazione del riquadro di a che cade nel riquadro di b (allargato di margine)."""
    ah, aw = a.maschera.shape
    bh, bw = b.maschera.shape
    ix = max(0, min(a.x + aw, b.x + bw + margine) - max(a.x, b.x - margine))
    iy = max(0, min(a.y + ah, b.y + bh + margine) - max(a.y, b.y - margine))
    return ix * iy / (aw * ah)


def _fondi(s, v, chiusura):
    x0, y0 = min(s.x, v.x), min(s.y, v.y)
    x1 = max(s.x + s.maschera.shape[1], v.x + v.maschera.shape[1])
    y1 = max(s.y + s.maschera.shape[0], v.y + v.maschera.shape[0])
    m = np.zeros((y1 - y0, x1 - x0), np.uint8)
    for q in (s, v):
        h, w = q.maschera.shape
        m[q.y - y0:q.y - y0 + h, q.x - x0:q.x - x0 + w] |= q.maschera
    ker = cv2.getStructuringElement(cv2.MORPH_RECT, (chiusura, chiusura))
    m = cv2.morphologyEx(np.pad(m, chiusura), cv2.MORPH_CLOSE, ker)[chiusura:-chiusura, chiusura:-chiusura]
    s.maschera, s.x, s.y = _riempi_buchi_piccoli(m, 0.5 * m.size), x0, y0
