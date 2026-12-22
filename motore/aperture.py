"""Separazione delle stanze collegate da porte aperte (varchi senza linea).

Le porte sono passaggi più stretti delle stanze che collegano. Si misura, per ogni punto
libero, la distanza dal muro più vicino: al centro di una stanza è grande, nel varco di una
porta è piccola (metà della larghezza della porta). Ogni stanza ha quindi un "picco" e due
stanze collegate da una porta sono separate da una "sella" bassa.

Si cercano i picchi scendendo di livello in livello: sopra la metà della porta più larga
(APERTURA_MAX_M / 2) tutto ciò che è collegato resta insieme (aperture larghe = stesso
ambiente); sotto, ogni zona che si stacca diventa una stanza a sé. Le selle dicono solo *dove*
sono le porte: lì il muro viene completato da stipite a stipite, per tutto il suo spessore e
parallelo all'edificio, così il lato della stanza prosegue dritto davanti alla porta.

Non si prolungano linee: croci, tacche, frecce e numeri vengono ignorati. Funziona con muri
pieni, a doppia linea o a una linea sola, perché guarda solo lo spazio libero.
"""
from __future__ import annotations

import cv2
import numpy as np

from . import contorni as K

APERTURA_MAX_M = 1.35     # varco più largo che separa due stanze (porte normali)
RAGGIO_MIN_M = 0.22       # stanze più strette di 2 × questo non vengono staccate
PASSO_M = 0.05            # passo fra i livelli
MARGINE_PICCO_M = 0.06    # il picco deve superare la sella almeno di tanto...
MARGINE_PICCO_REL = 0.20  # ... e di questa frazione del picco (rientranze e porte larghe quanto
                          # il corridoio non sono strettoie)
AREA_MIN_M2 = 0.6         # sotto questa superficie (stimata) un picco non fa stanza


APERTURA_TOLLERANZA = 1.12   # la chiusura dritta può essere un poco più lunga del varco misurato
SPESSORE_MURO_MAX_M = 0.8    # oltre, non è lo spessore di un muro ma un passaggio
SCRITTA_MAX_PX = 40          # altezza massima di una scritta (5 mm a 200 dpi)
TACCA_MAX_M = 0.7            # linee sottili più corte dentro una stanza: tacche, frecce, croci


def stanze_per_strettoie(libero, ppm):
    """Etichetta di stanza per ogni pixel libero, separando le stanze nei varchi stretti."""
    dist = cv2.distanceTransform(libero, cv2.DIST_L2, 5)
    r_porta = APERTURA_MAX_M / 2 * ppm
    r_min = max(1.5, RAGGIO_MIN_M * ppm)
    passo = max(0.5, PASSO_M * ppm)
    stato = _Allagamento(dist, ppm)
    # nucleo di ogni ambiente: lo spazio più largo di qualsiasi porta
    n, C = cv2.connectedComponents((dist > r_porta).astype(np.uint8), connectivity=4)
    stato.L = C.astype(np.int32)
    picchi = np.zeros(n, np.float32)
    np.maximum.at(picchi, C.ravel(), dist.ravel())
    stato.picco = {k: float(picchi[k]) for k in range(1, n)}
    stato.prossimo = n
    livello = r_porta - passo
    while True:
        ultimo = livello < r_min
        stato.sali((libero > 0) if ultimo else (dist > livello), max(livello, 0.0), nuovi=not ultimo)
        if ultimo:
            break
        livello -= passo
    return stato.L, dist


def togli_tacche(muri, ppm, direzioni=()):
    """Muri senza le linee sottili che non dividono niente (tacche delle porte, frecce, croci,
    linee di richiamo): ai due lati c'è lo stesso spazio, quindi non sono confini di stanze.
    Restano i tramezzi a una linea sola, che sono lunghi e paralleli all'edificio."""
    b = K.spessore_sottile(muri)
    n, C = cv2.connectedComponents((1 - muri).astype(np.uint8), connectivity=4)
    # etichetta minima e massima dello spazio attorno: uguali = linea dentro un solo spazio
    k = np.ones((b, b), np.uint8)
    alto = cv2.dilate(C.astype(np.float32), k)
    basso = C.astype(np.float32)
    basso[C == 0] = 1e9
    basso = cv2.erode(basso, k)
    pieno = cv2.morphologyEx(muri, cv2.MORPH_OPEN, np.ones((b, b), np.uint8))
    sottili = ((muri > 0) & (alto == basso) & (pieno == 0)).astype(np.uint8)
    # il muro vero (due spazi diversi ai lati) non si tocca, neanche le sue facce
    confine = ((muri > 0) & (alto != basso)).astype(np.uint8)
    sottili &= 1 - cv2.dilate(confine, np.ones((3, 3), np.uint8))
    if not sottili.any():
        return muri
    # direzioni dei muri veri: una freccia lunga non deve sembrare un muro
    certi = (muri & (1 - sottili)).astype(np.uint8)
    if certi.sum() > 0.3 * muri.sum():
        direzioni = K.direzioni_principali([1 - certi], ppm) or direzioni
    # i tratti lunghi e paralleli all'edificio sono muri: non si tolgono mai, anche se intorno
    # c'è un solo spazio perché le porte sono tutte aperte
    m, S, st, _ = cv2.connectedComponentsWithStats(sottili, connectivity=8)
    lunghi = _tratti_paralleli(muri, TACCA_MAX_M * ppm, direzioni) & sottili
    lung = np.hypot(st[:, 2], st[:, 3])
    con_muri = np.zeros(m, bool)
    con_muri[np.unique(S[lunghi > 0])] = True
    # una scritta con le lettere attaccate può avere qualche tratto lungo, ma è bassa, isolata e
    # non è fatta soprattutto di quelli
    quota = np.bincount(S[lunghi > 0], minlength=m) / np.maximum(1, st[:, 4])
    for c in np.nonzero(con_muri & (quota < 0.5) & (lung <= 3 * TACCA_MAX_M * ppm))[0]:
        sel, attorno, (c0, c1, a0, a1) = _intorno(S, st, c)
        ys, xs = np.nonzero(sel)
        (_, _), (p, q), _ = cv2.minAreaRect(np.column_stack([xs, ys]).astype(np.float32))
        if b < min(p, q) <= SCRITTA_MAX_PX and not (muri[c0:c1, a0:a1] & attorno).any():
            con_muri[c] = False
    via = (lung <= TACCA_MAX_M * ppm) & ~con_muri
    for c in np.nonzero(via)[0]:
        if c and lung[c] >= 0.12 * ppm + b and _stipite(muri, S, st, c, ppm, direzioni):
            via[c] = False
    for c in np.nonzero(~via & ~con_muri & (lung <= 3 * TACCA_MAX_M * ppm))[0]:
        if c == 0:
            continue
        sel, attorno, (c0, c1, a0, a1) = _intorno(S, st, c)
        ys, xs = np.nonzero(sel)
        (_, _), (p, q), _ = cv2.minAreaRect(np.column_stack([xs, ys]).astype(np.float32))
        via[c] = not (muri[c0:c1, a0:a1] & attorno).any() and min(p, q) > 2 * b     # simbolo isolato
    via[0] = False
    out = (muri & ~via[S]).astype(np.uint8)
    # linee di richiamo: dritte, storte rispetto all'edificio e con un capo libero
    resto = (sottili & out & (1 - cv2.dilate(lunghi, np.ones((3, 3), np.uint8)))).astype(np.uint8)
    m, S, st, _ = cv2.connectedComponentsWithStats(resto, connectivity=8)
    lung = np.hypot(st[:, 2], st[:, 3])
    togli = np.zeros(m, bool)
    for c in np.nonzero(lung > 0.3 * ppm + b)[0]:
        if c == 0 or not direzioni:
            continue
        sel, attorno, (c0, c1, a0, a1) = _intorno(S, st, c)
        ys, xs = np.nonzero(sel)
        (_, _), (p, q), _ = cv2.minAreaRect(np.column_stack([xs, ys]).astype(np.float32))
        if min(p, q) > max(2 * b, 0.3 * max(p, q)):
            continue
        t = 0.5 * np.arctan2(2 * np.cov(xs, ys)[0, 1], np.var(xs) - np.var(ys))
        if min(abs((t - d + np.pi / 2) % np.pi - np.pi / 2) for d in direzioni) <= np.radians(4):
            continue
        contatti = cv2.connectedComponents(out[c0:c1, a0:a1] & attorno, connectivity=8)[0] - 1
        togli[c] = contatti <= 1
    return (out & ~togli[S]).astype(np.uint8)


def _intorno(S, st, c):
    """Maschera della componente c, il suo contorno esterno e il riquadro (righe, colonne)."""
    x, y, w, h, _ = st[c]
    a0, a1, c0, c1 = max(0, x - 2), x + w + 2, max(0, y - 2), y + h + 2
    sel = (S[c0:c1, a0:a1] == c).astype(np.uint8)
    return sel, cv2.dilate(sel, np.ones((5, 5), np.uint8)) & (1 - sel), (c0, c1, a0, a1)


def _tratti_paralleli(muri, lunghezza, direzioni):
    """Pixel dei tratti dritti lunghi almeno `lunghezza` pixel nelle direzioni dell'edificio."""
    l = int(lunghezza) | 1
    q = np.pad(muri, l)
    # le linee inclinate sulla griglia sono a gradini di un pixel
    grasso = cv2.dilate(q, np.ones((2, 2), np.uint8))
    out = np.zeros_like(q)
    for a in direzioni:
        dritta = min(abs(np.sin(a)), abs(np.cos(a))) < 0.01
        k = np.zeros((l, l), np.uint8)
        r = (l - 1) / 2
        dx, dy = np.cos(a) * r, np.sin(a) * r
        cv2.line(k, (int(round(r - dx)), int(round(r - dy))), (int(round(r + dx)), int(round(r + dy))), 1, 1)
        out |= cv2.morphologyEx(q if dritta else grasso, cv2.MORPH_OPEN, k)
    return (out & q)[l:-l, l:-l]


def _stipite(muri, S, st, c, ppm, direzioni):
    """Vero se il trattino c è il pezzo di muro accanto a una porta: oltre il varco, sulla
    stessa retta, il muro continua. Una tacca invece punta contro un muro di traverso."""
    x, y, w, h, _ = st[c]
    ys, xs = np.nonzero(S[y:y + h, x:x + w] == c)
    xs, ys = xs + x + 0.5, ys + y + 0.5
    px, py = xs.mean(), ys.mean()
    a = 0.5 * np.arctan2(2 * ((xs - px) * (ys - py)).mean(), xs.var() - ys.var())
    vicine = [d for d in direzioni if abs((a - d + np.pi / 2) % np.pi - np.pi / 2) < np.radians(12)]
    if not vicine:
        return False
    a = min(vicine, key=lambda d: abs((a - d + np.pi / 2) % np.pi - np.pi / 2))
    dx, dy = np.cos(a), np.sin(a)
    lungo = (xs - px) * dx + (ys - py) * dy
    for verso, capo in ((1, lungo.max()), (-1, -lungo.min())):
        ux, uy = dx * verso, dy * verso
        qx, qy = px + ux * (capo + 2), py + uy * (capo + 2)
        if _riprende(muri, qx, qy, ux, uy, ppm):
            return True
    return False


def _riprende(muri, qx, qy, ux, uy, ppm):
    """Vero se dal punto, dopo un varco largo come una porta, comincia un muro che prosegue nella
    stessa direzione (stretto di traverso)."""
    H, W = muri.shape
    t = _raggio(muri, qx, qy, ux, uy, APERTURA_MAX_M * ppm)
    if not np.isfinite(t) or t < 0.4 * ppm:
        return False
    oltre = t + 0.2 * ppm
    fx, fy = qx + ux * oltre, qy + uy * oltre
    for lato in range(-2, 3):
        ix, iy = int(fx - uy * lato), int(fy + ux * lato)
        if 0 <= ix < W and 0 <= iy < H and muri[iy, ix]:
            su = _raggio(1 - muri, ix + 0.5, iy + 0.5, -uy, ux, 0.45 * ppm)
            giu = _raggio(1 - muri, ix + 0.5, iy + 0.5, uy, -ux, 0.45 * ppm)
            if su + giu <= 0.45 * ppm:
                return True
    return False


PILASTRINO_MAX_M = 0.45


def togli_pilastrini(muri, ppm, direzioni=()):
    """Via i simboli piccoli e isolati («H», quadratini, tondi): sono pilastri dentro un ambiente,
    non capi di un muro. Restano se il muro riprende da tutte e due le parti."""
    n, S, st, cen = cv2.connectedComponentsWithStats(muri, connectivity=8)
    lato = np.maximum(st[:, 2], st[:, 3])
    piccoli = (lato <= PILASTRINO_MAX_M * ppm) & (np.minimum(st[:, 2], st[:, 3]) >= 0.45 * lato)
    via = np.zeros(n, bool)
    senza = muri.copy()
    for c in np.nonzero(piccoli)[0]:
        if c == 0:
            continue
        x, y = cen[c] + 0.5
        x0, y0, w, h, _ = st[c]
        suo = S[y0:y0 + h, x0:x0 + w] == c
        senza[y0:y0 + h, x0:x0 + w][suo] = 0
        # il punto di partenza è il centro: il muro accanto, più vicino di una porta, non conta
        via[c] = not any(all(_riprende(senza, x, y, v * np.cos(d), v * np.sin(d), ppm) for v in (1, -1))
                         for d in direzioni)
        senza[y0:y0 + h, x0:x0 + w][suo] = 1
    return (muri & ~via[S]).astype(np.uint8)


def _raggio(muri, x, y, dx, dy, massimo):
    """Distanza dal punto al primo pixel di muro nella direzione data (inf se non c'è)."""
    t = np.arange(0.0, massimo + 0.5, 0.5)
    xs = np.floor(x + dx * t).astype(int)
    ys = np.floor(y + dy * t).astype(int)
    H, W = muri.shape
    ok = (xs >= 0) & (ys >= 0) & (xs < W) & (ys < H)
    if not ok.all():
        t, xs, ys = t[ok], xs[ok], ys[ok]
    v = np.nonzero(muri[ys, xs])[0]
    return float(t[v[0]]) if len(v) else np.inf


def chiudi_muro(muri, cx, cy, ppm, direzioni=()):
    """Completa il muro interrotto dalla porta che passa per (cx, cy): fra i due stipiti, per
    tutto lo spessore del muro. Restituisce le linee [(x0, y0, x1, y1), ...] o []."""
    massimo = APERTURA_MAX_M * APERTURA_TOLLERANZA * ppm + 2
    x, y = cx + 0.5, cy + 0.5

    def corda(px, py, a):
        dx, dy = np.cos(a), np.sin(a)
        d1 = _raggio(muri, px, py, dx, dy, massimo)
        d2 = _raggio(muri, px, py, -dx, -dy, massimo)
        return d1 + d2, d1, d2

    limite = SPESSORE_MURO_MAX_M * ppm

    def profilo_lungo(a, quanto):
        """Lunghezza del varco nella direzione a, spostandosi di traverso dal punto dato. Il
        punto può stare appena fuori dallo spessore del muro: lì il varco non ha stipiti."""
        nx, ny = -np.sin(a), np.cos(a)
        out = {}
        for verso in (1, -1):
            s = 0.0 if verso == 1 else -0.5
            while abs(s) <= quanto:
                px, py = x + nx * s, y + ny * s
                iy, ix = int(np.floor(py)), int(np.floor(px))
                if not (0 <= iy < muri.shape[0] and 0 <= ix < muri.shape[1]) or muri[iy, ix]:
                    break
                q = corda(px, py, a)
                if np.isfinite(q[0]) and stretto <= q[0] <= massimo:
                    out[s] = q
                s += verso * 0.5
        return out

    prove = [(corda(x, y, a)[0], a) for a in np.radians(np.arange(0, 180, 4))]
    minimo, a = min(prove)
    # larghezza del varco: due volte la distanza dal muro più vicino. Una corda molto più corta
    # taglia solo un angolo, non chiude la porta
    stretto = 0.85 * minimo if np.isfinite(minimo) else 0.0
    # di preferenza parallela ai muri dell'edificio
    paralleli = []
    for d in direzioni:
        pr = profilo_lungo(d, 0.5 * limite)
        if pr:
            paralleli.append((min(q[0] for q in pr.values()), d))
    if paralleli and min(paralleli)[0] <= minimo * 1.2 + 2:
        minimo, a = min(paralleli)
    elif np.isfinite(minimo) and minimo <= massimo:
        minimo, a = min((corda(x, y, a + e)[0], a + e) for e in np.radians(np.arange(-3, 3.5, 0.5)))
    else:
        return []
    # spessore del muro: di quanto ci si può spostare restando fra gli stipiti
    nx, ny = -np.sin(a), np.cos(a)
    ux, uy = np.cos(a), np.sin(a)
    profilo = profilo_lungo(a, limite)
    if not profilo:
        return []
    corto = min(q[0] for q in profilo.values())
    ammesso = corto + max(2.0, 0.08 * corto)
    buoni = sorted(s for s, q in profilo.items() if q[0] <= ammesso)
    parte = min(buoni, key=abs)
    tenuti = [parte]
    for verso in (0.5, -0.5):
        s = parte + verso
        while s in profilo and profilo[s][0] <= ammesso:
            tenuti.append(s)
            s += verso
    if max(tenuti) - min(tenuti) >= limite:
        tenuti = [parte]        # passaggio lungo: basta una linea
    out = []
    for s in tenuti:
        _, d1, d2 = profilo[s]
        px, py = x + nx * s, y + ny * s
        out.append((px - ux * d2, py - uy * d2, px + ux * d1, py + uy * d1))
    return out


def _disegna(m, linee):
    for x0, y0, x1, y1 in linee:
        cv2.line(m, (int(np.floor(x0)), int(np.floor(y0))), (int(np.floor(x1)), int(np.floor(y1))), 1, 1,
                 lineType=cv2.LINE_4)


def chiudi_porte(muri, ppm, direzioni=()):
    """Muri completati dove due stanze comunicano da un varco stretto. Ogni varco è chiuso con
    il pezzo di muro che manca: due lati dritti, in linea con le facce del muro."""
    base = togli_tacche(muri, ppm, direzioni)
    L, dist = stanze_per_strettoie((1 - base).astype(np.uint8), ppm)
    H, W = L.shape
    confini = np.zeros((H, W), np.uint8)
    o = (L[:, :-1] > 0) & (L[:, 1:] > 0) & (L[:, :-1] != L[:, 1:])
    v = (L[:-1, :] > 0) & (L[1:, :] > 0) & (L[:-1, :] != L[1:, :])
    confini[:, :-1] |= o.astype(np.uint8)
    confini[:-1, :] |= v.astype(np.uint8)
    n, C, st, _ = cv2.connectedComponentsWithStats(confini, connectivity=8)
    chiuso = base.copy()
    for c in range(1, n):
        x, y, w, h, _ = st[c]
        sel = C[y:y + h, x:x + w] == c
        d = np.where(sel, dist[y:y + h, x:x + w], -1)
        iy, ix = np.unravel_index(int(d.argmax()), d.shape)
        _disegna(chiuso, chiudi_muro(base, x + ix, y + iy, ppm, direzioni))
    return _verifica(chiuso, L, dist, C, n)


def _verifica(chiuso, L, dist, C, n):
    """Dove il pezzo di muro dritto non basta a separare le stanze (varchi irregolari) si usa
    il confine trovato dall'allagamento: il contorno lo raddrizza comunque."""
    if n < 2:
        return chiuso
    m = int(L.max()) + 1
    # centro di ogni stanza: il suo punto più lontano dai muri
    piatto, valori = L.ravel(), dist.ravel()
    ordine = np.argsort(valori, kind='stable')
    centro = np.zeros(m, np.int64)
    centro[piatto[ordine]] = ordine
    presenti = np.unique(piatto)
    presenti = presenti[presenti > 0]

    # stanze che si toccano in ogni confine
    k = np.ones((3, 3), np.uint8)
    alto = cv2.dilate(L.astype(np.float32), k)
    basso = L.astype(np.float32)
    basso[L == 0] = 1e9
    basso = cv2.erode(basso, k)
    coppie = {}
    ys, xs = np.nonzero(C)
    for c, a, b in np.unique(np.column_stack([C[ys, xs], basso[ys, xs], alto[ys, xs]]).astype(np.int64), axis=0):
        coppie.setdefault(int(c), set()).add((int(a), int(b)))

    def gruppi(m_):
        _, lab = cv2.connectedComponents((1 - m_).astype(np.uint8), connectivity=4)
        return dict(zip(presenti.tolist(), lab.ravel()[centro[presenti]].tolist()))

    g = gruppi(chiuso)
    sospetti = [c for c, ab in coppie.items() if any(g[a] and g[a] == g[b] for a, b in ab if a != b)]
    if not sospetti:
        return chiuso
    croce = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    linee = {c: cv2.dilate((C == c).astype(np.uint8), croce) & (1 - chiuso) for c in sospetti}
    tutti = chiuso.copy()
    for v in linee.values():
        tutti |= v
    if len(sospetti) <= 12:
        # solo quelle necessarie
        separate = len(set(gruppi(tutti).values()))
        tenute = list(sospetti)
        for c in sospetti:
            prova = chiuso.copy()
            for q in tenute:
                if q != c:
                    prova |= linee[q]
            if len(set(gruppi(prova).values())) == separate:
                tenute.remove(c)
                tutti = prova
    return tutti


class _Allagamento:
    """Allagamento a livelli dello spazio libero, dal centro delle stanze verso i muri."""

    def __init__(self, dist, ppm):
        self.dist = dist
        self.ppm = ppm
        self.area_min = AREA_MIN_M2 * ppm * ppm
        self.L = None
        self.picco = {}
        self.prossimo = 1

    def margine(self, picco):
        return max(MARGINE_PICCO_M * self.ppm, MARGINE_PICCO_REL * picco)

    def sali(self, sopra, livello, nuovi=True):
        """I pixel appena scoperti vanno alla stanza vicina. Un pezzo isolato diventa una
        stanza nuova; due stanze che si toccano a un livello vicino al picco della più bassa
        non sono separate da una vera strettoia e diventano una sola."""
        L = self.L
        scoperti = (sopra & (L == 0)).astype(np.uint8)
        if not scoperti.any():
            return
        n, C, st, _ = cv2.connectedComponentsWithStats(scoperti, connectivity=4)
        picco_c = np.zeros(n, np.float32)
        np.maximum.at(picco_c, C.ravel(), self.dist.ravel())
        croce = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
        H, W = L.shape
        for c in range(1, n):
            x, y, w, h, _ = st[c]
            y0, y1, x0, x1 = max(0, y - 1), min(H, y + h + 1), max(0, x - 1), min(W, x + w + 1)
            sel = C[y0:y1, x0:x1] == c
            zona = L[y0:y1, x0:x1]
            bordo = cv2.dilate(sel.astype(np.uint8), croce) > 0
            vicine = [int(v) for v in np.unique(zona[bordo & ~sel]) if v > 0]
            if not vicine:
                if nuovi and picco_c[c] > livello and (w + 2 * livello) * (h + 2 * livello) >= self.area_min:
                    zona[sel] = self.prossimo
                    self.picco[self.prossimo] = float(picco_c[c])
                    self.prossimo += 1
                continue
            if len(vicine) > 1:
                # altezza del passaggio da ogni stanza vicina dentro questo pezzo
                dz = self.dist[y0:y1, x0:x1]
                contatto = {}
                for k in vicine:
                    tocca = cv2.dilate((zona == k).astype(np.uint8), croce) > 0
                    contatto[k] = max(livello, float(dz[tocca & sel].max(initial=0.0)))
                vicine = self._unisci_basse(vicine, contatto)
                zona = L[y0:y1, x0:x1]
            if len(vicine) == 1:
                zona[sel] = vicine[0]
                continue
            # tocca più stanze: ogni pixel va alla stanza più vicina
            sorgente = np.isin(zona, vicine, invert=True).astype(np.uint8)
            _, idx = cv2.distanceTransformWithLabels(sorgente, cv2.DIST_L2, 5,
                                                     labelType=cv2.DIST_LABEL_PIXEL)
            ys, xs = np.nonzero(sorgente == 0)
            valori = np.zeros(len(ys) + 1, np.int32)
            valori[1:] = zona[ys, xs]
            zona[sel] = valori[idx[sel]]

    def _unisci_basse(self, vicine, contatto):
        """Stanze che si incontrano poco sotto il loro picco: un'unica stanza.
        contatto[k]: distanza dai muri nel punto più largo in cui la stanza k entra nel pezzo
        appena scoperto. Due stanze comunicano attraverso il più stretto dei due passaggi."""
        vicine = sorted(vicine, key=lambda k: -self.picco.get(k, 0))
        tenute = [vicine[0]]
        for k in vicine[1:]:
            p = self.picco.get(k, 0)
            dentro = next((j for j in tenute
                           if p - min(contatto[k], contatto[j]) < self.margine(p)), None)
            if dentro is None:
                tenute.append(k)
                continue
            # la più bassa confluisce nella più alta
            self.L[self.L == k] = dentro
            self.picco[dentro] = max(self.picco[dentro], self.picco.pop(k, 0))
            contatto[dentro] = max(contatto[dentro], contatto[k])
        return tenute
