"""Riconoscimento dei vani sulla scansione (componenti connesse dello spazio libero).

Ogni vano trovato ha un tipo:
  'vano'     stanza normale
  'scala'    scala interna (tanti gradini raggruppati in un unico vano)
  'piccolo'  vano sotto 1 m² (ripostigli, cavedi, ma anche pilastri vuoti)
  'cortile'  probabile area esterna o cortile: separata dall'esterno da una sola linea sottile
Intestazione (cartiglio) ed esterno del disegno vengono scartati.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import cv2

from . import aperture as A
from .ante import porte_con_anta
from .sovrapposte import linee_sovrapposte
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
CORNICE_ESTERNO = 0.10  # uno spazio lungo la cornice per più di questa parte del suo perimetro è l'esterno


@dataclass(eq=False)
class VanoPixel:
    maschera: np.ndarray   # ritaglio binario
    x: int
    y: int
    tipo: str = 'vano'

    @property
    def pixel(self):
        return int(self.maschera.sum())


def inchiostro(img):
    """Pixel disegnati. Le scansioni in bianco e nero sono già nette; in quelle in grigi una
    linea sottile può essere solo grigia: conta il contrasto con la carta lì attorno."""
    scuro = img < 128
    if ((img >= 128) & (img < 225)).sum() <= 0.02 * max(1, scuro.sum()):
        return scuro.astype(np.uint8)
    # tono della carta, zona per zona (anche con ombre o fondo grigio)
    q = 8
    piccola = cv2.resize(img, (max(1, img.shape[1] // q), max(1, img.shape[0] // q)), interpolation=cv2.INTER_AREA)
    carta = cv2.blur(cv2.dilate(piccola, np.ones((9, 9), np.uint8)), (9, 9))
    carta = np.maximum(carta, 0.7 * float(np.median(piccola)))
    carta = cv2.resize(carta.astype(np.float32), (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)
    forte = (img < 0.62 * carta).astype(np.uint8)
    debole = (img < 0.84 * carta).astype(np.uint8)
    # il grigio accanto a una linea scura è solo la sua sfumatura e non deve ingrossarla: vale
    # solo dove la carta torna più chiara da tutti e due i lati (al centro di una linea) o dove è
    # scuro almeno la metà del punto più scuro lì attorno (linee grigie larghe, angoli)
    f = np.pad(img, 2, mode='edge').astype(np.int16)
    c = f[2:-2, 2:-2]
    cresta = (np.minimum(f[2:-2, :-4], f[2:-2, 4:]) - c > 18) | (np.minimum(f[:-4, 2:-2], f[4:, 2:-2]) - c > 18)
    minimo = cv2.erode(img, np.ones((5, 5), np.uint8)).astype(np.float32)
    corpo = (carta - img) >= 0.5 * (carta - minimo)
    tenue = debole & (cresta | corpo).astype(np.uint8)
    n, l, st, _ = cv2.connectedComponentsWithStats(forte | tenue, connectivity=8)
    tieni = np.maximum(st[:, 2], st[:, 3]) >= 6
    tieni[0] = False
    return tieni[l].astype(np.uint8)


TRATTEGGIO_MAX_M = 1.6         # un trattino di una linea tratteggiata non è più lungo di così
SPIGOLO_VUOTO_M = 0.4          # dallo spigolo la linea riprende subito: oltre c'è una porta o un corridoio
PEZZO_VUOTO_M = 0.2
SFALSATO_PX = 3.0
_ANGOLI = np.radians(np.arange(0, 90, 5))


def _bracci(xs, ys):
    """Lo spigolo di una linea tratteggiata è un trattino piegato (L, T): i suoi due bracci dritti
    come [(cx, cy, dx, dy, da, a, lunghezza)]. Vuoto se la macchia è fatta in un altro modo."""
    x0, y0 = xs.mean(), ys.mean()
    migliore = None
    for t in _ANGOLI:
        u = (xs - x0) * np.cos(t) + (ys - y0) * np.sin(t)
        v = (ys - y0) * np.cos(t) - (xs - x0) * np.sin(t)
        fasce = []
        for lungo, largo in ((u, v), (v, u)):
            c = np.round(largo - largo.min()).astype(int)
            q = np.convolve(np.bincount(c, minlength=3), np.ones(3), 'valid')
            fasce.append((c >= q.argmax()) & (c <= q.argmax() + 2))
        coperti = (fasce[0] | fasce[1]).mean()
        if migliore is None or coperti > migliore[0]:
            migliore = coperti, t, u, v, fasce
    coperti, t, u, v, fasce = migliore
    if coperti < 0.85:
        return []
    out = []
    for f, lungo, largo, a in ((fasce[0], u, v, t), (fasce[1], v, u, t + np.pi / 2)):
        l = np.sort(lungo[f])
        if len(l) < 5 or np.diff(l).max() > 2.1 or np.ptp(l) + 1 < 5:
            continue
        dx, dy, m, w = np.cos(a), np.sin(a), (l[0] + l[-1]) / 2, largo[f].mean()
        if a > t:
            w = -w                     # il secondo asse, girato di 90°, ha il traverso rovesciato
        lun = l[-1] - l[0] + 1
        out.append((x0 + m * dx - w * dy, y0 + m * dy + w * dx, dx, dy, -lun / 2 + 0.5, lun / 2 - 0.5, lun))
    return out if len(out) == 2 else []


def _prosegue(ink, x, y, dx, dy, g):
    """Vero se dal punto (x, y) l'inchiostro continua in linea per almeno g pixel."""
    H, W = ink.shape
    for t in np.arange(0, g, 1.0):
        if not any(0 <= iy < H and 0 <= ix < W and ink[iy, ix] for ix, iy in
                   ((int(round(x + dx * t - s * dy)), int(round(y + dy * t + s * dx))) for s in (0, 1, -1))):
            return False
    return True


def _riprende_subito(ink, x, y, dx, dy, g):
    """Il punto in cui la linea riprende, al massimo a g pixel dal capo di un trattino."""
    H, W = ink.shape
    for t in np.arange(1.5, g + 1.5, 0.5):
        for s in (0, 1, -1):
            ix, iy = int(round(x + dx * t - s * dy)), int(round(y + dy * t + s * dx))
            if 0 <= ix < W and 0 <= iy < H and ink[iy, ix]:
                return x + dx * t, y + dy * t
    return None


def unisci_tratteggi(ink, ppm, dpi=200, intere=False, scritte=()):
    """Le linee tratteggiate (finestre, confini, muri di altre unità) diventano continue: trattini
    dritti, sottili, sulla stessa retta e con intervalli regolari. Restituisce le linee aggiunte
    (intere: anche la parte che passa sui trattini). Dentro le parole lette con l'OCR (scritte)
    valgono solo i trattini dritti in fila: una L o una T non è uno spigolo."""
    out = np.zeros_like(ink)
    n, lab, st, cen = cv2.connectedComponentsWithStats(ink, connectivity=8)
    lmax = max(TRATTEGGIO_MAX_M * ppm, 12 * dpi / 25.4)
    dim = np.maximum(st[:, 2], st[:, 3])
    trat = []
    parole = [(x0, y0, x1, y1) for x0, y0, x1, y1 in scritte if max(x1 - x0, y1 - y0) >= 1.6 * min(x1 - x0, y1 - y0)]

    def in_parola(x, y):
        return any(x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1 for x0, y0, x1, y1 in parole)
    for i in np.nonzero((dim >= 5) & (dim <= lmax))[0]:
        if i == 0:
            continue
        x, y, w, h, a = st[i]
        ys, xs = np.nonzero(lab[y:y + h, x:x + w] == i)
        xs, ys = xs + x, ys + y
        t = 0.5 * np.arctan2(2 * np.cov(xs, ys)[0, 1], np.var(xs) - np.var(ys))
        dx, dy = np.cos(t), np.sin(t)
        u = (xs - cen[i][0]) * dx + (ys - cen[i][1]) * dy
        v = (ys - cen[i][1]) * dx - (xs - cen[i][0]) * dy
        lun, spe = np.ptp(u) + 1, np.ptp(v) + 1
        if spe > 6 and a <= 4 * (w + h):
            if not in_parola(*cen[i]):
                trat += [b + (True,) for b in _bracci(xs, ys)]
            continue
        if spe > 6 or lun < (1.5 if spe <= 3 else 1.8) * spe or a < 0.6 * lun * min(spe, 2):
            continue
        trat.append((cen[i][0], cen[i][1], dx, dy, u.min(), u.max(), lun, False))
    if len(trat) < 2:
        return out
    T = np.array(trat, float)
    piegati = T[:, 7] > 0
    # ogni trattino guarda il più vicino in avanti e indietro sulla propria retta
    vicino = np.full((len(T), 2), -1)
    salto = np.full((len(T), 2), np.inf)
    sfalsato = np.full((len(T), 2), -1)
    for i, (cx, cy, dx, dy, u0, u1, lun, piega) in enumerate(T):
        ex, ey = T[:, 0] - cx, T[:, 1] - cy
        u, v = ex * dx + ey * dy, np.abs(ey * dx - ex * dy)
        storto = np.abs(T[:, 2] * dy - T[:, 3] * dx)
        simili = (storto <= np.maximum(0.06, 2.0 / np.minimum(lun, T[:, 6])))
        simili &= (T[:, 6] <= 6 * lun) & (lun <= 6 * T[:, 6])
        simili[i] = False
        ok = simili & (v <= 1.5 + 0.02 * np.abs(u))
        for k, verso in enumerate((1, -1)):
            capo = u1 if verso == 1 else -u0
            g = verso * u - T[:, 6] / 2 - capo
            buono = ok & (g <= np.minimum(2.0 * np.maximum(lun, T[:, 6]), 0.5 * lmax))
            buono &= ~(piegati | (piega > 0)) | (g <= np.minimum(np.maximum(lun, T[:, 6]), SPIGOLO_VUOTO_M * ppm))
            # i trattini delle due linee di un muro sono sfalsati e un poco accavallati: se non c'è
            # di meglio la linea riprende da quelli
            quasi = simili & (v <= SFALSATO_PX) & (verso * u > 0) & (g > -min(3, 0.3 * lun)) & (g <= PEZZO_VUOTO_M * ppm)
            if quasi.any():
                sfalsato[i, k] = int(np.where(quasi, np.abs(g), np.inf).argmin())
            buono &= g > 0
            if (buono & ~piegati).any():          # gli spigoli solo dove mancano trattini dritti
                buono &= ~piegati
            if buono.any():
                j = int(np.where(buono, g, np.inf).argmin())
                vicino[i, k], salto[i, k] = j, g[j]
    H, W = ink.shape
    for i, (cx, cy, dx, dy, u0, u1, lun, _) in enumerate(T):
        if (vicino[i] < 0).all() and (sfalsato[i] < 0).all():
            if intere or in_parola(cx, cy):       # serve solo per sapere dove ci sono muri veri
                continue
            # un solo trattino fra due pezzi di muro che riprendono subito, da una parte e dall'altra
            g = min(lun, PEZZO_VUOTO_M * ppm)
            capi = [_riprende_subito(ink, cx + v * dx * c, cy + v * dy * c, v * dx, v * dy, g) for v, c in ((1, u1), (-1, -u0))]
            # e di là la linea continua davvero nella stessa direzione (non è un «=» fra due lettere)
            if all(capi) and all(_prosegue(ink, *q, v * dx, v * dy, max(4, 0.5 * lun)) for q, v in zip(capi, (1, -1))):
                cv2.line(out, *(tuple(int(round(z)) for z in q) for q in capi), 1, 2, lineType=cv2.LINE_8)
            continue
        for k, verso in enumerate((1, -1)):
            capo = u1 if verso == 1 else -u0
            px, py = cx + verso * dx * capo, cy + verso * dy * capo
            j = vicino[i, k]
            if j >= 0:
                qx, qy = T[j, 0], T[j, 1]
            else:
                # ultimo trattino: la linea arriva fino al muro, se è lì vicino
                g = 1.6 * salto[i][1 - k] + 2 if np.isfinite(salto[i][1 - k]) else 0
                t = np.arange(2, g, 0.5)
                ix, iy = (px + verso * dx * t).astype(int), (py + verso * dy * t).astype(int)
                dentro = (ix >= 0) & (iy >= 0) & (ix < W) & (iy < H)
                tocca = np.nonzero(ink[iy[dentro], ix[dentro]])[0]
                if len(tocca):
                    qx, qy = ix[dentro][tocca[0]], iy[dentro][tocca[0]]
                elif sfalsato[i, k] >= 0:
                    qx, qy = T[sfalsato[i, k], 0], T[sfalsato[i, k], 1]
                else:
                    continue
            cv2.line(out, (int(round(px)), int(round(py))), (int(round(qx)), int(round(qy))), 1, 2, lineType=cv2.LINE_8)
    return out if intere else out & (1 - ink)


def _muri_a_trattini(ink, tratteggi):
    """Macchie fatte soprattutto di trattini uniti in linea: sono muri, anche se piccole come una
    lettera."""
    n, S = cv2.connectedComponents(ink, connectivity=8)
    vicino = cv2.dilate(tratteggi, np.ones((3, 3), np.uint8)) & ink
    si = np.bincount(S.ravel(), vicino.ravel(), n) >= 0.6 * np.bincount(S.ravel(), minlength=n)
    si[0] = False
    return si[S].astype(np.uint8)


RIGA_DRITTA_MM = 30            # nessuna scritta forma un tratto dritto continuo così lungo


def su_riga_dritta(ink, dpi=200):
    """Pixel che stanno su un tratto dritto e lungo: pezzi di muro, anche se la scansione li ha
    ridotti in briciole che da sole sembrerebbero lettere."""
    return _tratti_lunghi(ink, RIGA_DRITTA_MM * dpi / 25.4)


def separa_testo(ink, dritti=None):
    """Toglie dall'inchiostro le componenti piccole (testo, numeri, pilastri isolati).
    dritti: risultato di su_riga_dritta, per non togliere le briciole dei muri."""
    n, l, st, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    w, h = st[:, 2], st[:, 3]
    piccole = (np.maximum(w, h) <= TESTO_MAX_PX) & (np.minimum(w, h) >= TESTO_MIN_PX)
    piccole[0] = False
    if dritti is not None:
        piccole &= np.bincount(l.ravel(), dritti.ravel(), n) < 0.7 * st[:, 4]
    # un pezzetto dritto in continuazione di un muro, oltre una piccola interruzione, è muro
    grandi = (~piccole)[l] & (ink > 0)
    vicino = cv2.dilate(grandi.astype(np.uint8), np.ones((7, 7), np.uint8))
    for i in np.unique(l[(vicino > 0) & piccole[l]]):
        x, y, a, b, area = st[i]
        m = (l[y:y + b, x:x + a] == i).astype(np.uint8)
        dritti = np.zeros_like(m)
        q = np.pad(m, 9)
        for k in (np.ones((1, 9), np.uint8), np.ones((9, 1), np.uint8)):
            dritti |= cv2.morphologyEx(q, cv2.MORPH_OPEN, k)[9:-9, 9:-9]
        if dritti.sum() >= 0.85 * area:
            piccole[i] = False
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


def muri_e_confini(img, ppm, limiti=(), porte=True, scritte=(), dpi=200):
    """Maschera dei muri usata per trovare i vani: inchiostro senza testo, più le linee
    tracciate dall'utente (limiti, in pixel) e le chiusure dei varchi delle porte.
    scritte: riquadri (x0, y0, x1, y1, in pixel) delle parole lette con l'OCR.
    dpi: pixel per pollice del foglio originale (meno di 200 se è stato stampato ridotto)."""
    ink = inchiostro(img)
    for x0, y0, x1, y1 in simboli_circolari(ink, dpi):      # la rosa dei venti non è un muro
        ink[y0:y1, x0:x1] = 0
    if porte and ppm >= PORTE_MIN_PPM:
        direzioni = K.direzioni_principali([(1 - ink).astype(np.uint8)], ppm)
        ink = ink & (1 - linee_sovrapposte(ink, ppm, direzioni))
        ante, chiusure, _ = porte_con_anta(ink, ppm, scritte, direzioni,
                                           lambda m: unisci_tratteggi(m, ppm, dpi, scritte=scritte))
        ink = (ink & (1 - ante)) | chiusure
    tratteggi = unisci_tratteggi(ink, ppm, dpi, intere=True, scritte=scritte)
    ink |= tratteggi
    dritti = su_riga_dritta(ink, dpi) | _muri_a_trattini(ink, tratteggi)
    muri, _ = separa_testo(ink, dritti)
    muri = togli_blocchi_di_testo(togli_scritte(muri, scritte, dpi=dpi), dpi, dritti=dritti)
    for linea in limiti:
        pts = np.round(np.asarray(linea, np.float64)).astype(np.int32)
        if len(pts) >= 2:
            cv2.polylines(muri, [pts], False, 1, 2, lineType=cv2.LINE_8)
    muri = togli_retini(muri, ppm, K.spessore_sottile(ink), dpi)
    direzioni = K.direzioni_principali([(1 - muri).astype(np.uint8)], ppm)
    if porte and ppm >= PORTE_MIN_PPM:
        muri = A.togli_pilastrini(muri, ppm, direzioni)
    muri = salda(muri, ppm, direzioni)
    if porte and ppm >= PORTE_MIN_PPM:
        muri = chiudi_portoni(A.chiudi_porte(muri, ppm, direzioni), ppm, direzioni)
    return chiudi_crepe(muri, ppm)


SCRITTA_MAX_ALTEZZA_MM = 7     # una parola più alta di così non è una scritta di stanza


def _tratti_lunghi(m, lunghezza, angoli=24, tollerante=True):
    """Pixel di m che stanno su un tratto dritto lungo almeno `lunghezza` pixel: i muri, non
    le lettere."""
    if tollerante and lunghezza >= 40:
        # a metà risoluzione: una linea obliqua della scansione è seghettata, non perfetta al pixel
        h, w = m.shape
        q = np.pad(m, ((0, h % 2), (0, w % 2)))
        q = np.maximum(np.maximum(q[::2, ::2], q[1::2, ::2]), np.maximum(q[::2, 1::2], q[1::2, 1::2]))
        l = _tratti_lunghi(np.ascontiguousarray(q), lunghezza / 2, max(angoli, int(np.pi * lunghezza / 8)))
        l = np.repeat(np.repeat(l, 2, 0), 2, 1)[:h, :w]
        return cv2.dilate(l, np.ones((3, 3), np.uint8)) & m
    r = int(np.ceil(lunghezza / 2))
    q = np.pad(m, r + 1)
    out = np.zeros_like(q)
    for a in np.arange(angoli) * np.pi / angoli:
        k = np.zeros((2 * r + 1,) * 2, np.uint8)
        dx, dy = np.cos(a) * r, np.sin(a) * r
        cv2.line(k, (int(round(r - dx)), int(round(r - dy))), (int(round(r + dx)), int(round(r + dy))), 1, 1)
        out |= cv2.morphologyEx(q, cv2.MORPH_OPEN, k)
    return out[r + 1:-r - 1, r + 1:-r - 1]


SCRITTA_MAX_ATTRAVERSAMENTI = 5   # linee che escono dal riquadro di una parola


def _attraversamenti(muri, a, c, b, d):
    """Quante linee attraversano il bordo del riquadro: una parola è isolata o tocca un muro,
    i gradini di una scala continuano fuori tutti quanti."""
    giro = np.concatenate([muri[c, a:b], muri[c:d, b - 1], muri[d - 1, a:b][::-1], muri[c:d, a][::-1]]) > 0
    return int((giro & ~np.roll(giro, 1)).sum())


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
        if _attraversamenti(muri, a, c, b, d) >= SCRITTA_MAX_ATTRAVERSAMENTI:
            continue            # gradini o righe che l'OCR ha preso per lettere («IIII»)
        # si guarda anche attorno: un muro che attraversa il riquadro continua fuori
        l = 1.6 * alta + 2 * margine
        g = int(np.ceil(l))
        a2, b2, c2, d2 = max(0, a - g), min(W, b + g), max(0, c - g), min(H, d + g)
        lunghi = _tratti_lunghi(muri[c2:d2, a2:b2], l)[c - c2:d - c2, a - a2:b - a2]
        out[c:d, a:b] &= cv2.dilate(lunghi, np.ones((3, 3), np.uint8))
    return out


BLOCCO_TESTO_MAX_MM = 5       # altezza massima di una scritta con le lettere attaccate fra loro


def _sembra_testo(m, dpi=200):
    """Una macchia bassa fatta quasi solo di tratti corti: lettere attaccate fra loro. Un pezzo
    di muro invece, anche corto, è un tratto dritto per tutta la sua lunghezza."""
    ys, xs = np.nonzero(m)
    _, (p, q), _ = cv2.minAreaRect(np.column_stack([xs, ys]).astype(np.float32))
    alta, lunga = min(p, q) + 1, max(p, q) + 1
    if not 6 <= alta <= BLOCCO_TESTO_MAX_MM * dpi / 25.4 or not 1.2 * alta <= lunga <= 12 * alta or m.sum() > 0.85 * alta * lunga:
        return False
    return _tratti_lunghi(m, min(2.0, 0.9 * lunga / alta) * alta if lunga < 2.2 * alta else 2 * alta,
                          tollerante=False).sum() < 0.55 * m.sum()


def togli_blocchi_di_testo(muri, dpi=200, dritti=None):
    """Toglie le scritte con le lettere attaccate fra loro (una macchia sola): isolate, oppure
    attaccate a un muro in un punto solo."""
    mm = dpi / 25.4
    out = muri.copy()
    n, lab, st, _ = cv2.connectedComponentsWithStats(muri, connectivity=8)
    for k in range(1, n):
        x, y, w, h, a = st[k]
        if max(w, h) <= TESTO_MAX_PX or max(w, h) > 60 * mm or a > 0.85 * w * h:
            continue
        m = (lab[y:y + h, x:x + w] == k).astype(np.uint8)
        if dritti is not None and (dritti[y:y + h, x:x + w] & m).sum() >= 0.7 * a:
            continue
        if _sembra_testo(m, dpi):
            out[y:y + h, x:x + w] &= 1 - m
    # scritte che toccano un muro: ciò che resta togliendo i tratti lunghi
    lunghi = _tratti_lunghi(out, 9 * mm)
    resto = out & (1 - cv2.dilate(lunghi, np.ones((3, 3), np.uint8)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(resto, connectivity=8)
    for k in range(1, n):
        x, y, w, h, a = st[k]
        if max(w, h) < 2.5 * mm or max(w, h) > 25 * mm or a > 0.85 * w * h or a < 40:
            continue
        x0, y0 = max(0, x - 2), max(0, y - 2)
        m = (lab[y0:y + h + 2, x0:x + w + 2] == k).astype(np.uint8)
        if not _sembra_testo(m, dpi):
            continue
        if dritti is not None and (dritti[y0:y + h + 2, x0:x + w + 2] & m).sum() >= 0.7 * a:
            continue
        attorno = cv2.dilate(m, np.ones((5, 5), np.uint8)) & (1 - m) & out[y0:y + h + 2, x0:x + w + 2]
        if cv2.connectedComponents(attorno, connectivity=8)[0] - 1 <= 1:
            out[y0:y + h + 2, x0:x + w + 2] &= 1 - m
    return out


PONTE_M = 0.12                # interruzioni del muro più corte di così sono difetti del disegno
PONTE_MIN_PX, PONTE_MAX_PX = 4, 8
CREPA_MIN_M2 = 2.0            # una crepa conta se mette in comunicazione due aree più grandi di così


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


def chiudi_crepe(muri, ppm):
    """Un muro sbriciolato dalla scansione può avere una fessura di un pixel o due: non è un
    passaggio. Si chiude solo se è l'unico collegamento fra due aree grandi."""
    chiusi = cv2.morphologyEx(np.pad(muri, 2), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))[2:-2, 2:-2]
    crepe = chiusi & (1 - muri)
    n, lab, st, _ = cv2.connectedComponentsWithStats((1 - chiusi).astype(np.uint8), connectivity=4)
    grandi = st[:, 4] >= CREPA_MIN_M2 * ppm ** 2
    grandi[0] = False
    if grandi.sum() < 2:
        return muri
    grande = grandi[lab]
    # crepe e celle piccole (l'interno del muro) che si toccano: arrivano a due aree grandi?
    ng, lg = cv2.connectedComponents(((1 - muri) * ~grande).astype(np.uint8), connectivity=4)
    coppie = []
    for a, b in (((slice(1, None), slice(None)), (slice(None, -1), slice(None))),
                 ((slice(None), slice(1, None)), (slice(None), slice(None, -1)))):
        for u, v in ((a, b), (b, a)):
            t = (lg[u] > 0) & grande[v]
            coppie.append(np.stack([lg[u][t], lab[v][t]], 1))
    coppie = np.unique(np.concatenate(coppie), axis=0)
    ponte = np.bincount(coppie[:, 0], minlength=ng) >= 2
    ponte[0] = False
    return muri | (crepe & ponte[lg]).astype(np.uint8)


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
    # nelle scansioni in grigio il cerchio può avere piccole interruzioni
    ink = cv2.morphologyEx(np.pad(ink, 2), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))[2:-2, 2:-2]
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


def _esterno(muri, st, bordo, H, W):
    """Etichetta dello spazio attorno all'edificio (-1 se è quello che tocca il bordo del
    foglio): arriva ad almeno 3 lati del riquadro del disegno."""
    ys, xs = np.nonzero(muri.any(1))[0], np.nonzero(muri.any(0))[0]
    if not len(xs):
        return -1
    bx0, bx1, by0, by1 = xs[0], xs[-1], ys[0], ys[-1]
    tol_x, tol_y = 0.03 * (bx1 - bx0), 0.03 * (by1 - by0)
    candidati = []
    for i in range(1, len(st)):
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
    return max(candidati)[1] if candidati else -1


def _cornice(ink):
    """Riquadro (x0, y0, x1, y1) della cornice del disegno: un grande rettangolo in squadra col
    foglio con i quattro lati tracciati. None se non c'è."""
    H, W = ink.shape
    d = cv2.dilate(ink, np.ones((3, 3), np.uint8)) > 0

    def linee(conta, minimo):
        v = np.nonzero(conta >= minimo)[0]
        return [int(g.mean()) for g in np.split(v, np.nonzero(np.diff(v) > 3)[0] + 1)] if len(v) else []

    righe, colonne = linee(d.sum(1), 0.5 * W), linee(d.sum(0), 0.4 * H)
    migliore = None
    for i, y0 in enumerate(righe):
        for y1 in righe[i + 1:]:
            if y1 - y0 < 0.4 * H:
                continue
            for j, x0 in enumerate(colonne):
                for x1 in colonne[j + 1:]:
                    if x1 - x0 < 0.5 * W:
                        continue
                    lati = (d[y0, x0:x1], d[y1, x0:x1], d[y0:y1, x0], d[y0:y1, x1])
                    # il più piccolo che va bene: quello esterno può comprendere l'intestazione
                    if min(float(q.mean()) for q in lati) >= 0.9:
                        a = (x1 - x0) * (y1 - y0)
                        if migliore is None or a < migliore[0]:
                            migliore = (a, (x0, y0, x1, y1))
    return migliore and migliore[1]


def _sul_bordo(st, H, W):
    b = (st[:, 0] == 0) | (st[:, 1] == 0) | (st[:, 0] + st[:, 2] >= W) | (st[:, 1] + st[:, 3] >= H)
    b[0] = True         # etichetta 0 = muri
    return b


PORTE_MIN_PPM = 10            # sotto (1:1000 e oltre) una porta è grande pochi pixel: non è disegnata
PORTONE_MAX_M = 3.6           # varco verso l'esterno: portoni, garage, vetrine


def chiudi_portoni(muri, ppm, direzioni):
    """Chiude i varchi larghi fra due teste di muro allineate quando dall'altra parte c'è
    l'esterno: senza, un garage col portone aperto non sarebbe un vano. Il varco si chiude solo
    se così si separa davvero un vano dall'esterno; fra due stanze interne resta aperto."""
    H, W = muri.shape

    def spazi(m):
        n, lab, st, _ = cv2.connectedComponentsWithStats((1 - m).astype(np.uint8), connectivity=4)
        fuori = _sul_bordo(st, H, W)
        e = _esterno(m, st, fuori, H, W)
        if e >= 0:
            fuori[e] = True
        return lab, st, fuori

    lab, st, fuori = spazi(muri)
    aperto = fuori[lab] & (muri == 0)
    ys, xs = np.nonzero(muri)
    if not len(xs):
        return muri
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    lato = int(np.hypot(x1 - x0, y1 - y0)) + 8
    strisce = []
    for a in direzioni[:4]:
        c, s = np.cos(a), np.sin(a)
        # foglio ruotato: il varco cercato è orizzontale
        M = np.array([[c, s, lato / 2 - c * cx - s * cy], [-s, c, lato / 2 + s * cx - c * cy]])
        dritto = min(abs(c), abs(s)) < 1e-3
        if dritto:
            M[:, 2] = np.round(M[:, 2])
        R = cv2.warpAffine(muri, M, (lato, lato), flags=cv2.INTER_NEAREST if dritto else cv2.INTER_LINEAR)
        if not dritto:
            R = (cv2.warpAffine((muri * 255).astype(np.uint8), M, (lato, lato)) > 90).astype(np.uint8)
        inv = cv2.invertAffineTransform(M)
        for u0, v0, u1, v1 in _varchi(R, ppm):
            q = np.array([[u0, v0, 1], [u1, v0, 1], [u1, v1, 1], [u0, v1, 1]], float) @ inv.T
            m = q.mean(0).astype(int)
            if 0 <= m[0] < W and 0 <= m[1] < H and aperto[m[1], m[0]]:
                strisce.append(np.round(q).astype(np.int32))
    if not strisce:
        return muri
    # si tengono solo le chiusure che separano un vano dall'esterno, dalla più stretta
    strisce.sort(key=lambda q: np.hypot(*(q[1] - q[0])))
    tutte = muri.copy()
    for q in strisce:
        cv2.fillPoly(tutte, [q], 1)
    lab, st, fuori = spazi(tutte)
    out = muri.copy()
    for q in strisce:
        z = q.astype(float)
        n = (z[3] - z[0]) / max(1e-6, np.hypot(*(z[3] - z[0])))
        meta = (z[0] + z[1]) / 2, (z[3] + z[2]) / 2
        lati = []
        for p, v in ((meta[0], -n), (meta[1], n)):
            ix, iy = (np.round(p + 4 * v)).astype(int)
            lati.append(int(lab[iy, ix]) if 0 <= ix < W and 0 <= iy < H else 0)
        dentro = [i for i in lati if i and not fuori[i]]
        if len(dentro) == 1 and any(i and fuori[i] for i in lati) and st[dentro[0], 4] >= 3 * ppm ** 2:
            cv2.fillPoly(out, [q], 1)
    return out


def _varchi(R, ppm):
    """Rettangoli (u0, v0, u1, v1) dei varchi orizzontali fra due teste di muro nell'immagine R."""
    h, w = R.shape
    smax, minimo, massimo = 0.65 * ppm, A.APERTURA_MAX_M * 0.8 * ppm, PORTONE_MAX_M * ppm
    # altezza del tratto verticale d'inchiostro che passa per ogni pixel
    d = np.diff(np.pad(R.astype(np.int8), ((1, 1), (0, 0))), axis=0)
    cu, inizio = np.nonzero(d.T == 1)
    _, fine = np.nonzero(d.T == -1)
    alt = np.zeros((h, w), np.int32)
    base = np.zeros((h, w), np.int32)
    for u, i, f in zip(cu, inizio, fine):
        alt[i:f, u] = f - i
        base[i:f, u] = i
    # tratti liberi orizzontali della lunghezza giusta fra due teste
    e = np.diff(np.pad((1 - R).astype(np.int8), ((0, 0), (1, 1))), axis=1)
    rv, ru0 = np.nonzero(e == 1)
    _, ru1 = np.nonzero(e == -1)
    ok = (ru0 > 0) & (ru1 < w) & (ru1 - ru0 >= minimo) & (ru1 - ru0 <= massimo)
    rv, ru0, ru1 = rv[ok], ru0[ok], ru1[ok]
    hs, hd = alt[rv, ru0 - 1], alt[rv, ru1]
    # testa di muro: larga come un muro, a doppia faccia o piena (non una linea sola)
    smin = max(4, 0.06 * ppm)
    ok = (hs <= smax) & (hd <= smax) & (hs >= smin) & (hd >= smin)
    gruppi = {}
    for v, u0, u1 in zip(rv[ok], ru0[ok], ru1[ok]):
        k = (int(base[v, u0 - 1]), int(u0) // 4, int(base[v, u1]), int(u1) // 4)
        g = gruppi.setdefault(k, [v, v, u0, u1])
        g[0], g[1], g[2], g[3] = min(g[0], v), max(g[1], v), min(g[2], u0), max(g[3], u1)
    return [(g[2] - 1, g[0], g[3], g[1]) for g in gruppi.values() if g[1] - g[0] + 1 >= smin * 0.7]


def _in_cerchio(ink, x0, y0, x1, y1, dpi=200):
    """Vero se nel riquadro c'è un cerchio disegnato (rosa dei venti), anche spezzato."""
    mm = dpi / 25.4
    r = int(max(6 * mm, x1 - x0, y1 - y0))      # gli spicchi possono stare da una parte sola
    H, W = ink.shape
    a, b, c, d = max(0, x0 - r), max(0, y0 - r), min(W, x1 + r), min(H, y1 + r)
    z = ink[b:d, a:c]
    cerchi = cv2.HoughCircles(cv2.GaussianBlur(z * 255, (3, 3), 0), cv2.HOUGH_GRADIENT, 1.5, 4 * mm,
                              param1=100, param2=22, minRadius=int(2.5 * mm), maxRadius=int(23 * mm))
    if cerchi is None:
        return False
    vicino = cv2.dilate(z, np.ones((5, 5), np.uint8))
    t = np.linspace(0, 2 * np.pi, 180, endpoint=False)

    def coperto(cx, cy, r):
        u, v = np.round(cx + r * np.cos(t)).astype(int), np.round(cy + r * np.sin(t)).astype(int)
        ok = (u >= 0) & (v >= 0) & (u < z.shape[1]) & (v < z.shape[0])
        return vicino[v[ok], u[ok]].sum() / len(t)

    gx, gy = (x0 + x1) / 2 - a, (y0 + y1) / 2 - b
    for cx, cy, rr in cerchi[0][:30]:
        # il gruppo dev'essere dentro il cerchio, non solo lì vicino (l'ago può sporgere un po')
        if np.hypot(cx - gx, cy - gy) > 0.8 * rr or max(x1 - x0, y1 - y0) > 2.8 * rr:
            continue
        # il centro trovato può essere sbagliato di qualche pixel
        c, cx, cy, rr = max((coperto(cx + i, cy + j, rr + k), cx + i, cy + j, rr + k)
                            for i in (-3, 0, 3) for j in (-3, 0, 3) for k in (-3, 0, 3))
        # una linea sola: in un tratteggio fitto anche i cerchi vicini sarebbero coperti
        if c >= 0.8 and min(coperto(cx, cy, rr + d) for d in (-12, -9, -6, 6, 9, 12)) <= 0.45:
            return True
    return False


def _togli_simboli(vani, ink, lab, esterno, ppm, dpi=200):
    """Gruppi isolati di spicchi dentro un cerchio: la freccia del Nord, non stanze."""
    mm = dpi / 25.4
    if not vani:
        return vani, 0
    m = np.zeros(ink.shape, np.uint8)
    for v in vani:
        h, w = v.maschera.shape
        m[v.y:v.y + h, v.x:v.x + w] |= v.maschera
    m = cv2.dilate(m, np.ones((2 * int(1.5 * mm) + 1,) * 2, np.uint8))
    n, l, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    via = {i for i in range(1, n) if max(st[i, 2], st[i, 3]) <= 50 * mm and min(st[i, 2], st[i, 3]) >= 5 * mm
           and _in_cerchio(ink, st[i, 0], st[i, 1], st[i, 0] + st[i, 2], st[i, 1] + st[i, 3])}
    if not via:
        return vani, 0
    tenuti = []
    for v in vani:
        yy, xx = np.nonzero(v.maschera)
        if int(l[v.y + yy[0], v.x + xx[0]]) not in via:
            tenuti.append(v)
    return tenuti, len(vani) - len(tenuti)


def _angolo(a, b):
    """Differenza fra due direzioni (gradi, 0..90)."""
    d = abs(a - b) % 180
    return min(d, 180 - d)


RETINO_PASSO_MM = 3.5         # distanza massima, sulla carta, fra le righe di un tratteggio
RETINO_MIN_STRISCE = 5
PEDATA_MIN_M = 0.15
PEDATA_MAX_M = 0.5            # un gradino non è più profondo: righe più distanti sono un tratteggio


def aree_tratteggiate(lab, st, esclusi, ppm, sottile, dpi=200):
    """Le aree riempite di righe parallele (edifici tratteggiati) sono divise in tante strisce:
    strette, lunghe, parallele, larghe uguali e una accanto all'altra. Si riuniscono in un'area
    sola. Restituisce [(maschera, x, y, etichette comprese)]."""
    passo = RETINO_PASSO_MM * dpi / 25.4
    strisce, strette = {}, {}
    for i in range(1, len(st)):
        x, y, w, h, a = st[i]
        if esclusi[i] or a < 4:
            continue
        m = (lab[y:y + h, x:x + w] == i).astype(np.uint8)
        spessore = _larghezza_px(m)
        if spessore > passo:
            continue
        strette[i] = spessore
        if a < 25 or max(w, h) < 3 * spessore * 0.7:
            continue
        (_, (rw, rh), ang) = cv2.minAreaRect(np.argwhere(m)[:, ::-1].astype(np.float32))
        lungo, corto = max(rw, rh) + 1, min(rw, rh) + 1
        if lungo >= 2.5 * corto and corto <= 1.6 * passo and a >= 0.5 * lungo * corto:
            strisce[i] = (ang if rw >= rh else ang + 90, spessore, lungo)
    if len(strisce) < RETINO_MIN_STRISCE:
        return []
    # strisce che si toccano attraverso una sola riga: conta quanti pixel si affacciano
    vicine = np.where(np.isin(lab, list(strette)), lab, 0)
    contatti = {}
    # una riga a 45° presa in orizzontale è più larga del suo spessore
    for d in range(2, math.ceil(sottile * math.sqrt(2)) + 2):
        for a, b in ((vicine[:, :-d], vicine[:, d:]), (vicine[:-d], vicine[d:])):
            k = (a > 0) & (b > 0) & (a != b)
            if k.any():
                coppie, volte = np.unique(np.sort(np.stack([a[k], b[k]], 1), 1), axis=0, return_counts=True)
                for (p, q), c in zip(coppie, volte):
                    contatti[(int(p), int(q))] = max(contatti.get((int(p), int(q)), 0), int(c))
    padre = {i: i for i in strisce}

    def radice(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    irregolari = {}         # strisce strette ma interrotte da scritte o macchie: contatti con le altre
    for (p, q), c in contatti.items():
        if p not in strisce or q not in strisce:
            for i, j in ((p, q), (q, p)):
                if i not in strisce and j in strisce:
                    irregolari.setdefault(i, []).append((j, c))
            continue
        (a1, s1, l1), (a2, s2, l2) = strisce[p], strisce[q]
        if _angolo(a1, a2) <= 6 and abs(s1 - s2) <= max(2.0, 0.35 * max(s1, s2)) and c >= 0.3 * min(l1, l2):
            padre[radice(p)] = radice(q)
    for i, vicini in irregolari.items():
        # affacciata per tutta la lunghezza su strisce da tutte e due le parti
        lato = max(st[i, 2], st[i, 3])
        largo = 1.6 * np.median([strisce[j][1] for j, _ in vicini])
        if len(vicini) >= 2 and strette[i] <= largo and sum(c for _, c in vicini) >= 1.2 * lato:
            padre[i] = i
            for j, c in vicini:
                if c >= 0.25 * lato:
                    padre[radice(i)] = radice(j)
    gruppi = {}
    for i in padre:
        gruppi.setdefault(radice(i), []).append(i)
    out = []
    r = sottile + 2
    ker = np.ones((r, r), np.uint8)
    for ids in gruppi.values():
        # i gradini di una scala interna sono più corti: quelli li riconosce la ricerca delle scale
        buone = [strisce[i] for i in ids if i in strisce]
        if len(buone) < RETINO_MIN_STRISCE:
            continue
        if (np.median([b[2] for b in buone]) <= GRADINO_MAX_M * ppm
                and np.median([b[1] for b in buone]) <= PEDATA_MAX_M * ppm):
            continue
        s = st[ids]
        x0, y0 = max(0, s[:, 0].min() - 3 * r), max(0, s[:, 1].min() - 3 * r)
        x1, y1 = (s[:, 0] + s[:, 2]).max() + 3 * r, (s[:, 1] + s[:, 3]).max() + 3 * r
        z = lab[y0:y1, x0:x1]
        m = cv2.morphologyEx(np.isin(z, ids).astype(np.uint8), cv2.MORPH_CLOSE, ker)
        # le punte tagliate dagli angoli e dalle scritte: pezzetti stretti attaccati all'area
        limite = 1.5 * np.median(st[ids, 4])
        largo = 1.6 * np.median([b[1] for b in buone])
        for _ in range(3):
            intorno = np.unique(z[(cv2.dilate(m, ker) > 0) & (z > 0)])
            nuovi = [i for i in intorno if i not in ids and strette.get(i, np.inf) <= largo and st[i, 4] <= limite
                     and _contatto(z == i, m, ker) >= 0.3]
            if not nuovi:
                break
            ids = ids + [int(i) for i in nuovi]
            m = cv2.morphologyEx(np.isin(z, ids).astype(np.uint8), cv2.MORPH_CLOSE, ker)
        m = _riempi_buchi_piccoli(m, 2 * np.median(st[ids, 4]))
        out.append((m, int(x0), int(y0), ids))
    return out


def togli_retini(muri, ppm, sottile, dpi=200):
    """Toglie le righe parallele che riempiono un'area tratteggiata: resta il suo contorno, e
    l'area è uno spazio solo."""
    # linee ingrossate di un pixel: un contorno interrotto non deve aprire una striscia all'esterno
    libero = 1 - cv2.dilate(muri.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3)))
    sottile += 2
    chiuso = cv2.morphologyEx(muri.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    H, W = muri.shape
    _, lab, st, _ = cv2.connectedComponentsWithStats(libero, connectivity=4)
    muri = muri.copy()
    ker = np.ones((7, 7), np.uint8)
    for m, x, y, ids in aree_tratteggiate(lab, st, _sul_bordo(st, H, W), ppm, sottile, dpi):
        z = lab[y:y + m.shape[0], x:x + m.shape[1]]
        m = m[:z.shape[0], :z.shape[1]]
        # il contorno è l'inchiostro che confina con quello che sta fuori: quello non si tocca
        limite = 2 * np.median(st[ids, 4])
        fuori = (z > 0) & ~np.isin(z, ids) & ((m == 0) | (st[z, 4] > limite))
        contorno = cv2.dilate(fuori.astype(np.uint8), ker) > 0
        q = muri[y:y + z.shape[0], x:x + z.shape[1]]
        # chiude solo la linea del contorno, non gli attacchi delle righe
        linea = cv2.dilate(fuori.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        q[linea & (chiuso[y:y + z.shape[0], x:x + z.shape[1]] > 0)] = 1
        q[(m > 0) & ~contorno] = 0
    return muri


def _contatto(pezzo, m, ker):
    """Parte del contorno di un pezzetto che si affaccia sull'area m."""
    p = pezzo.astype(np.uint8)
    bordo = p & (1 - cv2.erode(np.pad(p, 1), np.ones((3, 3), np.uint8))[1:-1, 1:-1])
    return (bordo & cv2.dilate(m, ker)).sum() / max(1, bordo.sum())


def trova_vani(img, ppm, limiti=(), porte=True, scritte=(), dpi=200):
    """img: scansione in grigi; ppm: pixel per metro; limiti: linee tracciate dall'utente
    (liste di punti in pixel) che fanno da muro. Restituisce (vani, info)."""
    H, W = img.shape
    ink = inchiostro(img)
    simboli = simboli_circolari(ink, dpi)
    muri = muri_e_confini(img, ppm, limiti, porte, scritte, dpi)
    libero = (1 - muri).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(libero, connectivity=4)
    sottile = K.spessore_sottile(ink)
    lab = unisci_occhielli(lab, st, sottile)
    m2 = st[:, 4] / ppm ** 2
    bordo = _sul_bordo(st, H, W)

    info = {'esterno': None, 'intestazione': 0}
    esterno = _esterno(muri, st, bordo, H, W)
    if esterno >= 0:
        x, y, w, h, _ = st[esterno]
        info['esterno'] = (int(x), int(y), int(x + w), int(y + h))
    # confini del lotto e strade possono dividere l'esterno in tanti pezzi: resta la cornice
    cornice = _cornice(ink) if esterno < 0 else None
    if cornice:
        info['esterno'] = cornice

    def sulla_cornice(v):
        h, w = v.maschera.shape
        x0, y0, x1, y1 = cornice
        return v.x - x0 <= 6 or v.y - y0 <= 6 or x1 - v.x - w <= 6 or y1 - v.y - h <= 6

    def lungo_la_cornice(i):
        """Lo spazio bianco che corre lungo la cornice è l'esterno, anche se strade e confini
        lo dividono in più pezzi."""
        if not cornice or st[i, 4] < 0.02 * (cornice[2] - cornice[0]) * (cornice[3] - cornice[1]):
            return False
        x0, y0, x1, y1 = cornice
        r = 8
        lati = (lab[y0:y0 + r, x0:x1], lab[y1 - r:y1, x0:x1], lab[y0:y1, x0:x0 + r].T, lab[y0:y1, x1 - r:x1].T)
        tocca = sum(int((q == i).any(0).sum()) for q in lati)
        return tocca >= CORNICE_ESTERNO * 2 * (x1 - x0 + y1 - y0)

    def fuori_disegno(i):
        if info['esterno'] is None:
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
            # una rampa può essere obliqua: si misura sul rettangolo girato come lei
            lati = cv2.minAreaRect(np.argwhere(m)[:, ::-1].astype(np.float32))[1]
            corto, lungo = min(lati) + 1, max(lati) + 1
            if area < SCALA_MIN_M2 or m.sum() < 0.45 * corto * lungo or corto / ppm < 0.7:
                continue
            if _dentro_simbolo(x, y, w, h, simboli):
                continue
            if (esterno >= 0 and _frazione_attorno(m, x, y, lab, esterno) > 0.4
                    and not _sono_gradini(lab, st, ids, ppm)):
                continue        # rosa dei venti, disegnini fuori dall'edificio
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
        if lungo_la_cornice(i):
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
        vani = _riquadri_scala(tenuti, scale, ppm, sottile)

    vani, tolti = _togli_simboli(vani, ink, lab, esterno, ppm, dpi)
    if tolti:
        info['simboli'] = info.get('simboli', 0) + tolti

    # ---- cortili: confinano con l'esterno attraverso una sola linea sottile
    if esterno >= 0:
        ker = np.ones((2 * ANELLO_CORTILE_PX + 1,) * 2, np.uint8)
        r = ANELLO_CORTILE_PX
        # l'esterno vero: senza le intercapedini aperte dei muri, strette come un muro
        spazio = cv2.morphologyEx((lab == esterno).astype(np.uint8), cv2.MORPH_OPEN, np.ones((r + 1, r + 1), np.uint8)) > 0
        for v in vani:
            if v.tipo != 'vano':
                continue
            h, w = v.maschera.shape
            x0, y0 = max(0, v.x - r), max(0, v.y - r)
            x1, y1 = min(W, v.x + w + r), min(H, v.y + h + r)
            m = np.zeros((y1 - y0, x1 - x0), np.uint8)
            m[v.y - y0:v.y - y0 + h, v.x - x0:v.x - x0 + w] = v.maschera
            anello = cv2.dilate(m, ker) & (1 - m)
            ext = spazio[y0:y1, x0:x1] & (anello > 0)
            # frazione del contorno che vede l'esterno oltre una linea sottile
            # (due linee vicine sono le facce di un muro sottile, non un confine)
            fra = cv2.dilate(ext.astype(np.uint8), ker) & anello & ~spazio[y0:y1, x0:x1]
            doppia = fra & (ink[y0:y1, x0:x1] == 0)
            semplice = ext & (cv2.dilate(doppia, ker) == 0)
            cont = cv2.dilate(semplice.astype(np.uint8), ker) & m
            bordo_v = m & (1 - cv2.erode(m, np.ones((3, 3), np.uint8)))
            if bordo_v.sum() and (cont & bordo_v).sum() / bordo_v.sum() > SOGLIA_CORTILE:
                v.tipo = 'cortile'
        _locali_in_fila(vani, ppm, (H, W), sottile)
    elif cornice:
        for v in vani:
            if v.tipo == 'vano' and sulla_cornice(v):
                v.tipo = 'cortile'
    info['ppm'] = ppm
    info['sottile'] = sottile
    return vani, info


LOCALE_MAX_M2 = 10


def _locali_in_fila(vani, ppm, forma, sottile):
    """Un locale piccolo separato da un'altra stanza solo da un tramezzo (l'ultimo di una fila
    di cabine) è una stanza, anche se il suo muro esterno è una linea sola. Un balcone invece
    ha in mezzo il muro della casa."""
    mappa = np.zeros(forma, np.uint8)
    for v in vani:
        if v.tipo in ('vano', 'piccolo'):
            h, w = v.maschera.shape
            mappa[v.y:v.y + h, v.x:v.x + w] |= v.maschera
    ker = np.ones((2 * sottile + 1,) * 2, np.uint8)
    da_vedere = [v for v in vani if v.tipo == 'cortile' and v.pixel <= LOCALE_MAX_M2 * ppm ** 2]
    cambiato = True
    while cambiato:
        cambiato = False
        for v in da_vedere:
            if v.tipo != 'cortile':
                continue
            h, w = v.maschera.shape
            x0, y0 = max(0, v.x - sottile), max(0, v.y - sottile)
            z = cv2.dilate(mappa[y0:v.y + h + sottile, x0:v.x + w + sottile], ker)[v.y - y0:v.y - y0 + h, v.x - x0:v.x - x0 + w]
            bordo = v.maschera & (1 - cv2.erode(np.pad(v.maschera, 1), np.ones((3, 3), np.uint8))[1:-1, 1:-1])
            if (bordo & z).sum() >= 0.15 * bordo.sum():
                v.tipo, cambiato = 'vano', True
                mappa[v.y:v.y + h, v.x:v.x + w] |= v.maschera


def _riquadri_scala(vani, scale, ppm, sottile):
    """Il riquadro che la freccia di salita disegna sul pianerottolo non è un vano: fa parte
    del pianerottolo che gli sta attorno."""
    tenuti = list(vani)
    r = sottile + 1
    for v in vani:
        if v.tipo not in ('vano', 'piccolo') or v.pixel >= GRADINO_MAX_M2 * ppm ** 2:
            continue
        if not any(_dentro(v, s, r) > 0 for s in scale):
            continue
        h, w = v.maschera.shape
        m = np.pad(v.maschera, r)
        k = np.ones((2 * r + 1,) * 2, np.uint8)
        anello = cv2.dilate(m, k) & (1 - m)
        for a in tenuti:
            if a is v or a.tipo != 'vano':
                continue
            z = np.zeros_like(m)
            ah, aw = a.maschera.shape
            x0, y0 = max(v.x - r, a.x), max(v.y - r, a.y)
            x1, y1 = min(v.x + w + r, a.x + aw), min(v.y + h + r, a.y + ah)
            if x0 >= x1 or y0 >= y1:
                continue
            z[y0 - v.y + r:y1 - v.y + r, x0 - v.x + r:x1 - v.x + r] = a.maschera[y0 - a.y:y1 - a.y, x0 - a.x:x1 - a.x]
            # lati del riquadro che vedono il pianerottolo oltre la linea
            bordo = m & (1 - cv2.erode(m, np.ones((3, 3), np.uint8)))
            if (cv2.dilate(z & anello, k) & bordo).sum() >= 0.5 * bordo.sum():
                _fondi(a, v, r + 2)
                tenuti.remove(v)
                break
    return tenuti


def _sono_gradini(lab, st, ids, ppm):
    """Almeno cinque rettangoli paralleli profondi come una pedata: una scala, anche esterna.
    Gli spicchi di una rosa dei venti hanno direzioni diverse."""
    ang = []
    for i in ids:
        x, y, w, h, a = st[i]
        (_, (p, q), t) = cv2.minAreaRect(np.argwhere(lab[y:y + h, x:x + w] == i)[:, ::-1].astype(np.float32))
        corto, lungo = min(p, q) + 1, max(p, q) + 1
        if PEDATA_MIN_M * ppm <= corto <= PEDATA_MAX_M * ppm and lungo >= 1.3 * corto and a >= 0.6 * corto * lungo:
            ang.append(t if p >= q else t + 90)
    return len(ang) >= 5 and max(sum(_angolo(t, u) <= 6 for u in ang) for t in ang) >= max(5, 0.6 * len(ids))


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
