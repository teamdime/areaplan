"""Contorni puliti: dalla macchia di pixel di una stanza a pochi lati dritti.

Seguire i pixel dà centinaia di vertici e lati seghettati. Qui invece il bordo viene diviso in
tratti; su ogni tratto si calcola la retta che segue meglio la faccia interna del muro e i
vertici sono le intersezioni fra rette consecutive. Due tratti si fondono finché la retta
risultante resta vicina al bordo vero:
  - verso il muro può sporgere al massimo di FUORI_PX (la zona non copre i muri);
  - verso la stanza può rientrare al massimo di `dentro` (piccole irregolarità ignorate).
Le rette quasi parallele alle direzioni principali dell'edificio vengono allineate.
"""
from __future__ import annotations

import math

import cv2
import numpy as np
import shapely
from shapely.geometry import Polygon

FUORI_PX = 1.0            # quanto la retta può entrare nella linea del muro
DENTRO_M = 0.07           # irregolarità del muro ignorate...
DENTRO_MIN_PX, DENTRO_MAX_PX = 1.6, 4.0      # ... ma sempre fra questi limiti
OBLIQUO_PX = 2.2          # scarto massimo di un lato quasi parallelo ai muri ma non allineato
TRATTO_SOTTILE_PX = 5     # linee più sottili di così dentro una stanza non ne cambiano il bordo
INTERCAPEDINE_M = 0.34      # strisce più strette attaccate a una stanza: interno di un muro, non stanza
BUCO_MIN_M2 = 0.5           # segni isolati più piccoli non bucano la zona
DIREZIONE_MIN_M = 0.6     # lati più corti non contano per le direzioni dell'edificio


def tolleranza_dentro(ppm):
    return min(DENTRO_MAX_PX, max(DENTRO_MIN_PX, DENTRO_M * ppm))


def spessore_sottile(muri):
    """Spessore massimo (pixel) di una linea «sottile» di questo disegno: le linee semplici
    più un margine. Si misura sul foglio, perché ogni scansione ha il suo tratto."""
    d = cv2.distanceTransform(np.pad(muri, 1), cv2.DIST_L2, 3)
    cresta = (d > 0) & (d >= cv2.dilate(d, np.ones((3, 3), np.uint8)))
    if not cresta.any():
        return TRATTO_SOTTILE_PX
    t = 2 * float(np.percentile(d[cresta], 25)) - 1
    return int(min(7, max(TRATTO_SOTTILE_PX, round(t + 2))))


# ------------------------------------------------------------ direzioni
def direzioni_principali(maschere, ppm):
    """Direzioni (radianti, 0..pi) in cui corrono i muri, dai contorni delle maschere."""
    ang, lun = [], []
    for m in maschere:
        cs, _ = cv2.findContours(np.pad(m, 1), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        for c in cs:
            if len(c) < 20:
                continue
            a = cv2.approxPolyDP(c, 1.5, True)[:, 0].astype(float)
            d = np.roll(a, -1, 0) - a
            q = np.hypot(d[:, 0], d[:, 1])
            s = q >= max(12, DIREZIONE_MIN_M * ppm)
            ang += list(np.arctan2(d[s, 1], d[s, 0]) % math.pi)
            lun += list(q[s])
    if not ang:
        return []
    # la cornice del foglio è lunghissima: contano di più i tanti muri che poche linee lunghe
    ang, lun = np.array(ang), np.minimum(lun, 15 * 200 / 25.4)
    passo = math.radians(0.5)
    n = int(round(math.pi / passo))
    h = np.bincount((ang / passo).round().astype(int) % n, lun, n)
    liscio = sum(np.roll(h, k) for k in (-2, -1, 0, 1, 2))
    out, totale = [], lun.sum()
    while len(out) < 8:
        k = int(liscio.argmax())
        if liscio[k] < 0.04 * totale:
            break
        d = (ang - k * passo + math.pi / 2) % math.pi - math.pi / 2
        s = np.abs(d) <= math.radians(1.5)
        t = (k * passo + float((d[s] * lun[s]).sum() / lun[s].sum())) % math.pi if s.any() else k * passo
        # disegno in squadra col foglio: angolo esatto
        for retto in (0.0, math.pi / 2, math.pi):
            if abs(t - retto) < math.radians(0.25):
                t = retto % math.pi
        out.append(t)
        for j in range(-5, 6):
            liscio[(k + j) % n] = 0
    return out


# ------------------------------------------------------- pulizia della maschera
def togli_intercapedini(m, ppm):
    """Se la linea di un muro è interrotta, lo spazio libero entra fra le due linee del muro:
    si tolgono le strisce lunghe e strette, si tengono angoli, nicchie e rientranze."""
    r = INTERCAPEDINE_M / 2 * ppm
    q = np.pad(m, 2)
    largo = (cv2.distanceTransform(q, cv2.DIST_L2, 5) > r).astype(np.uint8)
    if not largo.any():
        return m
    # tutto ciò che un disco di raggio r riesce a coprire restando nella stanza
    d = cv2.distanceTransform(1 - largo, cv2.DIST_L2, 5)
    coperto = (d <= r + 0.5) & (q > 0)
    resto = ((q > 0) & ~coperto).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(resto, connectivity=8)
    if n < 2:
        return m
    lontano = np.zeros(n)
    np.maximum.at(lontano, lab.ravel(), (d - r).ravel())
    via = lontano > max(3.0, 1.8 * r)        # negli angoli, anche acuti, si resta vicini
    via[0] = False
    return (q & ~via[lab]).astype(np.uint8)[2:-2, 2:-2]


def pulisci(m, ppm, b=TRATTO_SOTTILE_PX):
    """Ignora le linee sottili che entrano nella stanza (tacche delle porte, quote, resti di
    scritte) e le strisce di spazio troppo strette per appartenerle."""
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (b, b))
    q = np.pad(togli_intercapedini(m, ppm), 2 * b)
    q = cv2.morphologyEx(q, cv2.MORPH_CLOSE, k)
    a = max(3, int(round(0.10 * ppm)))
    r = cv2.morphologyEx(q, cv2.MORPH_OPEN, np.ones((a, a), np.uint8))
    # l'apertura non deve smussare gli angoli dei muri obliqui: si riprende ciò che è a contatto
    r = cv2.dilate(r, np.ones((3, 3), np.uint8)) & q
    n, lab, st, _ = cv2.connectedComponentsWithStats(r, connectivity=4)
    if n < 2:
        return m
    r = (lab == 1 + int(st[1:, 4].argmax())).astype(np.uint8)
    # i segni isolati (punte di freccia, lettere) non sono buchi della stanza
    n, lab, st, _ = cv2.connectedComponentsWithStats(1 - r, connectivity=8)
    piccoli = st[:, 4] < BUCO_MIN_M2 * ppm * ppm
    piccoli[0] = False
    r |= piccoli[lab].astype(np.uint8)
    return r[2 * b:-2 * b, 2 * b:-2 * b]


# ----------------------------------------------------------- rette
class _Bordo:
    """Un bordo chiuso (punti = centri dei pixel di confine) diviso in tratti dritti.
    I tratti sono coppie (i, j) di indici sul bordo, con j eventualmente oltre la fine."""

    def __init__(self, punti, segno, dentro, direzioni):
        self.p = np.concatenate([punti, punti, punti]).astype(float)
        self.n = len(punti)
        self.segno = segno          # +1: la stanza è a destra del verso di percorrenza
        self.dentro = dentro
        self.dir = direzioni
        self.memo = {}

    def retta(self, i, j):
        """(nx, ny, c, errore): retta n·p = c con n rivolta fuori dalla stanza.
        errore <= 1 se la retta rispetta le tolleranze."""
        k = (i % self.n, j - i)
        if k not in self.memo:
            self.memo[k] = self._calcola(k[0], k[0] + k[1])
        return self.memo[k]

    def _calcola(self, i, j):
        q = self.p[i:j + 1]
        t = max(0, min(3, (len(q) - 6) // 2))
        nucleo = q[t:len(q) - t]
        med = nucleo.mean(0)
        d = nucleo - med
        verso = q[-1] - q[0]
        sxx, syy, sxy = (d[:, 0] ** 2).sum(), (d[:, 1] ** 2).sum(), (d[:, 0] * d[:, 1]).sum()
        a = 0.5 * math.atan2(2 * sxy, sxx - syy) if len(nucleo) > 2 else math.atan2(verso[1], verso[0])
        migliore = self._prova(q, nucleo, a, verso)
        lung = math.hypot(*verso)
        # direzione dell'edificio, se segue il bordo altrettanto bene
        scelta = None
        for u in self.dir:
            diff = abs((a - u + math.pi / 2) % math.pi - math.pi / 2)
            if diff > math.radians(1.5) and diff * lung > 2.0:
                continue
            if diff > math.radians(20):
                continue
            r = self._prova(q, nucleo, u, verso)
            buona = r[3] <= 1.0 and diff < math.radians(3)
            if (buona or r[3] <= max(1.0, migliore[3]) and r[4] <= migliore[4] + 1.0) and (scelta is None or diff < scelta[0]):
                scelta = (diff, r)
        if scelta:
            return scelta[1][:4]
        # quasi parallela a un muro ma non coincidente: è un lato obliquo vero solo se segue il
        # bordo alla lettera; altrimenti sono due muri dritti sfalsati e non si fondono
        quasi = any(abs((a - u + math.pi / 2) % math.pi - math.pi / 2) < math.radians(12) for u in self.dir)
        if quasi and migliore[4] > OBLIQUO_PX:
            return migliore[:3] + (max(migliore[3], 1.01 + migliore[4] / 10),)
        return migliore[:4]

    def _prova(self, q, nucleo, a, verso):
        u = np.array([math.cos(a), math.sin(a)])
        if u @ verso < 0:
            u = -u
        n = np.array([u[1], -u[0]]) * self.segno
        c = float(np.median(nucleo @ n)) if len(nucleo) > 8 else float((nucleo @ n).mean())
        s = q @ n - c                    # > 0: il bordo sporge oltre la retta (retta dentro la stanza)
        k = min(6, len(s) // 25)         # qualche pixel sporco agli estremi non sposta un muro
        fuori = -float(np.partition(s, k)[k])
        if fuori > FUORI_PX:             # non coprire il muro: sposta la retta verso la stanza
            c -= fuori - FUORI_PX
            s += fuori - FUORI_PX
            fuori = FUORI_PX
        ampiezza = float(s.max()) + fuori
        return n[0], n[1], c, max(float(s.max()) / self.dentro, 0.0), ampiezza


def _incrocio(r, s):
    det = r[0] * s[1] - r[1] * s[0]
    if abs(det) < math.sin(math.radians(12)):
        return None
    return np.array([(r[2] * s[1] - r[1] * s[2]) / det, (r[0] * s[2] - r[2] * s[0]) / det])


def _semplifica(b, tagli):
    """Fonde i tratti, sempre dal caso più facile, finché le tolleranze lo permettono."""
    tagli = list(tagli)

    def fusione(k):
        # togliere il taglio k: i due tratti attorno diventano uno
        m = len(tagli)
        i, j = tagli[k - 1], tagli[(k + 1) % m]
        return b.retta(i, i + ((j - i) % b.n or b.n))[3]

    def gradino(k):
        # togliere i due tagli di un tratto corto fra due muri allineati
        m = len(tagli)
        i, j = tagli[k - 1], tagli[(k + 2) % m]
        return b.retta(i, i + ((j - i) % b.n or b.n))[3]

    def spigolo(k):
        # tratto corto sostituito dall'incrocio dei due lati vicini
        m = len(tagli)
        a0, a, c, c1 = tagli[k - 1], tagli[k], tagli[(k + 1) % m], tagli[(k + 2) % m]
        r = b.retta(a0, a0 + ((a - a0) % b.n or b.n))
        s = b.retta(c, c + ((c1 - c) % b.n or b.n))
        x = _incrocio(r, s)
        if x is None:
            return 9.0, 0
        l = (c - a) % b.n
        q = b.p[a:a + l + 1]
        d = np.hypot(q[:, 0] - x[0], q[:, 1] - x[1])
        t = int(d.argmin())
        e1 = q[:t + 1] @ np.array(r[:2]) - r[2]
        e2 = q[t:] @ np.array(s[:2]) - s[2]
        peggio = max(e1.max(), e2.max()) / b.dentro
        fuori = max(-e1.min(), -e2.min(), 0.0) / (FUORI_PX + 0.5)
        lontano = d.min() / (b.dentro + 1.0)
        return max(peggio, fuori, lontano), (a + t) % b.n

    while len(tagli) > 4:
        m = len(tagli)
        best = (1.0, None)
        for k in range(m):
            l = (tagli[(k + 1) % m] - tagli[k]) % b.n
            e = fusione(k)
            if e <= best[0]:
                best = (e, ('f', k))
            if m > 5 and l < 8 * b.dentro:
                e = gradino(k)
                if e < best[0]:
                    best = (e, ('g', k))
                e, t = spigolo(k)
                if e < best[0]:
                    best = (e, ('s', k, t))
        if best[1] is None:
            break
        op = best[1]
        k = op[1]
        if op[0] == 'f':
            del tagli[k]
        elif op[0] == 'g':
            via = {tagli[k], tagli[(k + 1) % m]}
            tagli = [t for t in tagli if t not in via]
        else:
            via = {tagli[k], tagli[(k + 1) % m]}
            tagli = sorted([t for t in tagli if t not in via] + [op[2]])
    return tagli


def _vertici(b, tagli):
    m = len(tagli)
    rette = []
    for k in range(m):
        i, j = tagli[k], tagli[(k + 1) % m]
        r = b.retta(i, i + ((j - i) % b.n or b.n))
        # dal centro dei pixel di confine alla faccia del muro
        rette.append((r[0], r[1], r[2] + max(abs(r[0]), abs(r[1])) / 2))
    out = []
    for k in range(m):
        r, s, p = rette[k - 1], rette[k], b.p[tagli[k]]
        x = _incrocio(r, s)
        if x is not None and math.hypot(*(x - p)) <= 3 * b.dentro + 3:
            out.append(tuple(x))
            continue
        v = [p - (p @ np.array(q[:2]) - q[2]) * np.array(q[:2]) for q in (r, s)]
        if math.hypot(*(v[0] - v[1])) < 1.0:
            out.append(tuple((v[0] + v[1]) / 2))
        else:
            out += [tuple(v[0]), tuple(v[1])]
    return out


def _anello(c, buco, dentro, direzioni):
    p = c[:, 0].astype(float)
    n = len(p)
    if n < 8:
        return None
    x, y = p[:, 0], p[:, 1]
    area = float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2
    segno = 1.0 if (area > 0) != buco else -1.0
    a = cv2.approxPolyDP(c, 1.2, True)[:, 0]
    if len(a) < 3:
        return None
    # indici sul bordo dei punti scelti (il bordo può ripassare sullo stesso pixel: si va avanti)
    posti = {}
    for k, q in enumerate(map(tuple, c[:, 0].tolist())):
        posti.setdefault(q, []).append(k)
    tagli = sorted({posti[tuple(q)][0] for q in a.tolist()})
    if len(tagli) < 3:
        return None
    b = _Bordo(p, segno, dentro, direzioni)
    v = _vertici(b, _semplifica(b, tagli))
    return v if len(v) >= 3 else None


def poligono(maschera, ppm, direzioni=(), sottile=TRATTO_SOTTILE_PX):
    """Maschera di una stanza -> poligono shapely (coordinate pixel, bordo sulla faccia dei muri)."""
    m = pulisci(maschera, ppm, sottile)
    q = np.pad(m, 1)
    cs, hi = cv2.findContours(q, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if hi is None:
        return Polygon()
    dentro = tolleranza_dentro(ppm)
    esterni = [i for i in range(len(cs)) if hi[0][i][3] < 0]
    e = max(esterni, key=lambda i: cv2.contourArea(cs[i]))
    contorni = [(cs[e], False)]
    j = hi[0][e][2]
    while j >= 0:
        contorni.append((cs[j], True))
        j = hi[0][j][0]
    anelli = [_anello(c, buco, dentro, direzioni) for c, buco in contorni]
    if anelli[0] is None:
        return Polygon()
    # +0.5: centro del pixel; -1: margine aggiunto
    anelli = [[(x - 0.5, y - 0.5) for x, y in a] for a in anelli if a is not None]
    g = Polygon(anelli[0], [])
    if not g.is_valid:
        g = shapely.make_valid(g)
    for a in anelli[1:]:
        h = Polygon(a)
        g = g.difference(h if h.is_valid else h.buffer(0))
    if not isinstance(g, Polygon):
        parti = [x for x in getattr(g, 'geoms', []) if isinstance(x, Polygon)]
        parti += [y for x in getattr(g, 'geoms', []) if hasattr(x, 'geoms') for y in x.geoms if isinstance(y, Polygon)]
        g = max(parti, key=lambda x: x.area) if parti else Polygon()
    return g
