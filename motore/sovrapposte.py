"""Linee tratteggiate disegnate sopra l'edificio: confini di particella, linee di sezione.

    ━━━━┃━━━━          La linea passa da una stanza all'altra attraversando i muri, storta
      ╱ ┃              rispetto a loro. Non è un muro: non divide le stanze e non è una porta.
    ━╱━━┃━━━━

Si tolgono solo i trattini vicini ai muri attraversati: altrove la stessa linea può essere il
limite di un'area esterna."""
from __future__ import annotations

import cv2
import numpy as np

TRATTO_MIN_M, TRATTO_MAX_M = 0.2, 1.6
STORTA_MIN = 3.5              # gradi rispetto ai muri: una linea parallela può essere un muro
SPESSORE_MAX_PX = 4.2
RAGGIO_M = 5.0                # quanto si segue la linea da ogni parte
VICINO_M = 2.0                # distanza massima fra un trattino da togliere e un muro attraversato
MURO_MAX_M = 0.65
VUOTO_M = 0.2
MURO_LUNGO_M = 1.3            # il muro attraversato è lungo almeno così: non è una freccia o un simbolo


def _campiona(m, x, y):
    ix, iy = np.floor(x).astype(int), np.floor(y).astype(int)
    ok = (ix >= 0) & (iy >= 0) & (ix < m.shape[1]) & (iy < m.shape[0])
    return ok & (m[np.clip(iy, 0, m.shape[0] - 1), np.clip(ix, 0, m.shape[1] - 1)] > 0)


def _tratti(v):
    """[(inizio, fine)] dei tratti veri di un vettore booleano (fine esclusa)."""
    d = np.diff(np.concatenate([[0], v.astype(int), [0]]))
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


def _e_muro(ink, x, y, lun, assi):
    """Vero se l'inchiostro in (x, y) prosegue lungo un muro dell'edificio più del trattino."""
    k = np.arange(1.0, lun + 4)
    for d in assi:
        n = 1
        for v in (1, -1):
            su = _campiona(ink, x + v * np.cos(d) * k, y + v * np.sin(d) * k)
            n += len(k) if su.all() else int(su.argmin())
        if n > lun + 3:
            return True
    return False


def _attraversa_di_sbieco(ink, x, y, a, ppm):
    """Vero se in (x, y) la linea di direzione a taglia un muro lungo senza essergli in squadra:
    un asse, un colmo o un filo in squadra coi muri può essere un limite vero."""
    k = np.arange(1.0, MURO_LUNGO_M * ppm)
    vuoto = max(3, int(VUOTO_M * ppm))           # il muro può essere tratteggiato anche lui
    giri = a + np.radians(np.arange(15, 166, 1.0))
    lungo, punti = [], []
    for d in giri:
        n = tot = 1
        for v in (1, -1):
            px, py = x + v * np.cos(d) * k, y + v * np.sin(d) * k
            su = _campiona(ink, px, py)
            for s in (-1, 1):
                su |= _campiona(ink, px - s * np.sin(d), py + s * np.cos(d))
            pos = np.nonzero(np.concatenate([[True], su]))[0]
            salti = np.nonzero(np.diff(pos) > vuoto + 1)[0]
            fine = pos[salti[0]] if len(salti) else pos[-1]
            n, tot = n + fine, tot + su[:fine].sum()
        lungo.append(n)
        punti.append(tot if tot >= 0.6 * n else 0)
    lungo, punti = np.array(lungo), np.array(punti)
    if not punti.max() or lungo[punti.argmax()] < MURO_LUNGO_M * ppm:
        return False
    lungo = punti
    muro = giri[lungo >= 0.95 * lungo.max()].mean()
    return abs(np.degrees(muro - a) - 90) >= STORTA_MIN


def _segui(ink, x, y, t, lun, ppm):
    """Cerca la retta che passa per il trattino e tocca più trattini. Restituisce (dx, dy, ox, oy,
    trattini, muri) con le posizioni in pixel lungo la retta, o None."""
    k = np.arange(-RAGGIO_M * ppm, RAGGIO_M * ppm + 0.5)
    migliore = None
    for a in t + np.radians(np.arange(-5, 5.1, 0.5)):
        dx, dy = np.cos(a), np.sin(a)
        for s in (-1.0, 0.0, 1.0):
            px, py = x - s * dy + k * dx, y + s * dx + k * dy
            lato = [_campiona(ink, px - q * dy, py + q * dx) for q in (-4, -3, 3, 4)]
            sotto = _campiona(ink, px, py) & ~((lato[0] | lato[1]) | (lato[2] | lato[3]))
            voto = sotto.sum() - 0.1 * abs(s)
            if migliore is None or voto > migliore[0]:
                migliore = voto, dx, dy, px, py, lato
    _, dx, dy, px, py, lato = migliore
    su = np.zeros(len(k), bool)
    for q in (-1, 0, 1):
        su |= _campiona(ink, px - q * dy, py + q * dx)
    muro = su & (lato[0] | lato[1]) & (lato[2] | lato[3])
    sottile = su & ~(lato[0] | lato[1] | lato[2] | lato[3])
    # il muro attraversato: largo al massimo come un muro
    muri = [(a, b) for a, b in _tratti(muro) if b - a <= MURO_MAX_M * ppm]
    trattini = [(a, b) for a, b in _tratti(sottile) if 0.45 * lun <= b - a <= 2.2 * lun]
    # dal trattino di partenza si va avanti finché la linea riprende con regolarità
    c = len(k) // 2
    qui = [i for i, (a, b) in enumerate(trattini) if a - 2 <= c <= b + 2]
    if not qui:
        return None
    i = j = qui[0]
    while i > 0 and trattini[i][0] - trattini[i - 1][1] <= 2.5 * lun:
        i -= 1
    while j + 1 < len(trattini) and trattini[j + 1][0] - trattini[j][1] <= 2.5 * lun:
        j += 1
    fila = trattini[i:j + 1]
    # se sulla stessa retta corre un muro a due linee, i trattini ne sono la continuazione (una
    # vetrata, una parete interrotta): non è una linea disegnata sopra
    doppio = np.zeros((2, len(k)), bool)
    for q in range(2, 8):
        for v in (0, 1):
            doppio[v] |= _campiona(ink, px - (1 - 2 * v) * q * dy, py + (1 - 2 * v) * q * dx)
    for a, b in _tratti(su):
        if b - a > 2.2 * lun and a <= fila[-1][1] + 3 * lun and b >= fila[0][0] - 3 * lun and doppio[:, a:b].mean(1).max() > 0.6:
            return None
    # la retta può anche correre in mezzo alle due linee del muro
    dentro = doppio[0] & doppio[1] & ~su
    if any(b - a > 2.2 * lun and a <= fila[-1][1] + 3 * lun and b >= fila[0][0] - 3 * lun for a, b in _tratti(dentro)):
        return None
    muri = [m for m in muri if fila[0][0] - lun <= m[0] and m[1] <= fila[-1][1] + lun]
    return dx, dy, px, py, fila, muri


def linee_sovrapposte(ink, ppm, direzioni):
    """Maschera dei trattini delle linee storte che attraversano i muri."""
    out = np.zeros_like(ink)
    if not len(direzioni):
        return out
    n, lab, st, cen = cv2.connectedComponentsWithStats(ink, connectivity=8)
    dim = np.hypot(st[:, 2], st[:, 3])
    for i in np.nonzero((dim >= max(6, TRATTO_MIN_M * ppm)) & (dim <= TRATTO_MAX_M * ppm))[0]:
        x, y, w, h, a = st[i]
        if i == 0 or a > SPESSORE_MAX_PX * dim[i]:
            continue
        ys, xs = np.nonzero(lab[y:y + h, x:x + w] == i)
        xs, ys = xs + x + 0.5, ys + y + 0.5
        mx, my = xs.mean(), ys.mean()
        t = 0.5 * np.arctan2(2 * ((xs - mx) * (ys - my)).mean(), xs.var() - ys.var())
        u, v = (xs - mx) * np.cos(t) + (ys - my) * np.sin(t), (ys - my) * np.cos(t) - (xs - mx) * np.sin(t)
        lun, spe = np.ptp(u) + 1, np.ptp(v) + 1
        if spe > SPESSORE_MAX_PX or lun < 3 * spe:
            continue
        r = _segui(ink, mx, my, t, lun, ppm)
        if r is None:
            continue
        dx, dy, px, py, fila, muri = r
        a = np.arctan2(dy, dx)
        storta = min(abs((a - d + np.pi / 2) % np.pi - np.pi / 2) for d in direzioni)
        muri = [m for m in muri if _attraversa_di_sbieco(ink, px[(m[0] + m[1]) // 2], py[(m[0] + m[1]) // 2], a, ppm)]
        if len(fila) < 3 or not muri or np.degrees(storta) < STORTA_MIN:
            continue
        for p, q in fila:
            if min(max(m[0] - q, p - m[1], 0) for m in muri) > VICINO_M * ppm:
                continue
            c = (p + q) // 2
            if any(_e_muro(ink, px[c] - s * dy, py[c] + s * dx, q - p, direzioni) for s in (-1, 0, 1)):
                continue
            for s in (-1, 0, 1):
                ix, iy = np.floor(px[p:q] - s * dy).astype(int), np.floor(py[p:q] + s * dx).astype(int)
                ok = (ix >= 0) & (iy >= 0) & (ix < ink.shape[1]) & (iy < ink.shape[0])
                out[iy[ok], ix[ok]] = 1
    return out & ink
